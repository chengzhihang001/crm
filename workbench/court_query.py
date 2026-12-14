"""法院「立案进展」查询模块：在日志系统页面内复现原立案工具的查询界面。

流程与乐意尔半自动立案工具保持一致：
1. 用户在日志系统页面填写账号类型/账号/密码，点击「登录并查询」；
2. 后台用 Playwright 启动系统 Edge 打开人民法院在线服务，自动切换账号类型
   标签并填充账号密码（合规边界：不代填验证码、不点击登录，由本人完成后人工
   点击登录）；
3. 已保存登录会话（含复用立案工具的会话）时直接进入「我的立案」；
4. 解析八阶段统计与立案列表文本，回传到页面展示，浏览器窗口同时保留供查看。

账号库说明（AccountStore）：
- 支持从 Excel/CSV 导入多个账号，密码字段用 Windows DPAPI 加密后落盘
  （绑定本机当前用户，拷贝到其他机器无法解密）；
- 对外只输出打码账号（如 138*****34），完整号码不出现在前端与日志中；
- 只提供导入，不提供导出。
"""

from __future__ import annotations

import base64
import binascii
import csv
import ctypes
import functools
import hashlib
import io
import json
import logging
import os
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

logger: logging.Logger = logging.getLogger(__name__)

# 安装包自带的账号明文种子文件名：首次启动导入成本机密文后立即删除
SEED_FILENAME: str = "accounts.seed.json"

# 人民法院在线服务地址
BASE_URL: str = "https://zxfw.court.gov.cn"
APP_ENTRY_URL: str = "https://zxfw.court.gov.cn/zxfw/index.html"
# 登录态判定：登录后才可见的头部入口文本（登录页 DOM 中该节点存在但隐藏）
LOGIN_MARKER_TEXT: str = "适老服务"
# 「我的立案」导航入口文本
MY_FILING_NAV_TEXT: str = "我的立案"
# 账号类型 -> 平台登录页标签文本（个人/法人/律师）
ACCOUNT_TAB_TEXTS: dict[str, str] = {
    "personal": "个人用户",
    "legal": "法人用户",
    "lawyer": "律师用户",
}
# 法院平台定义的八种立案申请阶段
FILING_STAGES: tuple[str, ...] = (
    "待提交", "待审核", "待补充材料", "审核通过", "审核不通过", "已立案", "不予立案", "全部",
)
# 等待人工登录的最长时长（秒）
LOGIN_TIMEOUT_SECONDS: int = 600
# 登录状态轮询间隔（毫秒）
LOGIN_POLL_MS: int = 250
# 登录态复核间隔（毫秒），避免每次轮询都执行 DOM 检测
LOGIN_CHECK_MS: int = 1500
# 面板窗口初始尺寸
VIEW_WIDTH: int = 1280
VIEW_HEIGHT: int = 860
# 等待页面首次加载就绪的最长时长（秒）
PAGE_READY_TIMEOUT_SECONDS: int = 60
# 等待登录表单渲染并完成自动填充的最长时长（秒）
CREDENTIAL_FILL_TIMEOUT_SECONDS: int = 30
# 状态日志最多保留条数
_MAX_LOGS: int = 50


def summarize_filing_stages(body_text: str) -> list[str]:
    """从「我的立案」页面文本解析八阶段统计。

    Args:
        body_text: 页面正文文本。

    Returns:
        形如「待审核: 2」的统计行；未解析到时为空列表。
    """
    found: list[str] = []
    for stage in FILING_STAGES:
        match: re.Match[str] | None = re.search(  # type: ignore[type-arg]
            rf"{re.escape(stage)}\D{{0,15}}?(\d+)", body_text
        )
        if match:
            found.append(f"{stage}: {match.group(1)}")
    return found


def _mask_account(account: str) -> str:
    """对账号（手机号/证件号）打码展示：保留前 3 位与后 2 位，中间全部隐藏。"""
    account = re.sub(r"\s+", "", account or "")
    if len(account) <= 5:
        return "*****"
    return f"{account[:3]}*****{account[-2:]}"


# 账号类型归一化：导入文件里可能出现中文/英文写法
_TYPE_ALIASES: dict[str, str] = {
    "个人用户": "personal", "个人": "personal", "personal": "personal",
    "法人用户": "legal", "法人": "legal", "legal": "legal",
    "律师用户": "lawyer", "律师": "lawyer", "lawyer": "lawyer",
}

# 可选拼音匹配：安装了 pypinyin 时启用，未安装时退化为纯文字匹配
try:
    from pypinyin import Style, lazy_pinyin
except ImportError:  # 拼音库缺失不影响启动与使用
    Style = None  # type: ignore[assignment]
    lazy_pinyin = None  # type: ignore[assignment]

# 拼音命中在排序上的惩罚值（排在所有文字命中之后）
_PINYIN_PENALTY: int = 3
# 拼音命中徽章后缀
_PINYIN_SUFFIX: str = "（拼音）"
# 参与检索的字段：(字段名, 记录取值键, 排序权重, 是否参与拼音匹配)
_SEARCH_FIELDS: tuple[tuple[str, str, int, bool], ...] = (
    ("户名", "holder_name", 0, True),
    ("备注", "remark", 1, True),
    ("账号", "account", 2, False),
    ("证件号码", "cert_number", 3, False),
    ("类型", "type_label", 4, False),
)
_FIELD_WEIGHT: dict[str, int] = {name: weight for name, _k, weight, _p in _SEARCH_FIELDS}

# 账号导入模板列（与乐意尔半自动立案工具一致，两个项目可互相导入）
ACCOUNT_TEMPLATE_HEADERS: tuple[str, ...] = (
    "账号类型", "户名", "账号", "密码", "证件号码", "备注",
)
# 模板示例数据（仅作格式对照，正式导入前请替换或删除）
_ACCOUNT_TEMPLATE_SAMPLES: tuple[tuple[str, ...], ...] = (
    ("个人用户", "张三", "13800000000", "示例密码", "340101199001011234", "合肥分所"),
    ("法人用户", "合肥某某商贸有限公司", "13900000000", "示例密码",
     "91340100MA2XXXXXXX", "法人账号示例"),
)


def _normalize(text: str) -> str:
    """检索用规范化：全角转半角、转小写，只保留字母、数字、汉字。"""
    folded: str = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in folded if ch.isalnum())


@functools.lru_cache(maxsize=8192)
def _normalize_cached(text: str) -> str:
    """_normalize 的缓存版本（账号字段在多次检索中反复使用）。"""
    return _normalize(text)


def split_keywords(query: str) -> list[str]:
    """把输入拆成关键词列表（按空格与标点分词，逐词规范化、去重保序）。"""
    keywords: list[str] = []
    for token in re.split(r"[\W_]+", unicodedata.normalize("NFKC", query).lower()):
        if token and token not in keywords:
            keywords.append(token)
    return keywords


@functools.lru_cache(maxsize=4096)
def _pinyin_keys(text: str) -> tuple[str, str]:
    """返回规范化文本的（全拼连写, 首字母连写）；拼音库缺失时返回空串。"""
    if lazy_pinyin is None or not text:
        return "", ""
    full: str = "".join(
        lazy_pinyin(text, style=Style.NORMAL, errors="default")
    ).lower()
    initials: str = "".join(
        lazy_pinyin(text, style=Style.FIRST_LETTER, errors="default")
    ).lower()
    return full, initials


def _word_hits(fields: dict[str, str], keyword: str) -> set[str]:
    """判断单个关键词命中了记录的哪些字段。

    Args:
        fields: 字段名 -> 原始文本（含 type_label）。
        keyword: 已规范化的关键词。

    Returns:
        命中字段名集合；拼音命中带「（拼音）」后缀。
    """
    hits: set[str] = set()
    use_pinyin: bool = keyword.isascii() and keyword.isalpha()
    for name, key, _weight, pinyin_ok in _SEARCH_FIELDS:
        field_text: str = _normalize_cached(fields.get(key, ""))
        if keyword in field_text:
            hits.add(name)
            continue
        if use_pinyin and pinyin_ok:
            full, initials = _pinyin_keys(field_text)
            if keyword in initials or (len(keyword) >= 2 and keyword in full):
                hits.add(f"{name}{_PINYIN_SUFFIX}")
    return hits


