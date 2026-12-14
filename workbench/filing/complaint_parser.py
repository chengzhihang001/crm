"""诉状自动解析服务模块。

流程：文件文本提取（docx/pdf）→ LLM 结构化抽取 → pydantic 校验输出。
文字版文件直接提取文本；扫描件 PDF（无可提取文字）自动转为逐页图片，
按「模型设置 → OCR 识别引擎」的配置转录全文（云端多模态，失败自动降级
RapidOCR 本地兜底）后再抽取。
解析大模型配置复用工作台 config.json 的 llm 节（OpenAI 兼容
chat/completions 接口），模型与密钥在「设置 → 识别设置」中维护；
OCR 引擎配置同样取自该节（由 filing.llm 统一收敛差异）。

合规提示：诉状全文（扫描件为页面图片）将发送至所配置的 LLM 服务商
接口做信息抽取，含敏感个人信息的文档使用前请确认数据外发策略。
"""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import fitz
from docx import Document
from PIL import Image
from pydantic import BaseModel, Field, field_validator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from filing.llm import (
    load_generation_params,
    load_ocr_config,
    normalize_base_url,
    provider_config,
)
from filing.models import AGENT_ID_TYPES
from filing.rapid_ocr import is_available as rapidocr_available
from filing.rapid_ocr import transcribe_images
from filing.settings import FilingSettings as Settings

logger: logging.Logger = logging.getLogger(__name__)

# LLM 抽取参数（低温保证抽取稳定，优先级高于全局生成参数）
_EXTRACTION_TEMPERATURE: float = 0.1
# 支持解析的诉状文件类型（用户指定仅需两种）
_SUPPORTED_SUFFIXES: frozenset[str] = frozenset({".docx", ".pdf"})
# 文本提取结果少于该字符数时视为无可提取文本（扫描件判定阈值）
_MIN_TEXT_LENGTH: int = 20
# OCR 转图分辨率（dpi，越高越清晰但耗时越长）
_OCR_RESOLUTION: int = 150
# OCR 转录温度
_OCR_TEMPERATURE: float = 0.0
# OCR 转图压缩质量
_OCR_JPEG_QUALITY: int = 85

# 抽取提示词（system）：仅输出 JSON，不给解释
_EXTRACTION_SYSTEM_PROMPT: str = (
    "你是法律文书信息抽取助手。输入是一份民事/行政/执行起诉状全文，"
    "请抽取以下结构化信息并【仅输出一个 JSON 对象】，不要输出任何解释、"
    "注释或 markdown 代码块标记。字段定义：\n"
    "{\n"
    '  "court_name": "受诉法院全称（如：广州市越秀区人民法院），找不到给空串",\n'
    '  "case_type": "案件类型，只能是 民事/行政/执行 之一",\n'
    '  "cause_of_action": "案由（如：民间借贷纠纷），拿不准时按诉请给出最可能的案由",\n'
    '  "lawsuit_amount": 诉讼标的额数字（单位元，纯数字，找不到给 0）,\n'
    '  "claims": ["诉讼请求逐条列出，去掉序号"],\n'
    '  "facts_and_reasons": "事实与理由部分的完整原文（可适当合并换行）",\n'
    '  "parties": [\n'
    '    {"role": "原告|被告|第三人", "party_type": "自然人|法人|其他组织",\n'
    '     "name": "姓名或单位名称", "id_type": "居民身份证|统一社会信用代码|护照",\n'
    '     "id_number": "证件号码，找不到给空串", "phone": "电话，找不到给空串",\n'
    '     "address": "住所地/地址，找不到给空串",\n'
    '     "legal_representative": "法定代表人/负责人姓名，自然人给 null",\n'
    '     "legal_rep_phone": "法定代表人手机号码，找不到给空串",\n'
    '     "legal_rep_id_number": "法定代表人证件号码，找不到给空串"}\n'
    "  ],\n"
    '  "agents": [\n'
    '    {"agent_type": "律师|法律服务工作者|其他", "name": "代理人姓名",\n'
    '     "id_type": "代理人证件类型：居民身份证/中国公民护照/台湾居民来往大陆通行证/'
    '港澳居民来往内地通行证/外国公民护照/户口薄/统一社会信用代码证/机动车驾驶证/'
    '军警证件/台湾居民身份证/港澳居民身份证/其他，未载明给居民身份证",\n'
    '     "id_number": "代理人证件号码（身份证号等），找不到给空串",\n'
    '     "license_number": "律师/基层法律服务工作者的执业证号，找不到给空串",\n'
    '     "org": "律师事务所/法律服务所名称，找不到给空串",\n'
    '     "phone": "电话，找不到给空串", "address": "地址，找不到给空串"}\n'
    "  ]\n"
    "}\n"
    "注意：当事人按诉状中的原告/被告段落完整抽取，不要遗漏；"
    "party_type 中，公司、事业单位等填 法人；个体工商户、个人独资企业、合伙企业、"
    "分支机构等非法人组织填 其他组织；"
    "身份证号、电话、地址在诉状当事人信息段中通常完整给出；"
    "诉状如载有委托诉讼代理人（姓名、执业证号、律所、电话），逐位抽取到 agents，"
    "没有代理人时 agents 给空数组。"
)

