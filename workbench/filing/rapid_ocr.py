"""RapidOCR 本地兜底识别：多模态视觉模型不可用时对扫描件页面图做本地 OCR。

设计参照乐意尔文书系统的 ocr_processor：懒加载 rapidocr-onnxruntime，
未安装或初始化失败时置不可用标志并给出安装提示，绝不影响主流程导入。
调用方（complaint_parser）在视觉模型转录失败时降级到本模块，识别出的
文本照常进入大模型结构化提取链路。
"""

from __future__ import annotations

import io
import logging

logger: logging.Logger = logging.getLogger(__name__)

try:  # 懒加载：未安装时仅置标志，不在导入期抛错
    from rapidocr_onnxruntime import RapidOCR
    _ENGINE: RapidOCR | None = RapidOCR()
except ImportError:
    _ENGINE = None
    logger.warning("rapidocr-onnxruntime 未安装，RapidOCR 本地兜底不可用")
except Exception as error:  # 初始化失败（缺模型文件等）同样只降级
    _ENGINE = None
    logger.warning("RapidOCR 初始化失败，本地兜底不可用：%s", error)

_INSTALL_HINT: str = "pip install rapidocr-onnxruntime"


def is_available() -> bool:
    """RapidOCR 引擎是否可用（已安装且初始化成功）。

    Returns:
        True 表示可执行本地识别。
    """
    return _ENGINE is not None


def transcribe_images(images: list) -> str:
    """对扫描件各页图片执行本地 OCR 并按页拼接全文。

    Args:
        images: 各页 PIL Image（RGB）列表。

    Returns:
        按页拼接的全文文本（页与页之间空行分隔）。

    Raises:
        RuntimeError: 引擎不可用（未安装）或识别全部失败。
    """
    if _ENGINE is None:
        raise RuntimeError(f"RapidOCR 未安装，无法本地兜底识别。请先执行：{_INSTALL_HINT}")
    pages: list[str] = []
    for index, image in enumerate(images, start=1):
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG")
        try:
            result, _elapsed = _ENGINE(buffer.getvalue())
        except Exception as error:
            logger.warning("RapidOCR 第 %d 页识别异常：%s", index, error)
            result = None
        if result:
            lines: list[str] = [str(line[1]) for line in result if len(line) >= 2]
            pages.append("\n".join(lines))
            logger.info(
                "RapidOCR 第 %d/%d 页识别完成：%d 行", index, len(images), len(lines),
            )
        else:
            logger.warning("RapidOCR 第 %d/%d 页未识别到文字", index, len(images))
    text: str = "\n\n".join(page for page in pages if page).strip()
    if not text:
        raise RuntimeError("RapidOCR 本地识别未得到任何文字，请确认扫描件内容清晰")
    return text