def _rank_record(fields: dict[str, str], keywords: list[str]) -> int | None:
    """计算记录的相关度得分（越小越靠前）；任一关键词未命中返回 None。

    与原立案工具规则一致：全部关键词均需命中（可分布在不同字段），
    按命中字段的最高权重求和，拼音命中额外加惩罚。
    """
    total: int = 0
    for keyword in keywords:
        hits: set[str] = _word_hits(fields, keyword)
        if not hits:
            return None
        total += min(
            _FIELD_WEIGHT[label.replace(_PINYIN_SUFFIX, "")]
            + (_PINYIN_PENALTY if label.endswith(_PINYIN_SUFFIX) else 0)
            for label in hits
        )
    return total


# ---------------- DPAPI 加密（绑定本机当前用户，拷走无法解密） ----------------

class _CRYPT_BLOB(ctypes.Structure):
    """CryptProtectData 所需的 CRYPT_INTEGER_BLOB 结构。"""
    _fields_ = [("cbData", ctypes.c_ulong),
                ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi_protect(text: str) -> str:
    """用 Windows DPAPI 加密文本，返回 base64 字符串。

    Args:
        text: 待加密明文。

    Returns:
        base64 编码的密文。

    Raises:
        OSError: DPAPI 调用失败时抛出。
    """
    raw: bytes = (text or "").encode("utf-8")
    in_blob: _CRYPT_BLOB = _CRYPT_BLOB(
        len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)),
                              ctypes.POINTER(ctypes.c_ubyte))
    )
    out_blob: _CRYPT_BLOB = _CRYPT_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(in_blob), "las-court-account", None, None, None, 0,
        ctypes.byref(out_blob),
    ):
        raise OSError("Windows DPAPI 加密失败（CryptProtectData）")
    try:
        return base64.b64encode(
            ctypes.string_at(out_blob.pbData, out_blob.cbData)
        ).decode()
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(token: str) -> str:
    """解密 dpapi_protect 产生的 base64 字符串（仅限本机本用户）。

    Args:
        token: base64 密文。

    Returns:
        解密后的明文。

    Raises:
        OSError: DPAPI 调用失败（含跨机器/跨用户解密、密文不是合法 base64）时抛出。
    """
    try:
        raw: bytes = base64.b64decode(token or "")
    except (binascii.Error, ValueError) as error:
        # 密文损坏时统一按解密失败处理，调用方只需捕获 OSError
        raise OSError("账号密文格式错误（base64 解码失败）") from error
    in_blob: _CRYPT_BLOB = _CRYPT_BLOB(
        len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)),
                              ctypes.POINTER(ctypes.c_ubyte))
    )
    out_blob: _CRYPT_BLOB = _CRYPT_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob),
    ):
        raise OSError("Windows DPAPI 解密失败（数据可能来自其他电脑/用户）")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _cell_text(value: Any) -> str:
    """把表格单元格统一转成干净文本，避免数字精度与空值污染账号。

    Args:
        value: Excel/CSV 单元格原始值。

    Returns:
        str: 去空白后的文本；None/NaN/NaT 返回空串；
        整数值的浮点（如 13812345678.0）去掉小数尾。
    """
    if value is None:
        return ""
    if isinstance(value, float):
        if value != value:  # NaN
            return ""
        if value.is_integer():
            return str(int(value))
    text: str = str(value).strip()
    if text.lower() in ("nan", "nat", "none"):
        return ""
    return text


def _excel_rows(filename: str, data: bytes) -> list[dict[str, Any]]:
    """读取 Excel 首个非空工作表，保持数字单元格的原始精度。

    pandas 默认会把长数字转成浮点，18 位身份证会丢精度；这里直接用
    openpyxl / xlrd 读取单元格，整数保持整数，后续统一转文本。

    Args:
        filename: 文件名（按扩展名区分 xlsx / xls）。
        data: 文件二进制内容。

    Returns:
        list[dict]: 每行一条记录（表头 → 值）。
    """
    if filename.endswith(".xls"):
        import xlrd
        book = xlrd.open_workbook(file_contents=data)
        for sheet in book.sheets():
            if sheet.nrows <= 1:
                continue
            headers = [str(sheet.cell_value(0, c)).strip() for c in range(sheet.ncols)]
            out: list[dict[str, Any]] = []
            for r in range(1, sheet.nrows):
                rec: dict[str, Any] = {}
                for c, header in enumerate(headers):
                    if not header:
                        continue
                    cell = sheet.cell(r, c)
                    value: Any = cell.value
                    if cell.ctype == xlrd.XL_CELL_NUMBER and isinstance(value, float) \
                            and value.is_integer():
                        value = int(value)
                    rec[header] = value
                out.append(rec)
            return out
        return []
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    for sheet in book.worksheets:
        rows_iter = sheet.iter_rows(values_only=True)
        header_row: tuple[Any, ...] | None = None
        for row in rows_iter:
            if row and any(v not in (None, "") for v in row):
                header_row = row
                break
        if not header_row:
            continue
        headers = [str(v).strip() if v is not None else "" for v in header_row]
        out = []
        for row in rows_iter:
            if row is None or all(v in (None, "") for v in row):
                continue
            rec = {headers[i]: row[i] for i in range(min(len(headers), len(row)))
                   if headers[i]}
            if rec:
                out.append(rec)
        if out:
            return out
    return []


_ACCOUNT_SEPARATORS = re.compile(r"[\s\-－—–]+")


def _normalize_account(text: str) -> str:
    """归一化登录账号，避免同一手机号因空格/短横被当成两个账号。

    Args:
        text: 原始账号文本。

    Returns:
        str: 手机号形式的账号去掉分隔符后的文本；含字母等非数字内容时保持原样。
    """
    value: str = str(text or "").strip()
    if not value:
        return ""
    stripped: str = _ACCOUNT_SEPARATORS.sub("", value)
    return stripped if stripped.isdigit() else value