# OCR 转录提示词（扫描件页面图片 → 纯文本）
_OCR_SYSTEM_PROMPT: str = (
    "你是 OCR 转录助手。输入是一份起诉状扫描件的单页图片，"
    "请将图片中的全部文字按阅读顺序完整转录为纯文本，"
    "保留段落换行，不要输出任何解释、注释或 markdown 标记。"
)


class ParsedParty(BaseModel):
    """LLM 抽取的单个当事人（宽松校验，最终以 GUI 表单 strict 校验为准）。

    Attributes:
        role: 诉讼地位（原告/被告/第三人）。
        party_type: 主体类型（自然人/法人/其他组织）。
        name: 姓名或单位名称。
        id_type: 证件类型。
        id_number: 证件号码（可能为空，回填后人工补全）。
        phone: 电话。
        address: 地址。
        legal_representative: 法定代表人/负责人（自然人为 None）。
        legal_rep_phone: 法定代表人手机号码。
        legal_rep_id_number: 法定代表人证件号码。
    """

    role: str = Field(default="原告")
    party_type: str = Field(default="自然人")
    name: str = Field(default="")
    id_type: str = Field(default="居民身份证")
    id_number: str = Field(default="")
    phone: str = Field(default="")
    address: str = Field(default="")
    legal_representative: str | None = Field(default=None)
    legal_rep_phone: str = Field(default="")
    legal_rep_id_number: str = Field(default="")

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        """诉讼地位归一化，非法值回退为原告。

        Args:
            value: LLM 输出的诉讼地位。

        Returns:
            归一化后的诉讼地位。
        """
        allowed_roles: frozenset[str] = frozenset({"原告", "被告", "第三人"})
        return value if value in allowed_roles else "原告"

    @field_validator("party_type")
    @classmethod
    def validate_party_type(cls, value: str) -> str:
        """主体类型归一化，非法值回退为自然人。

        Args:
            value: LLM 输出的主体类型。

        Returns:
            归一化后的主体类型（自然人/法人/其他组织）。
        """
        allowed_types: frozenset[str] = frozenset({"自然人", "法人", "其他组织"})
        return value if value in allowed_types else "自然人"

    @field_validator("id_type")
    @classmethod
    def validate_id_type(cls, value: str) -> str:
        """证件类型归一化，非法值回退为居民身份证。"""
        allowed_id_types: frozenset[str] = frozenset({"居民身份证", "统一社会信用代码", "护照"})
        return value if value in allowed_id_types else "居民身份证"


class ParsedAgent(BaseModel):
    """LLM 抽取的委托诉讼代理人（宽松校验）。

    Attributes:
        agent_type: 代理人类型（律师/法律服务工作者/其他）。
        name: 代理人姓名。
        id_type: 证件类型（与站点「代理人证件类型」选项对齐）。
        id_number: 证件号码（身份证号等）。
        license_number: 律师/基层法律服务工作者的执业证号。
        org: 律师事务所/法律服务所。
        phone: 电话。
        address: 地址。
    """

    agent_type: str = Field(default="律师")
    name: str = Field(default="")
    id_type: str = Field(default="居民身份证")
    id_number: str = Field(default="")
    license_number: str = Field(default="")
    org: str = Field(default="")
    phone: str = Field(default="")
    address: str = Field(default="")

    @field_validator("id_type")
    @classmethod
    def validate_id_type(cls, value: str) -> str:
        """证件类型归一化，非法值回退为居民身份证。

        Args:
            value: LLM 输出的证件类型。

        Returns:
            归一化后的证件类型。
        """
        return value if value in AGENT_ID_TYPES else "居民身份证"

    @field_validator("agent_type")
    @classmethod
    def validate_agent_type(cls, value: str) -> str:
        """代理人类型归一化，非法值回退为律师。

        Args:
            value: LLM 输出的代理人类型。

        Returns:
            归一化后的代理人类型。
        """
        allowed: frozenset[str] = frozenset({"律师", "法律服务工作者", "其他"})
        return value if value in allowed else "律师"


