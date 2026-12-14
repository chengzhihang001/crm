"""立案模块配置管理。

配置来源：``config.json`` 的 ``filing`` 节；缺省值定义在本模块中，
所有路径都由项目根目录推导，不在代码里写死绝对路径。

与源项目（乐意尔半自动立案工具）不同，这里的配置不依赖 pydantic-settings
与 ``.env``：工作台已有的 ``config.json`` 是唯一配置入口，登录凭据由
账号库（DPAPI 加密）在任务启动时注入内存，仍然不落盘。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LlmConfig(BaseModel):
    """立案模块使用的云端大模型配置（OpenAI 兼容接口）。

    Attributes:
        provider: 供应商名称，仅用于日志展示。
        model: 模型名称。
        api_key: 接口密钥（敏感，仅在内存中使用）。
        base_url: 接口地址（兼容带 ``/chat/completions`` 后缀的写法）。
        vision: 该模型是否支持图片输入（扫描件识别用）。
    """

    model_config = ConfigDict(extra="ignore")

    provider: str = Field(default="deepseek", description="供应商名称")
    model: str = Field(default="deepseek-flash", description="模型名称")
    api_key: str = Field(default="", description="接口密钥")
    base_url: str = Field(default="", description="接口地址")
    vision: bool = Field(default=False, description="是否支持图片输入")


class FilingSettings(BaseModel):
    """立案流程运行配置。

    Attributes:
        base_url: 人民法院在线服务登录页地址。
        app_entry_url: 登录后的应用入口地址。
        province: 省份标识（选择器校准用）。
        headless: 是否无头运行；半自动流程必须为 False。
        slow_mo: Playwright 每步操作延迟（毫秒）。
        default_timeout: 元素默认等待超时（毫秒）。
        browser_channel: 浏览器通道（默认系统 Edge）。
        data_dir: 立案模块数据目录（会话文件等）。
        output_dir: 起诉状、回执、诊断快照输出目录。
        evidence_dir: 材料整理输出目录。
        storage_state_path: 公共会话文件路径（按账号派生专属文件）。
        account_type: 当前登录账号类型（personal/legal/lawyer）。
        account: 当前登录账号（仅内存，任务启动时注入）。
        password: 当前登录密码（仅内存，任务启动时注入）。
        account_holder: 当前账号的平台实名人（仅内存，用于登录后核对登录人）。
        applicant_type: 申请人类型（当事人/律师），代理立案时登录人本就与原告不同。
        selector_map: 页面选择器覆盖表（按省份校准）。
        log_level: 日志级别。
        llm: 云端模型配置。
    """

    model_config = ConfigDict(extra="ignore", arbitrary_types_allowed=True)

    # ---- 法院平台 ----
    base_url: str = Field(default="https://zxfw.court.gov.cn", description="平台登录页")
    app_entry_url: str = Field(
        default="https://zxfw.court.gov.cn/zxfw/index.html", description="登录后入口页"
    )
    province: str = Field(default="general", description="省份标识")

    # ---- 浏览器行为 ----
    headless: bool = Field(default=False, description="半自动流程必须为 False")
    slow_mo: int = Field(default=300, ge=0, le=5000, description="操作延迟（毫秒）")
    default_timeout: int = Field(default=30_000, ge=1000, description="元素等待超时（毫秒）")
    browser_channel: str = Field(default="msedge", description="浏览器通道，空串用内置 Chromium")

    # ---- 目录 ----
    data_dir: Path = Field(description="立案数据目录")
    output_dir: Path = Field(description="文书与回执输出目录")
    evidence_dir: Path = Field(description="材料整理输出目录")
    storage_state_path: Path = Field(description="公共登录会话文件")

    # ---- 当前登录凭据（内存） ----
    account_type: str = Field(default="personal", description="账号类型")
    account: str = Field(default="", description="登录账号")
    password: str = Field(default="", description="登录密码")
    account_holder: str = Field(
        default="", description="账号平台实名人（用于登录后核对登录人，空表示不核对姓名）"
    )
    applicant_type: str = Field(
        default="", description="申请人类型（当事人/律师），代理立案时登录人本就与原告不同"
    )

    # ---- 选择器覆盖与日志 ----
    selector_map: dict[str, str] = Field(default_factory=dict, description="选择器覆盖表")
    log_level: str = Field(default="INFO", description="日志级别")

    # ---- 云端模型 ----
    llm: LlmConfig = Field(default_factory=LlmConfig, description="云端模型配置")
    generation: dict[str, float] = Field(
        default_factory=dict, description="生成参数覆盖（temperature/max_tokens/top_p/timeout）"
    )

    @field_validator("account_type")
    @classmethod
    def validate_account_type(cls, value: str) -> str:
        """校验账号类型必须为平台支持的三类之一。

        Args:
            value: 待校验的账号类型。

        Returns:
            规范化后的账号类型。

        Raises:
            ValueError: 账号类型不受支持时抛出。
        """
        allowed: frozenset[str] = frozenset({"personal", "legal", "lawyer"})
        normalized: str = (value or "").strip().lower()
        if normalized not in allowed:
            raise ValueError(f"account_type 必须为 {sorted(allowed)} 之一，当前为 {value}")
        return normalized

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """校验日志级别必须为标准四级之一。

        Args:
            value: 待校验的日志级别。

        Returns:
            规范化后的日志级别。

        Raises:
            ValueError: 级别不在允许范围内时抛出。
        """
        allowed: frozenset[str] = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})
        normalized: str = (value or "").strip().upper()
        if normalized not in allowed:
            raise ValueError(f"log_level 必须为 {sorted(allowed)} 之一，当前为 {value}")
        return normalized

    def ensure_dirs(self) -> None:
        """确保数据、输出、材料与会话目录存在。"""
        for directory in (
            self.data_dir,
            self.output_dir,
            self.evidence_dir,
            self.storage_state_path.parent,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def with_credentials(
        self,
        account_type: str,
        account: str,
        password: str,
        holder_name: str = "",
        applicant_type: str = "",
    ) -> FilingSettings:
        """返回注入了登录凭据的配置副本（凭据只存在于内存）。

        Args:
            account_type: 账号类型（personal/legal/lawyer）。
            account: 登录账号。
            password: 登录密码。
            holder_name: 账号的平台实名人（登录后核对用，可空）。
            applicant_type: 申请人类型（当事人/律师），用于决定是否核对登录人姓名。

        Returns:
            新的配置实例，原实例不变。
        """
        return self.model_copy(
            update={
                "account_type": (account_type or "personal").strip().lower(),
                "account": (account or "").strip(),
                "password": password or "",
                "account_holder": (holder_name or "").strip(),
                "applicant_type": (applicant_type or "").strip(),
            }
        )

    @classmethod
    def build(cls, root: Path, config: dict[str, Any] | None = None) -> FilingSettings:
        """由项目根目录与 config.json 的 filing 节构建配置。

        Args:
            root: 工作台项目根目录。
            config: ``config.json`` 全文（读取其中的 ``filing``/``llm`` 节）；
                传 None 表示全部使用默认值。

        Returns:
            立案模块配置实例。

        Raises:
            pydantic.ValidationError: 配置取值非法时抛出。
        """
        raw: dict[str, Any] = dict(config or {})
        filing_raw: dict[str, Any] = dict(raw.get("filing") or {})
        llm_raw: dict[str, Any] = dict(raw.get("llm") or {})
        llm_raw.update(filing_raw.get("llm") or {})
        # 立案专用密钥未配置时复用识别用的同一套模型（工作台已在设置页维护）
        llm_raw.setdefault("provider", llm_raw.get("provider") or "deepseek")
        data_dir: Path = Path(root) / "court" / "filing"
        payload: dict[str, Any] = {
            "data_dir": data_dir,
            "output_dir": Path(filing_raw.get("output_dir") or data_dir / "output"),
            "evidence_dir": Path(filing_raw.get("evidence_dir") or data_dir / "evidence"),
            "storage_state_path": Path(
                filing_raw.get("storage_state_path") or data_dir / "storage_state.json"
            ),
            "llm": llm_raw,
            "generation": dict(filing_raw.get("generation") or {}),
        }
        for key in (
            "base_url", "app_entry_url", "province", "headless", "slow_mo",
            "default_timeout", "browser_channel", "selector_map", "log_level",
        ):
            if filing_raw.get(key) not in (None, ""):
                payload[key] = filing_raw[key]
        return cls(**payload)