def parse_account_file(filename: str, data: bytes) -> list[dict[str, str]]:
    """解析导入的账号文件（Excel/CSV）。

    Args:
        filename: 原始文件名（按扩展名判断格式）。
        data: 文件二进制内容。

    Returns:
        账号列表 [{account_type, account, password, holder_name, cert_number, remark}]；
        列名兼容半自动立案工具的模板「账号类型 / 户名 / 账号 / 密码 / 证件号码 / 备注」，
        同时兼容旧写法：类型、姓名/名称、手机号/电话/账号名、口令、身份证号等。

    Raises:
        ValueError: 格式不支持或没有可用数据时抛出。
    """
    rows: list[dict[str, Any]]
    name: str = (filename or "").lower()
    if name.endswith(".csv"):
        text: str | None = None
        for enc in ("utf-8-sig", "gbk", "utf-8"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("CSV 文件编码无法识别（请另存为 UTF-8 或 GBK）")
        rows = list(csv.DictReader(io.StringIO(text)))
    elif name.endswith((".xlsx", ".xlsm", ".xls")):
        try:
            rows = _excel_rows(name, data)
        except ImportError as error:
            raise ValueError("缺少 Excel 解析组件（openpyxl / xlrd）") from error
    else:
        raise ValueError("仅支持 .xlsx / .xlsm / .xls / .csv 文件")

    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        norm: dict[str, str] = {
            str(k).strip().lower(): _cell_text(v)
            for k, v in row.items() if k is not None
        }
        account: str = next((norm[k] for k in ("账号", "手机号", "电话", "账号名")
                             if norm.get(k)), "")
        account = _normalize_account(account)
        password: str = next((norm[k] for k in ("密码", "口令") if norm.get(k)), "")
        if not account or not password:
            continue  # 缺账号或缺密码的行无法用于登录，跳过
        if account in seen:
            continue  # 按账号去重
        raw_type: str = next((norm[k] for k in ("账号类型", "类型") if norm.get(k)), "")
        # 户名：个人=姓名、法人=企业名称；备注单独一列
        holder: str = next((norm[k] for k in ("户名", "姓名", "名称") if norm.get(k)), "")
        cert: str = next((norm[k] for k in
                          ("身份证号", "证件号码", "证件号", "身份证",
                           "执业证号", "信用代码", "统一社会信用代码") if norm.get(k)), "")
        remark: str = next((norm[k] for k in ("备注",) if norm.get(k)), "")
        seen.add(account)
        result.append({
            "account_type": _TYPE_ALIASES.get(raw_type.lower(), "personal"),
            "account": account, "password": password,
            "holder_name": holder, "cert_number": cert, "remark": remark,
        })
    if not result:
        raise ValueError("文件中没有可用账号（需要「账号」「密码」两列非空）")
    return result


def build_account_template() -> bytes:
    """生成账号导入模板（.xlsx），列格式与半自动立案工具保持一致。

    六列顺序为「账号类型 / 户名 / 账号 / 密码 / 证件号码 / 备注」，
    账号类型列带下拉选项；账号、密码、证件号码列预设文本格式，
    避免 Excel 丢失手机号前导零或把长证件号转成科学计数法。
    两个项目共用同一模板，导出文件可直接互相导入。

    Returns:
        bytes: xlsx 文件二进制内容。

    Raises:
        ValueError: 缺少 openpyxl 组件时抛出。
    """
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.datavalidation import DataValidation
    except ImportError as error:
        raise ValueError("缺少 Excel 组件（openpyxl），无法生成模板") from error

    book = Workbook()
    sheet = book.active
    sheet.title = "账号"
    sheet.append(list(ACCOUNT_TEMPLATE_HEADERS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EAF4EF")
        cell.alignment = Alignment(horizontal="center")
    widths: tuple[int, ...] = (12, 24, 18, 16, 26, 18)
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(idx)].width = width
        # 账号/密码/证件号码整列预设文本格式，避免用户新增行时前导零被吃掉
        if idx in (3, 4, 5):
            sheet.column_dimensions[get_column_letter(idx)].number_format = "@"
    # 示例数据仅作格式对照：导入前请替换或删除
    for row_idx, sample in enumerate(_ACCOUNT_TEMPLATE_SAMPLES, start=2):
        for col_idx, value in enumerate(sample, start=1):
            cell = sheet.cell(row=row_idx, column=col_idx, value=value)
            if col_idx in (3, 4, 5):
                cell.number_format = "@"
    validator = DataValidation(type="list", formula1='"个人用户,法人用户,律师用户"',
                               allow_blank=False)
    validator.errorTitle = "账号类型有误"
    validator.error = "请选择：个人用户 / 法人用户 / 律师用户"
    sheet.add_data_validation(validator)
    validator.add("A2:A200")
    buffer = io.BytesIO()
    book.save(buffer)
    logger.info("账号导入模板已生成：%d 列，%d 行示例",
                len(ACCOUNT_TEMPLATE_HEADERS), len(_ACCOUNT_TEMPLATE_SAMPLES))
    return buffer.getvalue()


class AccountStore:
    """本机法院账号库：账号与密码均用 DPAPI 加密落盘，只导入不导出。

    对外接口只输出打码账号；完整号码与密码仅在本机内存中解密使用。
    """

    def __init__(self, data_dir: str | Path) -> None:
        """初始化账号库。

        首次启动时（安装包自带明文种子、本机还没有账号库）自动把种子导入为
        本机 DPAPI 密文并删除种子文件，使内部安装包换电脑后账号库仍可用。

        Args:
            data_dir: 数据目录（存放 accounts.json）。
        """
        self.path: Path = Path(data_dir) / "accounts.json"
        self.seed_path: Path = self.path.with_name(SEED_FILENAME)
        self._lock: threading.Lock = threading.Lock()
        self._import_seed()

    def _import_seed(self) -> None:
        """把安装包附带的明文种子导入为本机密文账号库。

        仅在账号库不存在且种子文件存在时执行：用本机 DPAPI 逐条加密后原子写盘，
        写盘成功后删除种子文件；任何异常都只记日志、保留种子，不影响程序启动。
        已有账号库时完全不动，避免覆盖用户自建的账号。
        """
        if self.path.is_file() or not self.seed_path.is_file():
            return
        try:
            payload: Any = json.loads(self.seed_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.error("账号种子文件无法解析，已跳过导入：%s",
                         self.seed_path, exc_info=True)
            return
        seeds: Any = payload.get("accounts") if isinstance(payload, dict) else None
        if not isinstance(seeds, list) or not seeds:
            logger.warning("账号种子文件没有有效记录，已跳过导入：%s", self.seed_path)
            return
        items: list[dict[str, Any]] = []
        try:
            for seed in seeds:
                if not isinstance(seed, dict):
                    continue
                account: str = str(seed.get("account", ""))
                items.append({
                    "id": str(seed.get("id") or uuid.uuid4().hex[:12]),
                    "account_type": str(seed.get("account_type") or "personal"),
                    "account_masked": str(seed.get("account_masked")
                                          or _mask_account(account)),
                    "account_enc": dpapi_protect(account),
                    "password_enc": dpapi_protect(str(seed.get("password", ""))),
                    "cert_enc": dpapi_protect(str(seed.get("cert_number", ""))),
                    "holder_name": str(seed.get("holder_name") or ""),
                    "remark": str(seed.get("remark") or ""),
                    "added_at": str(seed.get("added_at") or ""),
                })
        except OSError:
            logger.error("账号种子导入失败（DPAPI 加密异常），种子已保留：%s",
                         self.seed_path, exc_info=True)
            return
        if not items:
            return
        try:
            self._save(items)
        except OSError:
            logger.error("账号种子导入失败（账号库写入异常），种子已保留：%s",
                         self.seed_path, exc_info=True)
            return
        try:
            self.seed_path.unlink()
        except OSError:
            logger.warning("账号种子文件删除失败：%s", self.seed_path, exc_info=True)
        logger.info("已从安装种子导入 %d 条立案账号（本机 DPAPI 加密）", len(items))

    def _load(self) -> list[dict[str, Any]]:
        """从磁盘读取账号列表；文件不存在时返回空列表。

        文件存在但内容损坏时把原文件改名为 ``accounts.json.corrupt-<时间>``
        留存现场并记错误日志，随后返回空列表：否则后续导入会直接覆盖，
        622 条账号会在无声无息中全部丢失。

        Returns:
            账号记录列表。
        """
        if not self.path.is_file():
            return []
        try:
            obj: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
            items: list[dict[str, Any]] = obj.get("accounts") or []
            return items if isinstance(items, list) else []
        except (OSError, ValueError):
            logger.error("账号库文件损坏，已隔离留存：%s", self.path, exc_info=True)
            self._quarantine()
            return []

    def _quarantine(self) -> None:
        """把损坏的账号库改名留存，避免下一次保存把现场覆盖掉。"""
        stamp: str = datetime.now().strftime("%Y%m%d%H%M%S")
        try:
            self.path.replace(self.path.with_name(
                f"{self.path.name}.corrupt-{stamp}"))
        except OSError:
            logger.warning("账号库隔离改名失败", exc_info=True)

    def _save(self, items: list[dict[str, Any]]) -> None:
        """把账号列表原子写回磁盘（先写临时文件再替换，避免写一半损坏账号库）。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp: Path = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps({"accounts": items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def list_masked(self) -> list[dict[str, str]]:
        """返回打码账号清单（含户名/备注，不含完整号码、证件号与密码）。"""
        with self._lock:
            items: list[dict[str, Any]] = self._load()
        return [{
            "id": str(it.get("id", "")),
            "account_type": str(it.get("account_type", "personal")),
            "account_masked": str(it.get("account_masked", "*****")),
            "holder_name": str(it.get("holder_name", "")),
            "remark": str(it.get("remark", "")),
        } for it in items]

    def _search_fields(self, it: dict[str, Any]) -> dict[str, str]:
        """构造单条记录的检索字段（含解密后的完整账号与证件号）。

        解密失败时按空串处理（该条仍可按户名/备注检索）。
        """
        try:
            account: str = dpapi_unprotect(str(it.get("account_enc", "")))
        except OSError:
            account = ""
        try:
            cert: str = dpapi_unprotect(str(it.get("cert_enc", "")))
        except OSError:
            cert = ""
        account_type: str = str(it.get("account_type", "personal"))
        return {
            "holder_name": str(it.get("holder_name", "")),
            "remark": str(it.get("remark", "")),
            "account": account,
            "cert_number": cert,
            "type_label": {"personal": "个人用户", "legal": "法人用户",
                           "lawyer": "律师用户"}.get(account_type, account_type),
        }

    def search(self, query: str, limit: int = 20) -> list[dict[str, str]]:
        """模糊检索账号库（多关键词全命中，按相关度排序）。

        检索字段：户名/备注/账号（完整号码，仅本机）/证件号码/类型；
        纯字母关键词额外匹配户名与备注的拼音（安装 pypinyin 时）。
        返回结果与清单接口一致，不含完整号码与证件号。

        Args:
            query: 用户输入的检索文本（支持空格分隔多关键词）。
            limit: 最多返回条数。

        Returns:
            打码账号列表，按相关度排序；空关键词返回全部账号。
        """
        with self._lock:
            items: list[dict[str, Any]] = self._load()
        keywords: list[str] = split_keywords(query)
        if not keywords:
            return self.list_masked()[:limit]
        scored: list[tuple[int, int, dict[str, str]]] = []
        for index, it in enumerate(items):
            fields: dict[str, str] = self._search_fields(it)
            score: int | None = _rank_record(fields, keywords)
            if score is None:
                continue
            masked: dict[str, str] = {
                "id": str(it.get("id", "")),
                "account_type": str(it.get("account_type", "personal")),
                "account_masked": str(it.get("account_masked", "*****")),
                "holder_name": fields["holder_name"],
                "remark": fields["remark"],
            }
            scored.append((score, index, masked))
        scored.sort(key=lambda t: (t[0], t[1]))
        return [row for _s, _i, row in scored[:limit]]

    def import_rows(self, rows: list[dict[str, str]]) -> int:
        """导入账号（同账号覆盖更新，账号与密码均加密落盘）。

        以完整账号判断是否为同一账号（打码值会撞车，不能作为键）：已存在时覆盖
        账号类型、密码、户名、备注与证件号码（保留条目 ID），便于与原立案工具
        反复互相同步；不存在时新增。完整号码与密码只以密文落盘。

        Args:
            rows: parse_account_file 的返回值。

        Returns:
            本次实际新增的账号数（覆盖更新的条目不计数）。

        Raises:
            OSError: DPAPI 加密失败时抛出。
        """
        with self._lock:
            items: list[dict[str, Any]] = self._load()
            # 以完整账号作为去重键：打码号码（前 3 位 + 后 2 位）会撞车，
            # 例如多个手机号打码后相同，按打码去重会把不同账号合并丢失。
            index: dict[str, dict[str, Any]] = {}
            for it in items:
                index.setdefault(self._account_key(it), it)
            added: int = 0
            for row in rows:
                masked: str = _mask_account(row["account"])
                key: str = str(row["account"]).strip() or f"~{masked}"
                fields: dict[str, Any] = {
                    "account_type": row.get("account_type") or "personal",
                    "account_enc": dpapi_protect(row["account"]),
                    "password_enc": dpapi_protect(row["password"]),
                    "cert_enc": dpapi_protect(row.get("cert_number", "")),
                    "holder_name": row.get("holder_name") or "",
                    "remark": row.get("remark") or "",
                }
                exist: dict[str, Any] | None = index.get(key)
                if exist is not None:
                    exist.update(fields)
                    exist["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    continue
                item: dict[str, Any] = {
                    "id": uuid.uuid4().hex[:12],
                    "account_masked": masked,
                    **fields,
                    "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                items.append(item)
                index[key] = item
                added += 1
            self._save(items)
            return added

    @staticmethod
    def _account_key(item: dict[str, Any]) -> str:
        """返回库内条目的去重键：优先解密完整账号，失败时退回打码值。"""
        try:
            full: str = dpapi_unprotect(str(item.get("account_enc", ""))).strip()
        except OSError:
            full = ""
        return full or f"~{item.get('account_masked', '*****')}"

    def delete(self, account_id: str) -> int:
        """删除指定账号。

        Args:
            account_id: 账号条目 ID。

        Returns:
            删除的条数（0 表示未找到）。
        """
        with self._lock:
            items: list[dict[str, Any]] = self._load()
            before: int = len(items)
            items = [it for it in items if str(it.get("id")) != account_id]
            if len(items) != before:
                self._save(items)
            return before - len(items)

    def resolve(self, account_id: str) -> tuple[str, str, str] | None:
        """按 ID 取出完整凭据（仅在本机内存中解密，不写日志）。

        Args:
            account_id: 账号条目 ID。

        Returns:
            (account_type, account, password)；未找到或解密失败时返回 None。
        """
        with self._lock:
            items: list[dict[str, Any]] = self._load()
        for it in items:
            if str(it.get("id")) == account_id:
                try:
                    return (str(it.get("account_type", "personal")),
                            dpapi_unprotect(str(it.get("account_enc", ""))),
                            dpapi_unprotect(str(it.get("password_enc", ""))))
                except OSError:
                    logger.error("账号 %s 解密失败（数据可能来自其他电脑）",
                                 str(it.get("account_masked", "*****")))
                    return None
        return None

    def detail(self, account_id: str) -> dict[str, str] | None:
        """按 ID 返回表单回填用的账号信息（不含密码）。

        选中账号后前端需要把真实账号填进输入框，但密码仍留在后端：
        登录时按 ID 由 resolve 解密，密码明文不下发到页面。

        Args:
            account_id: 账号条目 ID。

        Returns:
            含 id / account_type / account / holder_name / remark /
            account_masked 的字典；未找到或解密失败时返回 None。
        """
        with self._lock:
            items: list[dict[str, Any]] = self._load()
        for it in items:
            if str(it.get("id")) != account_id:
                continue
            try:
                account: str = dpapi_unprotect(str(it.get("account_enc", "")))
            except OSError:
                logger.error("账号 %s 解密失败（数据可能来自其他电脑）",
                             str(it.get("account_masked", "*****")))
                return None
            return {
                "id": account_id,
                "account_type": str(it.get("account_type", "personal")),
                "account": account,
                "holder_name": str(it.get("holder_name", "")),
                "remark": str(it.get("remark", "")),
                "account_masked": str(it.get("account_masked", "*****")),
            }
        return None

    def match_credentials(self, holder_name: str = "", account: str = "",
                          password: str = "") -> dict[str, str] | None:
        """判断手输的户名与密码是否已在账号库里。

        用于「输入了库里没有的账号就提示添加」：优先按账号精确比对，
        账号为空时退回「户名 + 密码」比对，两者都没有则视为未登记。

        Args:
            holder_name: 用户输入的户名。
            account: 用户输入的账号（手机号/证件号）。
            password: 用户输入的密码。

        Returns:
            命中时返回打码记录（含 id）；未命中返回 None。
        """
        name: str = (holder_name or "").strip()
        acct: str = (account or "").strip()
        pwd: str = password or ""
        if not acct and not (name and pwd):
            return None
        with self._lock:
            items: list[dict[str, Any]] = self._load()
        for it in items:
            try:
                full: str = dpapi_unprotect(str(it.get("account_enc", ""))).strip()
                saved_pwd: str = dpapi_unprotect(str(it.get("password_enc", "")))
            except OSError:
                continue
            saved_name: str = str(it.get("holder_name", "")).strip()
            if acct:
                if full != acct:
                    continue
            elif not (saved_name == name and saved_pwd == pwd):
                continue
            return {
                "id": str(it.get("id", "")),
                "account_type": str(it.get("account_type", "personal")),
                "account_masked": str(it.get("account_masked", "*****")),
                "holder_name": saved_name,
                "remark": str(it.get("remark", "")),
            }
        return None


def export_accounts_seed(data_dir: str | Path, target: str | Path) -> int:
    """把本机账号库解密导出为明文种子文件（仅供内部安装包构建使用）。

    账号库用 DPAPI 加密且绑定本机本用户，直接拷贝到其他电脑无法解密。构建安装包
    时用本函数导出明文，程序首次启动再由目标机器重新加密，实现换机可用。

    Args:
        data_dir: 账号库所在目录（含 accounts.json）。
        target: 种子文件输出路径。

    Returns:
        实际导出的账号条数；无账号库或账号库为空时返回 0。
    """
    source: Path = Path(data_dir) / "accounts.json"
    if not source.is_file():
        return 0
    try:
        payload: Any = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise OSError(f"账号库读取失败: {source}（{error}）") from error
    raw_items: Any = payload.get("accounts") if isinstance(payload, dict) else None
    items: list[dict[str, Any]] = raw_items if isinstance(raw_items, list) else []
    accounts: list[dict[str, str]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            account: str = dpapi_unprotect(str(it.get("account_enc", "")))
            password: str = dpapi_unprotect(str(it.get("password_enc", "")))
            cert: str = dpapi_unprotect(str(it.get("cert_enc", "")))
        except OSError:
            logger.warning("账号 %s 解密失败，已跳过导出", it.get("id", ""))
            continue
        accounts.append({
            "id": str(it.get("id", "")),
            "account_type": str(it.get("account_type", "personal")),
            "account_masked": str(it.get("account_masked", "")),
            "account": account,
            "password": password,
            "cert_number": cert,
            "holder_name": str(it.get("holder_name", "")),
            "remark": str(it.get("remark", "")),
            "added_at": str(it.get("added_at", "")),
        })
    out: Path = Path(target)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"version": 1, "exported_at": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"), "accounts": accounts},
            ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return len(accounts)


class _Cancelled(Exception):
    """用户主动取消查询的内部信号。"""


_WINDOW_CLOSED: object = object()
_JS_FAILED: object = object()

# 链接守卫：法院平台部分链接带 target=_blank 或调用 window.open，
# 会另开一个脱离本程序的窗口且内容无法显示。这里统一改写为当前窗口跳转。
_LINK_GUARD_JS: str = (
    "(function () {"
    "  if (window.__lgaLinkGuard) return true;"
    "  window.__lgaLinkGuard = true;"
    "  window.open = function (u) {"
    "    try { if (u) window.location.href = String(u); } catch (e) {}"
    "    return null;"
    "  };"
    "  document.addEventListener('click', function (ev) {"
    "    var el = ev.target;"
    "    if (!el || !el.closest) return;"
    "    var a = el.closest('a');"
    "    if (!a) return;"
    "    var href = a.getAttribute('href') || '';"
    "    if (!href || href.charAt(0) === '#' || href.indexOf('javascript:') === 0) return;"
    "    if (!a.getAttribute('target') && !a.getAttribute('download')) return;"
    "    ev.preventDefault();"
    "    window.location.href = a.href;"
    "  }, true);"
    "  return true;"
    "})()"
)


class CourtQuery:
    """管理一次「登录 → 进入我的立案 → 解析展示」后台任务。

    法院平台页面在程序自建的面板窗口（pywebview/WebView2）中打开，与内嵌
    方案相比输入完全原生（验证码、滑块可直接操作），且不依赖 Playwright；
    凭据仅保存在内存中，不落盘、不写日志。
    """

    def __init__(self, data_dir: str | Path) -> None:
        """初始化查询管理器。

        Args:
            data_dir: 数据目录，用于记录面板窗口上次登录的账号指纹。
        """
        self.data_dir: Path = Path(data_dir)
        # 会话归属记录：面板窗口共用同一份 WebView2 登录数据，
        # 用它判断“上次登录的账号”与本次是否一致，避免查错人的案件
        self._meta_path: Path = self.data_dir / "webview_meta.json"
        self._lock: threading.Lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop: threading.Event = threading.Event()
        self._status: dict[str, Any] = self._idle_status()
        # 当前面板窗口与其关闭标记（窗口可能被用户随时关闭）
        self._window: Any = None
        self._window_closed: bool = False
        # 嵌入主界面：面板窗口经 Win32 SetParent 嫁接为主窗口的子窗口
        self._graft_lock: threading.Lock = threading.Lock()
        self._main_hwnd: int = 0
        self._view_hwnd: int = 0
        self._view_visible: bool = False
        # 链接守卫最近一次安装时间：整页跳转后守卫会失效，需周期性重装
        self._guard_at: float = 0.0

    @staticmethod
    def _account_key(account_type: str, account: str) -> str:
        """把账号类型与账号映射成不可逆的指纹（不落明文账号）。

        Args:
            account_type: 账号类型（personal/legal/lawyer）。
            account: 登录账号（手机号/证件号等）。

        Returns:
            str: 账号指纹；账号为空时返回空串。
        """
        value: str = (account or "").strip()
        if not value:
            return ""  # 手工登录模式没有账号，使用公共登录数据
        text: str = f"{account_type or ''}|{value}"
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]

    def _last_account_matches(self, account_type: str, account: str) -> bool:
        """判断上次登录的账号与本次要查询的账号是否一致。

        面板窗口共用同一份 WebView2 登录数据（登录态才能在下次自动复用），
        因此必须在查询前核对账号：不一致时先清掉旧登录态，避免把上一个
        账号的立案数据当成本次账号的结果。

        Args:
            account_type: 本次查询的账号类型。
            account: 本次查询的账号；为空表示由用户手工登录。

        Returns:
            bool: True 表示可以直接复用现有登录态。
        """
        key: str = self._account_key(account_type, account)
        if not key:
            return False  # 手工登录模式不预设账号，交给用户自行确认
        try:
            meta: dict[str, Any] = json.loads(
                self._meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return str(meta.get("account_key") or "") == key

    def _bind_session(self, account_type: str, account: str) -> None:
        """记录面板窗口当前登录的账号指纹（不落明文账号）。

        Args:
            account_type: 账号类型。
            account: 登录账号。
        """
        key: str = self._account_key(account_type, account)
        if not key:
            return
        try:
            self._meta_path.parent.mkdir(parents=True, exist_ok=True)
            self._meta_path.write_text(
                json.dumps({"account_key": key,
                            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            logger.warning("记录面板登录账号失败", exc_info=True)

    @staticmethod
    def _idle_status() -> dict[str, Any]:
        """返回空闲状态字典。"""
        return {
            "state": "idle",
            "message": "",
            "logs": [],
            "stats": [],
            "tables": [],
            "started_at": "",
            "finished_at": "",
        }

    def status(self) -> dict[str, Any]:
        """返回最新状态字典。"""
        with self._lock:
            return dict(self._status)

    def start(
        self, account_type: str = "", account: str = "", password: str = ""
    ) -> dict[str, Any]:
        """启动查询任务；已有任务运行时直接返回当前状态。

        Args:
            account_type: 账号类型（personal/legal/lawyer），用于切换登录标签。
            account: 登录账号（手机号/证件号等），仅内存保存。
            password: 登录密码，仅内存保存。

        Returns:
            最新状态字典。
        """
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return dict(self._status)
            self._stop.clear()
            self._window = None
            self._window_closed = False
            self._status = {
                "state": "starting",
                "message": "正在打开法院平台面板窗口…",
                "logs": [],
                "stats": [],
                "tables": [],
                "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "finished_at": "",
            }
            self._thread = threading.Thread(
                target=self._run,
                args=(account_type, account, password),
                name="court-query",
                daemon=True,
            )
            self._thread.start()
            return dict(self._status)

    def cancel(self) -> dict[str, Any]:
        """请求取消当前查询（面板窗口会被关闭）。"""
        self._stop.set()
        with self._lock:
            if self._status.get("state") in (
                "starting", "awaiting_login", "querying", "viewing",
            ):
                self._status = {
                    **self._status,
                    "state": "cancelling",
                    "message": "正在取消…",
                }
            return dict(self._status)

    # ---------------- 任务实现 ----------------

    def _log(self, text: str) -> None:
        """追加一条状态日志（线程安全，超出上限截断）。"""
        line: str = f"[{datetime.now().strftime('%H:%M:%S')}] {text}"
        with self._lock:
            logs: list[str] = list(self._status.get("logs") or [])
            logs.append(line)
            self._status = {**self._status, "logs": logs[-_MAX_LOGS:]}

    def _set(self, **kwargs: Any) -> None:
        """更新状态字典中的部分字段（线程安全）。"""
        with self._lock:
            self._status = {**self._status, **kwargs}

    def _run(self, account_type: str, account: str, password: str) -> None:
        """任务主流程：打开面板窗口 → 登录 → 打开我的立案 → 解析并保持窗口。"""
        try:
            import webview
        except ImportError as error:
            logger.exception("缺少 webview 组件")
            self._finish_error(f"缺少 webview 组件，请重新安装本程序：{error}")
            return
        # 登录数据目录与持久化策略由 main.py 的 webview.start() 统一决定
        # （create_window 不接受 private_mode/storage_path 参数）
        same_account: bool = self._last_account_matches(account_type, account)
        try:
            window: Any = webview.create_window(
                title="人民法院在线服务 · 我的立案",
                url=BASE_URL,
                width=VIEW_WIDTH,
                height=VIEW_HEIGHT,
                hidden=True,      # 先隐藏创建，嫁接进主界面后再显示，避免闪烁
                frameless=True,   # 去掉标题栏/边框，嵌入后与主界面浑然一体
            )
        except Exception as error:
            logger.exception("打开法院平台面板窗口失败")
            self._finish_error(f"无法打开法院平台面板窗口：{error}")
            return
        self._window = window
        try:
            window.events.closed += self._on_panel_closed
            try:
                main_hwnd: int = int(webview.windows[0].native.Handle.ToInt64())
            except Exception as error:
                logger.exception("获取主窗口句柄失败")
                self._finish_error(f"无法定位主界面窗口：{error}")
                return False
            if not self._graft_into_main(window, main_hwnd):
                return  # 嵌入失败或取消，状态已置好
            if not self._wait_page_ready():
                return  # 窗口被提前关闭或取消，状态已置好
            # 首屏就装一次守卫，之后由各轮询循环按间隔重装
            self._ensure_link_guard(force=True)
            if same_account and self._js_logged_in():
                self._log("已复用本机保存的登录状态。")
            else:
                if not same_account:
                    # 换了账号：先清掉上个账号的登录痕迹，避免查到别人的立案
                    self._logout_reset()
                self._set(
                    state="awaiting_login",
                    message="请在面板窗口中完成登录"
                            "（账号密码已自动填入，输入验证码后点击登录）…",
                )
                self._fill_credentials(account_type, account, password)
                self._wait_login()
                self._bind_session(account_type, account)
                self._log("登录成功，登录状态已由本机自动记住。")
            self._set(state="querying", message="已登录，正在打开「我的立案」…")
            stats, tables = self._open_and_extract()
            self._set(
                state="viewing",
                message=(
                    "查询完成。结果已展示在本页「我的立案」区域，"
                    "面板窗口保留供查看，点击「取消」或关闭窗口结束查询。"
                )
                if stats or tables
                else "已打开「我的立案」，但未解析到列表内容，"
                     "请直接在面板窗口中查看。",
                stats=stats,
                tables=tables,
                finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
            self._wait_until_closed()
            self._set(
                state="done",
                message="面板窗口已关闭。",
                finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
        except _Cancelled:
            logger.info("立案进展查询已取消")
            self._set(
                state="idle",
                message="已取消查询。",
                finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
        except Exception as error:
            logger.exception("立案进展查询失败")
            self._finish_error(str(error))
        finally:
            self._close_panel()

    def _ensure_link_guard(self, force: bool = False) -> None:
        """定期安装链接守卫，阻止页面另开独立窗口。

        法院平台部分链接会新开原生窗口（WebView2 NewWindowRequested），
        那个窗口脱离本程序且内容无法显示，因此统一改写为当前窗口内跳转。
        整页跳转后守卫脚本会丢失，故按间隔重复安装。

        Args:
            force: True 时忽略间隔立即安装。
        """
        if self._window_closed:
            return
        now: float = time.monotonic()
        if not force and now - self._guard_at < 1.5:
            return
        self._guard_at = now
        self._js(_LINK_GUARD_JS)

    def _on_panel_closed(self) -> None:
        """面板窗口被用户关闭时的回调（pywebview 事件线程触发）。"""
        self._window_closed = True

    # ---------------- 嵌入主界面（Win32 窗口嫁接） ----------------

    def _wait_native_handle(self, window: Any) -> int | None:
        """等待 pywebview 窗口的原生句柄就绪。

        Args:
            window: pywebview 窗口对象。

        Returns:
            HWND；超时或被取消/关闭时返回 None。

        Raises:
            _Cancelled: 用户取消时抛出。
        """
        deadline: float = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if self._stop.is_set():
                raise _Cancelled
            if self._window_closed:
                return None
            try:
                hwnd: int = int(window.native.Handle.ToInt64())
                if hwnd:
                    return hwnd
            except Exception:
                # 窗体尚未在 GUI 线程创建完成，稍后重试
                pass
            time.sleep(0.1)
        return None

    def _graft_into_main(self, window: Any, main_hwnd: int) -> bool:
        """把面板窗口嫁接为主窗口的子窗口（嵌入「我的立案」区域）。

        采用 Win32 SetParent 方案：去掉面板窗口的标题栏与边框，改设
        WS_CHILD 样式后挂到主窗口之下，位置由前端上报的区域坐标驱动。
        与乐意尔半自动立案工具的实现方式相同。

        Args:
            window: pywebview 面板窗口对象。
            main_hwnd: 主界面窗口的原生句柄。

        Returns:
            bool: 成功返回 True；失败/取消时返回 False 并置好错误状态。

        Raises:
            _Cancelled: 用户取消时抛出。
        """
        user32: Any = ctypes.windll.user32
        view_hwnd: int | None = self._wait_native_handle(window)
        if view_hwnd is None:
            if not self._window_closed:
                self._finish_error("面板窗口创建超时，请重试。")
            return False
        try:
            # 1) 去掉标题栏/边框/系统菜单，改为子窗口样式
            gwl_style: int = -16
            ws_child: int = 0x40000000
            ws_popup: int = 0x80000000
            ws_caption: int = 0x00C00000
            ws_thickframe: int = 0x00040000
            ws_sysmenu: int = 0x00080000
            style: int = user32.GetWindowLongW(view_hwnd, gwl_style)
            style = (style & ~ws_caption & ~ws_thickframe & ~ws_sysmenu
                     & ~ws_popup) | ws_child
            user32.SetWindowLongW(view_hwnd, gwl_style, style)
            # 2) 挂到主窗口之下成为子窗口
            if not user32.SetParent(view_hwnd, main_hwnd):
                raise OSError("SetParent 失败")
            # 3) 置于主界面 WebView2 之上（兄弟窗口置顶），初始隐藏
            user32.ShowWindow(view_hwnd, 0)  # SW_HIDE
        except Exception as error:
            logger.exception("嵌入主界面失败")
            self._finish_error(f"无法将法院平台窗口嵌入主界面：{error}")
            try:
                window.destroy()
            except Exception:
                pass
            self._window_closed = True
            return False
        with self._graft_lock:
            self._main_hwnd = main_hwnd
            self._view_hwnd = view_hwnd
            self._view_visible = False
        self._log("法院平台面板已嵌入主界面。")
        return True

    def set_view_rect(self, x: float, y: float, w: float, h: float,
                      dpr: float = 0.0, hide: bool = False) -> None:
        """按前端上报的页面坐标移动/显示/隐藏嵌入的面板窗口。

        由 HTTP 线程调用：前端每 0.4 秒上报一次「我的立案」区域矩形，
        按页面渲染比例换算成设备像素后移动子窗口。

        Args:
            x: 区域左上角 X（CSS 像素，相对主界面视口）。
            y: 区域左上角 Y（CSS 像素）。
            w: 区域宽度（CSS 像素）。
            h: 区域高度（CSS 像素）。
            dpr: 页面渲染比例（CSS 像素 -> 设备像素）；为 0 时回退到系统 DPI。
            hide: True 表示隐藏面板（查询未运行或切到其他页签）。
        """
        with self._graft_lock:
            main_hwnd: int = self._main_hwnd
            view_hwnd: int = self._view_hwnd
        if not view_hwnd or self._window_closed:
            return
        user32: Any = ctypes.windll.user32
        if hide or w < 50 or h < 50:
            if self._view_visible:
                user32.ShowWindow(view_hwnd, 0)  # SW_HIDE
                self._view_visible = False
            return
        try:
            # CSS 像素 -> 设备像素：优先使用页面上报的渲染比例
            scale: float = float(dpr) if dpr and dpr > 0 else 0.0
            if not scale:
                dpi: int = int(user32.GetDpiForWindow(main_hwnd)) if main_hwnd else 96
                scale = (dpi if dpi > 0 else 96) / 96.0
            px: int = max(0, int(round(x * scale)))
            py: int = max(0, int(round(y * scale)))
            pw: int = max(1, int(round(w * scale)))
            ph: int = max(1, int(round(h * scale)))
            user32.MoveWindow(view_hwnd, px, py, pw, ph, True)
            if not self._view_visible:
                user32.ShowWindow(view_hwnd, 8)  # SW_SHOWNA，不抢主界面焦点
                self._view_visible = True
        except Exception:
            logger.debug("移动嵌入面板失败", exc_info=True)

    def _ungraft(self) -> None:
        """解除嵌入：把面板窗口还原为顶层窗口后再销毁。"""
        with self._graft_lock:
            view_hwnd: int = self._view_hwnd
            self._main_hwnd = 0
            self._view_hwnd = 0
            self._view_visible = False
        if not view_hwnd:
            return
        try:
            user32: Any = ctypes.windll.user32
            gwl_style: int = -16
            ws_popup: int = 0x80000000
            ws_caption: int = 0x00C00000
            ws_thickframe: int = 0x00040000
            style: int = user32.GetWindowLongW(view_hwnd, gwl_style)
            style = (style & ~0x40000000) | ws_popup | ws_caption | ws_thickframe
            user32.SetParent(view_hwnd, 0)
            user32.SetWindowLongW(view_hwnd, gwl_style, style)
        except Exception:
            logger.debug("解除面板窗口嵌入失败", exc_info=True)

    def force_close_panel(self) -> None:
        """立即关闭并清理面板窗口（主程序退出前调用，防止进程残留）。"""
        self._stop.set()
        window: Any = self._window
        if window is None:
            return
        self._ungraft()
        try:
            window.destroy()
        except Exception:
            pass
        self._window = None
        self._window_closed = True

    def _close_panel(self) -> None:
        """关闭并释放面板窗口（用户已关闭时为空操作）。"""
        window: Any = self._window
        self._window = None
        self._ungraft()
        if window is None or self._window_closed:
            return
        try:
            window.destroy()
        except Exception:
            logger.debug("关闭面板窗口失败（可能已被人工关闭）")

    def _finish_error(self, message: str) -> None:
        """把任务置为失败状态。"""
        self._log(f"查询失败：{message}")
        self._set(
            state="error",
            message=message,
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

    # ---------------- 面板窗口 JS 交互 ----------------

    def _js(self, code: str) -> Any:
        """在面板窗口中执行 JS 并返回结果。

        页面跳转、SPA 重渲染期间 ``evaluate_js`` 会临时抛异常，这并不代表
        窗口被关闭，因此这里带重试；只有窗口确实关闭时才返回
        ``_WINDOW_CLOSED``，其余执行失败返回 ``_JS_FAILED``。

        Args:
            code: 待执行的 JS 代码（建议显式 return 值）。

        Returns:
            JS 执行结果，或 ``_WINDOW_CLOSED`` / ``_JS_FAILED`` 哨兵值。
        """
        if self._window is None or self._window_closed:
            return _WINDOW_CLOSED
        for attempt in range(3):
            try:
                return self._window.evaluate_js(code)
            except Exception:
                if self._window_closed:
                    return _WINDOW_CLOSED
                if attempt == 2:
                    logger.debug("面板窗口 JS 执行失败", exc_info=True)
                    return _JS_FAILED
                time.sleep(0.35)
        return _JS_FAILED

    def _logout_reset(self) -> None:
        """清掉面板窗口里上一个账号的登录痕迹，并回到登录页。

        同一台机器上换账号查询时必须先清登录态，否则可能把上一个账号的
        立案数据当成本次结果。清理完成后由用户重新登录。
        """
        if self._window_closed:
            return
        self._js(
            "(function () {"
            "  try { localStorage.clear(); } catch (e) {}"
            "  try { sessionStorage.clear(); } catch (e) {}"
            "  try {"
            "    var cs = (document.cookie || '').split(';');"
            "    for (var i = 0; i < cs.length; i++) {"
            "      var name = cs[i].split('=')[0].replace(/^\\s+/, '');"
            "      if (!name) continue;"
            "      document.cookie = name + '=; expires=' +"
            "        new Date(0).toUTCString() + '; path=/';"
            "    }"
            "  } catch (e) {}"
            "  return true;"
            "})()"
        )
        self._log("检测到账号已变更，正在清理上一个账号的登录状态…")
        self._js(f"location.href = '{APP_ENTRY_URL}';")
        # 等待跳转完成，否则紧接着的填充会在旧页面上执行
        deadline: float = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if self._stop.is_set() or self._window_closed:
                return
            if self._js("document.readyState || ''") == "complete":
                return
            time.sleep(0.3)

    def _wait_page_ready(self) -> bool:
        """等待面板窗口完成首次加载（SPA 路由就绪）。

        Returns:
            bool: 加载就绪返回 True；窗口被关闭或用户取消时返回 False。

        Raises:
            _Cancelled: 用户取消时抛出。
        """
        deadline: float = time.monotonic() + PAGE_READY_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self._stop.is_set():
                raise _Cancelled
            if self._window_closed:
                self._finish_error("面板窗口被提前关闭。")
                return False
            ready: Any = self._js("document.readyState || ''")
            if ready is _WINDOW_CLOSED:
                self._finish_error("面板窗口被提前关闭。")
                return False
            if ready == "complete":
                # SPA 前端路由需要额外时间渲染
                time.sleep(3.5)
                return True
            time.sleep(0.25)
        self._finish_error("面板窗口加载超时，请检查网络后重试。")
        return False

    def _js_logged_in(self) -> bool:
        """检测面板窗口当前页面是否处于已登录状态。

        Returns:
            bool: True 表示已登录。

        Raises:
            RuntimeError: 面板窗口已被关闭时抛出。
        """
        result: Any = self._js(
            "(function () {"
            "  if ((location.href || '').indexOf('login') !== -1) return false;"
            "  function visible(el) {"
            "    var r = el.getBoundingClientRect();"
            "    return r.width > 0 && r.height > 0;"
            "  }"
            # 登录页一定存在可见的密码输入框：有则说明尚未登录
            "  var pws = document.querySelectorAll(\"input[type='password']\");"
            "  for (var p = 0; p < pws.length; p++) {"
            "    if (visible(pws[p])) return false;"
            "  }"
            "  var nodes = document.querySelectorAll('a,button,span,div,li,p');"
            "  for (var i = 0; i < nodes.length; i++) {"
            "    var t = (nodes[i].textContent || '').trim();"
            f"    if (t && t.length <= 10 && t.indexOf('{LOGIN_MARKER_TEXT}') !== -1) {{"
            "      if (visible(nodes[i])) return true;"
            "    }"
            "  }"
            "  return false;"
            "})()"
        )
        if result is _WINDOW_CLOSED:
            raise RuntimeError("面板窗口已被关闭。")
        if result is _JS_FAILED:
            # 页面跳转/重渲染中拿不到结果，按「尚未登录」处理，下轮再查
            return False
        return result is True

    def _fill_credentials(self, account_type: str, account: str, password: str) -> None:
        """在登录页自动切换账号类型标签并填充账号密码（不点击登录）。

        合规边界与原工具一致：仅填充凭据，验证码与登录按钮由人工操作。
        """
        if not account or not password:
            self._log("未填写账号密码，请在面板窗口中自行输入。")
            return
        tab_text: str = ACCOUNT_TAB_TEXTS.get(account_type, "个人用户")
        script: str = (
            "(function () {"
            "  function clickText(txt) {"
            "    var nodes = document.querySelectorAll('a,button,span,div,li,label');"
            "    for (var i = 0; i < nodes.length; i++) {"
            "      var el = nodes[i];"
            "      var t = (el.textContent || '').trim();"
            "      if (t === txt) {"
            "        var r = el.getBoundingClientRect();"
            "        if (r.width > 0 && r.height > 0) { el.click(); return true; }"
            "      }"
            "    }"
            "    return false;"
            "  }"
            "  function setVal(el, v) {"
            "    var d = Object.getOwnPropertyDescriptor("
            "      window.HTMLInputElement.prototype, 'value');"
            "    if (d && d.set) d.set.call(el, v); else el.value = v;"
            "    el.dispatchEvent(new Event('input', { bubbles: true }));"
            "    el.dispatchEvent(new Event('change', { bubbles: true }));"
            "  }"
            "  if (location.href.indexOf('login') === -1) {"
            f"    location.href = '{APP_ENTRY_URL}';"
            "    return 'nav';"
            "  }"
            f"  clickText('{tab_text}');"
            "  var ti = document.querySelector(\"input[type='text']\");"
            "  var pi = document.querySelector(\"input[type='password']\");"
            f"  if (ti) setVal(ti, {json.dumps(account, ensure_ascii=False)});"
            f"  if (pi) setVal(pi, {json.dumps(password, ensure_ascii=False)});"
            "  return JSON.stringify({ account: !!ti, password: !!pi });"
            "})()"
        )
        # 页面可能刚跳转完、登录表单尚未渲染，这里轮询等待输入框出现后再
        # 填充，避免在旧页面或空白页上执行导致误判为「窗口已关闭」
        deadline: float = time.monotonic() + CREDENTIAL_FILL_TIMEOUT_SECONDS
        filled: dict[str, Any] = {}
        while time.monotonic() < deadline:
            if self._stop.is_set():
                raise _Cancelled
            if self._window_closed:
                raise RuntimeError("面板窗口已被关闭。")
            result: Any = self._js(script)
            if result is _WINDOW_CLOSED:
                raise RuntimeError("面板窗口已被关闭。")
            if result is _JS_FAILED or result is None or result == "nav":
                # 页面跳转/重渲染中：稍后重试
                time.sleep(0.8)
                continue
            try:
                filled = json.loads(str(result))
            except ValueError:
                filled = {}
            if filled.get("account") and filled.get("password"):
                break
            time.sleep(0.6)
        if filled.get("account") and filled.get("password"):
            self._log(f"已自动填充账号（{_mask_account(account)}）与密码，"
                      "请在面板窗口中输入验证码并点击登录。")
        else:
            self._log("未能自动填充账号密码（登录页结构可能已调整），"
                      "请在面板窗口中人工输入。")

    def _wait_login(self) -> None:
        """轮询等待人工在面板窗口中完成登录。

        Raises:
            _Cancelled: 用户取消时抛出。
            RuntimeError: 面板窗口被关闭或等待超时时抛出。
        """
        deadline: float = time.monotonic() + LOGIN_TIMEOUT_SECONDS
        next_check: float = 0.0
        while True:
            if self._stop.is_set():
                raise _Cancelled
            if self._window_closed:
                raise RuntimeError("面板窗口已被关闭。")
            now: float = time.monotonic()
            if now >= next_check:
                if self._js_logged_in():
                    return
                next_check = now + LOGIN_CHECK_MS / 1000
            remaining: int = int(deadline - now)
            if remaining <= 0:
                raise RuntimeError("等待登录超时（10 分钟），请重新查询。")
            self._set(message=f"等待人工登录中，剩余约 {remaining} 秒…")
            self._ensure_link_guard()
            time.sleep(LOGIN_POLL_MS / 1000)

    def _open_and_extract(self) -> tuple[list[str], list[str]]:
        """进入「我的立案」并解析阶段统计与列表内容。

        Returns:
            (阶段统计列表, 列表文本列表)；解析失败时对应项为空。
        """
        clicked: Any = self._js(
            "(function () {"
            "  var nodes = document.querySelectorAll('a,button,span,div,li');"
            "  for (var i = 0; i < nodes.length; i++) {"
            "    var el = nodes[i];"
            "    var t = (el.textContent || '').trim();"
            f"    if (t === '{MY_FILING_NAV_TEXT}') {{"
            "      var r = el.getBoundingClientRect();"
            "      if (r.width > 0 && r.height > 0) { el.click(); return true; }"
            "    }"
            "  }"
            "  return false;"
            "})()"
        )
        if clicked is _WINDOW_CLOSED:
            raise RuntimeError("面板窗口已被关闭。")
        if clicked is not True:
            self._log("未找到「我的立案」入口，请在面板窗口中手动点击后重试。")
            return [], []
        # SPA 渲染列表需要时间，小步等待后一次性提取
        time.sleep(3.0)
        payload: Any = self._js(
            "(function () {"
            "  var tables = [];"
            "  var list = document.querySelectorAll('table');"
            "  for (var i = 0; i < list.length; i++) {"
            "    var t = (list[i].innerText || '').trim();"
            "    if (t) tables.push(t);"
            "  }"
            "  return JSON.stringify({ text: (document.body.innerText || ''),"
            "                          tables: tables });"
            "})()"
        )
        if payload is _WINDOW_CLOSED:
            raise RuntimeError("面板窗口已被关闭。")
        if payload is _JS_FAILED:
            self._log("解析页面内容失败，请直接在面板窗口中查看。")
            return [], []
        stats: list[str] = []
        tables: list[str] = []
        try:
            data: dict[str, Any] = json.loads(str(payload) or "{}")
            stats = summarize_filing_stages(str(data.get("text", "")))
            tables = [str(t) for t in (data.get("tables") or [])]
        except (ValueError, TypeError):
            logger.warning("解析「我的立案」页面内容失败", exc_info=True)
        if stats:
            self._log("阶段统计：" + "，".join(stats))
        else:
            self._log("未解析到阶段统计。")
        if tables:
            self._log(f"已提取 {len(tables)} 个列表区块。")
        return stats, tables

    def _wait_until_closed(self) -> None:
        """保持面板窗口，直到用户取消查询或窗口被关闭。

        Raises:
            _Cancelled: 用户点击「取消」时抛出。
        """
        while True:
            if self._stop.is_set():
                raise _Cancelled
            if self._window_closed:
                return
            self._ensure_link_guard()
            time.sleep(LOGIN_POLL_MS / 1000)
