"""立案模块的大模型配置适配层。

源项目（乐意尔半自动立案工具）从 ``models_config.json`` /
``global_model_config.json`` 读取供应商与生成参数；接入工作台后统一改用
``config.json`` 的 ``llm`` 节（与「进度更新」识别用的是同一套 Key），
本模块把两种形态的差异收敛在这里，业务代码只依赖本模块的函数签名。
"""

from __future__ import annotations

from typing import Any

from filing.settings import FilingSettings

# 生成参数的兜底默认值（可在 config.json 的 filing.generation 节覆盖）
_DEFAULT_GENERATION: dict[str, float | int] = {
    "temperature": 0.2,
    "max_tokens": 2048,
    "top_p": 1.0,
    "timeout": 120,
}


def normalize_base_url(base_url: str) -> str:
    """把接口地址规范成「不含 /chat/completions 后缀」的基地址。

    Args:
        base_url: 用户配置的接口地址（可能带 ``/chat/completions`` 后缀）。

    Returns:
        规范化后的基地址；入参为空时返回空串。
    """
    value: str = (base_url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/v1/chat/completions"):
        if value.endswith(suffix):
            return value[: -len(suffix)]
    return value


def provider_config(settings: FilingSettings) -> dict[str, Any]:
    """由立案配置生成 OpenAI 兼容的供应商配置。

    Args:
        settings: 立案配置实例（提供 llm 节）。

    Returns:
        含 api_key/base_url/model/timeout 的字典；密钥为空时 api_key 为空串。

    Raises:
        ValueError: 未配置接口地址或模型名称时抛出。
    """
    base_url: str = normalize_base_url(settings.llm.base_url)
    model: str = (settings.llm.model or "").strip()
    if not base_url or not model:
        raise ValueError(
            "未配置大模型接口地址或模型名称，请在「设置 → 识别设置」中补全后重试"
        )
    return {
        "name": settings.llm.provider or "未命名",
        "api_key": settings.llm.api_key or "",
        "base_url": base_url,
        "model": model,
        "timeout": int(load_generation_params(settings)["timeout"]),
    }


def load_generation_params(settings: FilingSettings) -> dict[str, float | int]:
    """读取生成参数（temperature/max_tokens/top_p/timeout）。

    取值优先级：``config.json`` 的 ``filing.generation`` 节 > 内置默认值。

    Args:
        settings: 立案配置实例。

    Returns:
        生成参数字典。
    """
    params: dict[str, float | int] = dict(_DEFAULT_GENERATION)
    for key, value in (settings.generation or {}).items():
        if key in params and isinstance(value, (int, float)):
            params[key] = int(value) if key in ("max_tokens", "timeout") else float(value)
    return params


def load_ocr_config(settings: FilingSettings) -> dict[str, str]:
    """读取扫描件识别引擎配置（与源项目同名，返回结构保持一致）。

    工作台只维护一套模型：模型声明支持图片（``vision``）时优先用云端多模态
    转录，否则直接用 RapidOCR 本地识别。

    Args:
        settings: 立案配置实例。

    Returns:
        含 engine 及云端地址/密钥/模型的字典。
    """
    use_cloud: bool = bool(settings.llm.api_key and settings.llm.vision)
    return {
        "engine": "cloud" if use_cloud else "rapid",
        "cloud_key": settings.llm.api_key if use_cloud else "",
        "cloud_url": normalize_base_url(settings.llm.base_url) if use_cloud else "",
        "cloud_model": settings.llm.model if use_cloud else "",
    }