class ParsedComplaint(BaseModel):
    """LLM 抽取的诉状结构化结果。

    Attributes:
        court_name: 受诉法院全称。
        case_type: 案件类型。
        cause_of_action: 案由。
        lawsuit_amount: 诉讼标的额（元）。
        claims: 诉讼请求列表。
        facts_and_reasons: 事实与理由。
        parties: 当事人列表。
        agents: 委托诉讼代理人列表。
    """

    court_name: str = Field(default="")
    case_type: str = Field(default="民事")
    cause_of_action: str = Field(default="")
    lawsuit_amount: float = Field(default=0.0, ge=0)
    claims: list[str] = Field(default_factory=list)
    facts_and_reasons: str = Field(default="")
    parties: list[ParsedParty] = Field(default_factory=list)
    agents: list[ParsedAgent] = Field(default_factory=list)

    @field_validator("case_type")
    @classmethod
    def validate_case_type(cls, value: str) -> str:
        """案件类型归一化，非法值回退为民事。"""
        return value if value in ("民事", "行政", "执行") else "民事"


class ComplaintParser:
    """诉状解析器：文本提取 + LLM 结构化抽取。

    大模型与 OCR 配置统一由 filing.llm 从工作台 config.json 的 llm 节读取。

    Attributes:
        settings: 全局配置实例。
    """

    def __init__(self, settings: Settings) -> None:
        """初始化解析器。

        Args:
            settings: 全局配置实例（提供 llm 节配置）。
        """
        self.settings: Settings = settings

    # ---- 对外主入口 ----

    def parse(
        self, complaint_path: Path, progress_cb: Callable[[str], None] | None = None
    ) -> ParsedComplaint:
        """解析诉状文件，返回结构化结果。

        Args:
            complaint_path: 诉状文件路径（.docx 或 .pdf）。
            progress_cb: 阶段进度回调（入参为阶段描述文本），供界面弹窗展示；可为 None。

        Returns:
            校验后的 ParsedComplaint。

        Raises:
            ValueError: 文件类型不支持或 LLM 输出无法解析为 JSON。
            FileNotFoundError: 文件不存在。
            RuntimeError: LLM 接口调用失败。
        """

        def report(stage: str) -> None:
            """安全上报阶段进度：回调异常不影响解析主流程。"""
            if progress_cb is not None:
                try:
                    progress_cb(stage)
                except Exception:  # noqa: BLE001 - 进度展示失败不应中断解析
                    logger.debug("解析进度回调异常", exc_info=True)

        resolved: Path = complaint_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"诉状文件不存在：{resolved}")
        if resolved.suffix.lower() not in _SUPPORTED_SUFFIXES:
            raise ValueError(
                f"仅支持 {sorted(_SUPPORTED_SUFFIXES)} 两种格式，"
                "其他格式请先另存为 Word(docx) 或 PDF"
            )

        report(f"正在提取文本：{resolved.name}")
        text: str = self._extract_text(resolved)
        # 扫描件判定：无可提取文字的 PDF 自动改走多模态识别
        if len(text.strip()) < _MIN_TEXT_LENGTH:
            if resolved.suffix.lower() == ".pdf":
                logger.info("PDF 无可提取文字，判定为扫描件，改用多模态模型识别")
                report("PDF 为扫描件，正在逐页转图（约 150dpi）…")
                text = self._ocr_pdf(resolved)
            else:
                raise ValueError("docx 中未提取到文字内容，请确认文件为文字版诉状")
        logger.info("诉状文本提取完成：%s（%d 字）", resolved.name, len(text))
        report(f"文本提取完成（{len(text)} 字），正在调用模型识别…")
        raw_json: str = self._chat_completion(text)
        report("模型返回结果，正在解析为结构化数据…")
        parsed: ParsedComplaint = self._parse_json(raw_json)
        logger.info(
            "诉状解析完成：法院=%s 案由=%s 当事人=%d 诉请=%d 条",
            parsed.court_name or "未识别", parsed.cause_of_action or "未识别",
            len(parsed.parties), len(parsed.claims),
        )
        return parsed

    # ---- 文本提取 ----

    def _extract_text(self, path: Path) -> str:
        """按文件类型提取全文文本。

        Args:
            path: 诉状文件路径。

        Returns:
            提取的全文文本。

        Raises:
            RuntimeError: 文本提取失败。
        """
        try:
            if path.suffix.lower() == ".docx":
                return self._extract_docx(path)
            return self._extract_pdf(path)
        except RuntimeError:
            raise
        except Exception as error:
            # 加密 / 损坏的 PDF 与 docx 会抛第三方库异常（不在 OSError/ValueError 体系内）
            raise RuntimeError(f"诉状文本提取失败（文件可能已加密或损坏）：{error}") from error

    @staticmethod
    def _extract_docx(path: Path) -> str:
        """提取 docx 全文（正文段落 + 表格单元格，按文档顺序拼接）。

        Args:
            path: docx 文件路径。

        Returns:
            全文文本（段落以换行连接）。
        """
        document = Document(str(path))
        parts: list[str] = []
        for paragraph in document.paragraphs:
            if paragraph.text.strip():
                parts.append(paragraph.text.strip())
        for table in document.tables:
            for row in table.rows:
                cells: list[str] = [cell.text.strip() for cell in row.cells]
                parts.append(" ".join(cell for cell in cells if cell))
        return "\n".join(parts)

    @staticmethod
    def _extract_pdf(path: Path) -> str:
        """提取 PDF 全文（逐页拼接，PyMuPDF 文本层）。

        Args:
            path: PDF 文件路径。

        Returns:
            全文文本。
        """
        parts: list[str] = []
        with fitz.open(str(path)) as pdf:
            for page in pdf:
                page_text: str = page.get_text("text")
                if page_text.strip():
                    parts.append(page_text.strip())
        return "\n".join(parts)

    # ---- LLM 调用 ----

    def _load_model_config(self) -> dict[str, str]:
        """加载默认供应商配置（经 filing.llm 读取与校验）。

        Returns:
            含 api_key/base_url/model 的供应商配置。

        Raises:
            ValueError: 未配置接口地址或模型名称。
        """
        provider: dict[str, Any] = provider_config(self.settings)
        logger.info(
            "使用 LLM 供应商：%s（模型：%s）", provider.get("name", "未命名"), provider["model"]
        )
        return {
            "api_key": provider["api_key"],
            "base_url": provider["base_url"],
            "model": provider["model"],
        }

    def _chat_completion(self, complaint_text: str) -> str:
        """调用 OpenAI 兼容 chat/completions 接口抽取结构化信息。

        Args:
            complaint_text: 诉状全文。

        Returns:
            LLM 返回的文本（应为 JSON）。

        Raises:
            RuntimeError: 接口调用失败或返回结构异常。
        """
        provider: dict[str, str] = self._load_model_config()
        payload: dict = {
            "model": provider["model"],
            "temperature": _EXTRACTION_TEMPERATURE,
            "messages": [
                {"role": "system", "content": _EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": f"起诉状全文如下：\n\n{complaint_text}"},
            ],
        }
        return self._post_chat(provider, payload)

    def _ocr_pdf(self, path: Path) -> str:
        """对扫描件 PDF 逐页转图并转录全文（按 OCR 引擎配置，RapidOCR 兜底）。

        引擎为 cloud 时优先调用云端多模态模型，失败自动降级
        RapidOCR 本地识别；引擎为 rapid 时直接使用 RapidOCR。

        Args:
            path: PDF 文件路径。

        Returns:
            转录的全文文本。

        Raises:
            RuntimeError: 转图失败，或所选引擎与本地兜底识别均失败。
        """
        images: list[Image.Image] = []
        try:
            with fitz.open(str(path)) as pdf:
                for page in pdf:
                    pix: fitz.Pixmap = page.get_pixmap(dpi=_OCR_RESOLUTION)
                    image: Image.Image = Image.open(io.BytesIO(pix.tobytes("jpeg")))
                    images.append(image.convert("RGB"))
        except (RuntimeError, OSError, ValueError) as error:
            raise RuntimeError(f"扫描件转图失败：{error}") from error
        if not images:
            raise RuntimeError("扫描件转图后未得到任何页面图片，请确认 PDF 未损坏")
        ocr_config: dict[str, str] = load_ocr_config(self.settings)
        if ocr_config["engine"] == "rapid":
            # 用户显式选择 RapidOCR：直接本地识别，不再尝试多模态模型
            logger.info("OCR 引擎：rapid（RapidOCR 本地识别）")
            try:
                return transcribe_images(images)
            except RuntimeError as ocr_error:
                hint: str = (
                    "" if rapidocr_available()
                    else "（需先执行：pip install rapidocr-onnxruntime）"
                )
                raise RuntimeError(f"RapidOCR 本地识别失败{hint}：{ocr_error}") from ocr_error
        logger.info("扫描件转图完成：%d 页，开始多模态转录", len(images))
        images_b64: list[str] = []
        for image in images:
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=_OCR_JPEG_QUALITY)
            images_b64.append(base64.b64encode(buffer.getvalue()).decode("ascii"))
        try:
            return self._chat_vision(images_b64)
        except RuntimeError as vision_error:
            # 视觉模型转录失败（云端接口异常等）时降级 RapidOCR 本地识别，
            # 文本照常进入大模型结构化提取。
            logger.warning("多模态转录失败，尝试 RapidOCR 本地兜底：%s", vision_error)
            try:
                return transcribe_images(images)
            except RuntimeError as ocr_error:
                hint: str = (
                    "" if rapidocr_available()
                    else "（本地兜底需先执行：pip install rapidocr-onnxruntime）"
                )
                raise RuntimeError(
                    f"多模态转录与本地兜底识别均失败{hint}。"
                    f"转录错误：{vision_error}；本地识别错误：{ocr_error}"
                ) from ocr_error

    def _chat_vision(self, images_b64: list[str]) -> str:
        """按 OCR 引擎配置调用云端多模态模型将扫描件页面图片转录为纯文本。

        引擎来自工作台 config.json 的 llm 节（模型设置可改）：cloud 走 OpenAI
        兼容云端接口；引擎为 rapid 时由上游直接走本地识别，不进入本方法。

        Args:
            images_b64: 各页 JPEG 图像的 base64 列表。

        Returns:
            转录全文。

        Raises:
            RuntimeError: 引擎配置不完整或接口调用失败。
        """
        ocr_config: dict[str, str] = load_ocr_config(self.settings)
        engine: str = ocr_config["engine"]
        provider: dict[str, str] = {
            "api_key": ocr_config["cloud_key"],
            "base_url": normalize_base_url(ocr_config["cloud_url"]),
            "model": ocr_config["cloud_model"],
        }
        if not provider["base_url"] or not provider["model"]:
            raise RuntimeError(
                "OCR 引擎配置不完整（服务地址 / 模型名为空），"
                "请在「模型设置 → OCR 识别引擎」中补全后重试"
            )
        logger.info(
            "OCR 引擎：%s（模型：%s，地址：%s）",
            engine, provider["model"], provider["base_url"],
        )
        content: list[dict] = [{"type": "text", "text": _OCR_SYSTEM_PROMPT}]
        for image_b64 in images_b64:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                }
            )
        payload: dict = {
            "model": provider["model"],
            "temperature": _OCR_TEMPERATURE,
            "messages": [{"role": "user", "content": content}],
        }
        return self._post_chat(provider, payload)

    def _post_chat(self, provider: dict[str, str], payload: dict) -> str:
        """发送 chat/completions 请求并返回模型文本输出。

        生成参数复用工作台 config.json 的 filing.generation 节：
        max_tokens/top_p/timeout 取该节；temperature 若调用方未显式指定
        （如抽取任务固定低温）则取该节默认；供应商条目的 timeout 字段
        可覆盖生成参数中的超时。

        Args:
            provider: 供应商配置（提供 api_key/base_url）。
            payload: 请求体（可含调用方显式指定的 temperature 等参数）。

        Returns:
            模型返回的文本。

        Raises:
            RuntimeError: 接口调用失败或返回结构异常。
        """
        generation: dict[str, float | int] = load_generation_params(self.settings)
        payload.setdefault("temperature", generation["temperature"])
        payload.setdefault("max_tokens", generation["max_tokens"])
        payload.setdefault("top_p", generation["top_p"])
        # 深度思考模型：转录 / 抽取这类确定性任务显式关闭思考，否则默认开思考
        # 导致单次调用耗时数分钟、token 限额被思维链挤占；其他供应商无此参数，不传。
        # 火山方舟 doubao-seed 系列、DeepSeek（deepseek-flash，2026-09-10 起默认开思考）。
        if "volces.com" in provider["base_url"] or "deepseek.com" in provider["base_url"]:
            payload.setdefault("thinking", {"type": "disabled"})
        timeout_seconds: int = int(provider.get("timeout", generation["timeout"]))
        url: str = provider["base_url"].rstrip("/") + "/chat/completions"
        headers: dict[str, str] = {
            "Authorization": f"Bearer {provider['api_key']}",
            "Content-Type": "application/json",
        }
        # 连接失败 / 服务端 5xx 自动重试 2 次（指数退避）；4xx 等确定性错误不重试
        body_text: str | None = None
        for attempt in range(3):
            request = Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urlopen(request, timeout=timeout_seconds) as response:
                    body_text = response.read().decode("utf-8")
                break
            except HTTPError as error:
                # 4xx 为客户端的确定性错误（密钥/参数问题），重试无意义
                retryable: bool = error.code >= 500
                if attempt >= 2 or not retryable:
                    raise RuntimeError(
                        f"LLM 接口调用失败：HTTP {error.code} {error.reason}"
                    ) from error
                logger.warning(
                    "LLM 接口第 %d 次调用失败（HTTP %d），%d 秒后重试",
                    attempt + 1, error.code, 2 * (attempt + 1),
                )
                time.sleep(2 * (attempt + 1))
            except (URLError, TimeoutError, OSError) as error:
                # 连接被拒、DNS 失败、读超时等，按网络类错误重试
                if attempt >= 2:
                    raise RuntimeError(f"LLM 接口调用失败：{error}") from error
                logger.warning(
                    "LLM 接口第 %d 次调用失败，%d 秒后重试：%s",
                    attempt + 1, 2 * (attempt + 1), error,
                )
                time.sleep(2 * (attempt + 1))
        if body_text is None:  # 理论不可达（循环内要么 break 要么抛错）
            raise RuntimeError("LLM 接口调用失败：未获得响应")
        try:
            body: dict = json.loads(body_text)
        except json.JSONDecodeError as error:
            # 服务端返回 HTML 错误页等非 JSON 内容（网关故障）
            raise RuntimeError("LLM 返回内容不是 JSON（可能为网关错误页），请稍后重试") from error
        try:
            content: str = body["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as error:
            raise RuntimeError(f"LLM 返回结构异常：{body}") from error
        if not content.strip():
            finish = body.get("choices", [{}])[0].get("finish_reason")
            raise RuntimeError(
                f"LLM 未返回正文（finish_reason={finish}）；"
                "若为 DeepSeek 请确认模型名为 deepseek-flash（旧名 deepseek-chat 已停用）"
            )
        return content

    # ---- 结果解析 ----

    @staticmethod
    def _parse_json(raw_text: str) -> ParsedComplaint:
        """从 LLM 输出文本中稳健提取 JSON 并构建 ParsedComplaint。

        兼容 markdown 代码块包裹、前后多余说明文本等情况。

        Args:
            raw_text: LLM 原始输出。

        Returns:
            ParsedComplaint 实例。

        Raises:
            ValueError: 无法从中提取合法 JSON。
        """
        candidate: str = raw_text.strip()
        fenced_match: re.Pattern[str] | None = re.search(
            r"```(?:json)?\s*(\{.*?\})\s*```", candidate, re.DOTALL
        )
        if fenced_match:
            candidate = fenced_match.group(1)
        else:
            start: int = candidate.find("{")
            end: int = candidate.rfind("}")
            if start >= 0 and end > start:
                candidate = candidate[start : end + 1]
        try:
            data: dict = json.loads(candidate)
        except json.JSONDecodeError as error:
            raise ValueError(f"LLM 输出无法解析为 JSON：{raw_text[:200]}…") from error
        return ParsedComplaint.model_validate(data)
