"""立案模块数据模型。

使用 pydantic v2 定义案件、当事人、证据等数据结构，
在系统边界（JSON 输入）做严格参数校验，并提供敏感信息脱敏能力。
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator


class ApplicantType(str, Enum):
    """申请人类型枚举（对应平台立案向导第一步）。"""

    PARTY = "当事人"
    LAWYER = "律师"


class PartyRole(str, Enum):
    """诉讼地位枚举。"""

    PLAINTIFF = "原告"
    DEFENDANT = "被告"
    THIRD_PARTY = "第三人"


class PartyType(str, Enum):
    """主体类型枚举（对应平台「添加自然人 / 添加法人 / 添加其他组织」三张表单）。"""

    NATURAL = "自然人"
    LEGAL = "法人/非法人组织"
    ORGANIZATION = "其他组织"


class IdType(str, Enum):
    """证件类型枚举（与在线服务平台常用选项对齐）。"""

    ID_CARD = "居民身份证"
    UNIFIED_CODE = "统一社会信用代码"
    PASSPORT = "护照"


class CaseType(str, Enum):
    """案件类型枚举。"""

    CIVIL = "民事"
    ADMINISTRATIVE = "行政"
    ENFORCEMENT = "执行"


# 代理人证件类型的站点选项（095530 表单快照采集）
AGENT_ID_TYPES: tuple[str, ...] = (
    "居民身份证", "中国公民护照", "台湾居民来往大陆通行证", "港澳居民来往内地通行证",
    "外国公民护照", "户口薄", "统一社会信用代码证", "机动车驾驶证", "军警证件",
    "台湾居民身份证", "港澳居民身份证", "其他",
)
# 代理人类型为「其他」时站点「代理人类型」下拉的可选项（律师 / 法律服务工作者表单
# 各有固定默认值，无需选择）
AGENT_SUBTYPES: tuple[str, ...] = (
    "当事人的近亲属或工作人员",
    "当事人所在社区、单位以及有关社会团体推荐的公民",
    "经赔偿委员会许可的其他公民",
)
# 代理人类型合法取值
AGENT_TYPES: frozenset[str] = frozenset({"律师", "法律服务工作者", "其他"})


class Party(BaseModel):
    """诉讼当事人信息。

    Attributes:
        role: 诉讼地位（原告/被告/第三人）。
        party_type: 主体类型（自然人/法人/其他组织）。
        name: 当事人姓名或单位名称。
        id_type: 证件类型。
        id_number: 证件号码（敏感字段，日志中必须脱敏；其他组织允许为空）。
        phone: 联系电话（敏感字段；格式由自检模块提示）。
        address: 住所地/送达地址。
        legal_representative: 法定代表人/负责人姓名（组织类主体填写）。
        gender: 性别（男/女；自然人居民身份证可由证件号推导）。
        nationality: 国别或地区（平台当事人表单必填，默认中国）。
        legal_rep_phone: 法定代表人手机号码（平台原告法人表单必填项）。
        legal_rep_id_number: 法定代表人证件号码（平台选填项）。
    """

    role: PartyRole
    party_type: PartyType = PartyType.NATURAL
    name: str = Field(min_length=1, max_length=100, description="姓名或单位名称")
    id_type: IdType = IdType.ID_CARD
    id_number: str = Field(default="", max_length=30, description="证件号码")
    phone: str = Field(default="", max_length=30, description="联系电话（手机或座机；被告电话未知时可为空，格式由自检模块提示）")
    address: str = Field(min_length=1, max_length=200, description="住所地或送达地址")
    legal_representative: str | None = Field(default=None, description="法定代表人/负责人")
    gender: str = Field(default="", description="性别（男/女），无法确定时为空")
    nationality: str = Field(default="中国", min_length=1, max_length=30, description="国别或地区")
    legal_rep_phone: str = Field(default="", max_length=30, description="法定代表人手机号码")
    legal_rep_id_number: str = Field(default="", max_length=30, description="法定代表人证件号码")

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, value: str) -> str:
        """校验性别取值（仅允许空/男/女）。

        Args:
            value: 待校验的性别。

        Returns:
            校验通过的性别。

        Raises:
            ValueError: 性别不是 男/女/空 时抛出。
        """
        if value not in ("", "男", "女"):
            raise ValueError("性别只能为「男」「女」或留空")
        return value

    @model_validator(mode="after")
    def validate_party(self) -> "Party":
        """跨字段业务校验：主体类型与证件类型、证件号码、负责人是否匹配。

        号码格式（身份证校验码、电话位数等）不在此硬性拦截，统一由自检模块
        在「开始立案」前提示、由用户确认是否继续。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 主体类型与证件类型/负责人不匹配，或必填证件号码为空时抛出。
        """
        match self.party_type:
            case PartyType.LEGAL:
                if self.id_type != IdType.UNIFIED_CODE:
                    raise ValueError(f"法人主体「{self.name}」必须使用统一社会信用代码")
                if not self.legal_representative:
                    raise ValueError(f"法人主体「{self.name}」必须填写法定代表人")
            case PartyType.ORGANIZATION:
                if self.id_type != IdType.UNIFIED_CODE:
                    raise ValueError(f"其他组织「{self.name}」必须使用统一社会信用代码")
            case PartyType.NATURAL:
                if self.id_type is IdType.UNIFIED_CODE:
                    raise ValueError(f"自然人主体「{self.name}」不能使用统一社会信用代码")
            case _:
                raise ValueError(f"不支持的主体类型：{self.party_type}")
        if self.party_type is not PartyType.ORGANIZATION and not self.id_number.strip():
            raise ValueError(f"「{self.name}」必须填写证件号码")
        return self

    @staticmethod
    def gender_from_id_number(id_number: str) -> str:
        """由 18 位居民身份证号推导性别（GB 11643：第 17 位奇数为男、偶数为女）。

        Args:
            id_number: 身份证号码。

        Returns:
            「男」/「女」；号码不足 18 位或前 17 位含非数字时返回空串。
        """
        if len(id_number) == 18 and id_number[:17].isdigit():
            return "男" if int(id_number[16]) % 2 else "女"
        return ""


class Agent(BaseModel):
    """委托诉讼代理人信息（对应平台「添加律师 / 添加法律服务工作者 / 添加其他」表单）。

    Attributes:
        agent_type: 代理人类型（律师/法律服务工作者/其他）。
        name: 代理人姓名。
        id_type: 代理人证件类型（AGENT_ID_TYPES 之一）。
        id_number: 代理人证件号码（敏感字段）。
        license_number: 执业证号（律师 / 法律服务工作者必填，与证件号码分开）。
        org: 律师事务所/法律服务所名称（其他类型可为空）。
        phone: 联系电话（敏感字段；格式由自检模块提示）。
        address: 地址（可为空）。
        represented: 被代理人名称列表；为空表示代理全部原告。
        subtype: 类型为「其他」时站点「代理人类型」下拉的选项（AGENT_SUBTYPES 之一）。
    """

    agent_type: str = Field(default="律师", description="代理人类型")
    name: str = Field(min_length=1, max_length=100, description="代理人姓名")
    id_type: str = Field(default="居民身份证", description="代理人证件类型")
    id_number: str = Field(default="", max_length=30, description="代理人证件号码")
    license_number: str = Field(default="", max_length=30, description="执业证号")
    org: str = Field(default="", max_length=100, description="律师事务所/法律服务所")
    phone: str = Field(min_length=1, max_length=30, description="联系电话")
    address: str = Field(default="", max_length=200, description="地址")
    represented: list[str] = Field(default_factory=list, description="被代理人（空=全部原告）")
    subtype: str = Field(default=AGENT_SUBTYPES[0], description="站点「代理人类型」选项")

    @field_validator("agent_type")
    @classmethod
    def validate_agent_type(cls, value: str) -> str:
        """代理人类型归一化，非法值回退为律师。

        Args:
            value: 待校验的代理人类型。

        Returns:
            归一化后的代理人类型。
        """
        return value if value in AGENT_TYPES else "律师"

    @field_validator("id_type")
    @classmethod
    def validate_id_type(cls, value: str) -> str:
        """证件类型归一化，非法值回退为居民身份证。

        Args:
            value: 待校验的证件类型。

        Returns:
            归一化后的证件类型。
        """
        return value if value in AGENT_ID_TYPES else "居民身份证"

    @field_validator("subtype")
    @classmethod
    def validate_subtype(cls, value: str) -> str:
        """站点「代理人类型」选项归一化，非法值回退为首个选项。

        Args:
            value: 待校验的选项。

        Returns:
            归一化后的选项。
        """
        return value if value in AGENT_SUBTYPES else AGENT_SUBTYPES[0]

    @field_validator("represented")
    @classmethod
    def validate_represented(cls, value: list[str]) -> list[str]:
        """被代理人去空白、去空项、保序去重。

        Args:
            value: 被代理人名称列表。

        Returns:
            清理后的列表。
        """
        return list(dict.fromkeys(name.strip() for name in value if name.strip()))

    @staticmethod
    def _mask(value: str) -> str:
        """对字符串做脱敏展示（保留首尾各 2 位）。

        Args:
            value: 原始字符串。

        Returns:
            脱敏后的字符串。
        """
        if len(value) <= 4:
            return "****"
        return f"{value[:2]}****{value[-2:]}"

    def masked_id_number(self) -> str:
        """返回脱敏后的证件号码，用于日志输出。

        Returns:
            脱敏后的证件号码字符串。
        """
        return self._mask(self.id_number)


class EvidenceItem(BaseModel):
    """单项证据材料。

    Attributes:
        name: 证据名称（如"借款合同"）。
        file_path: 证据文件路径（支持 pdf/jpg/png/docx）。
        description: 证明目的/内容说明。
    """

    name: str = Field(min_length=1, max_length=100, description="证据名称")
    file_path: Path = Field(description="证据文件路径")
    description: str = Field(default="", max_length=500, description="证明目的")

    @field_validator("file_path")
    @classmethod
    def validate_file(cls, value: Path) -> Path:
        """校验证据文件存在、格式受支持且大小不超过平台限制。

        平台支持范围（依据官方操作手册 §2.2/§3.1.2）：
        - 流式文件：doc/docx/wps
        - 版式文件：OFD/PDF
        - 图片：jpg/jpeg/png（扫描件不超过 20M）

        Args:
            value: 证据文件路径。

        Returns:
            校验通过的绝对路径。

        Raises:
            ValueError: 文件不存在、格式不受支持或超过 20M 时抛出。
        """
        allowed_suffixes: frozenset[str] = frozenset(
            {".pdf", ".jpg", ".jpeg", ".png", ".docx", ".doc", ".wps", ".ofd"}
        )
        max_file_size: int = 20 * 1024 * 1024  # 平台单文件上限 20M
        resolved: Path = value.resolve()
        if not resolved.is_file():
            raise ValueError(f"证据文件不存在：{resolved}")
        if resolved.suffix.lower() not in allowed_suffixes:
            raise ValueError(
                f"证据文件格式不支持：{resolved.suffix}，允许格式：{sorted(allowed_suffixes)}"
            )
        if resolved.stat().st_size > max_file_size:
            raise ValueError(f"证据文件超过平台 20M 限制：{resolved.name}")
        return resolved


class CaseInfo(BaseModel):
    """立案所需完整案件信息（流程驱动的根模型）。

    Attributes:
        case_type: 案件类型。
        court_name: 受诉法院全称。
        parties: 当事人列表（至少含一名原告与一名被告）。
        claims: 诉讼请求列表。
        facts_and_reasons: 事实与理由陈述。
        lawsuit_amount: 诉讼标的额（元）。
        evidence: 证据材料列表。
        case_number_alias: 内部案件简称，用于输出文件命名。
    """

    case_type: CaseType
    cause_of_action: str = Field(
        min_length=2, max_length=100, description="立案案由（如：民间借贷纠纷），向导第三步检索用"
    )
    applicant_type: ApplicantType = Field(
        default=ApplicantType.PARTY, description="申请人类型（当事人/律师）"
    )
    court_name: str = Field(min_length=4, max_length=100, description="受诉法院全称")
    parties: list[Party] = Field(min_length=2, description="当事人列表")
    agents: list[Agent] = Field(default_factory=list, description="委托诉讼代理人列表")
    claims: list[str] = Field(min_length=1, description="诉讼请求列表")
    facts_and_reasons: str = Field(min_length=10, max_length=10000, description="事实与理由")
    lawsuit_amount: float = Field(ge=0, description="诉讼标的额（元）")
    evidence: list[EvidenceItem] = Field(default_factory=list, description="证据材料")
    case_number_alias: str = Field(min_length=1, max_length=50, description="内部案件简称")

    @model_validator(mode="after")
    def validate_case(self) -> "CaseInfo":
        """跨字段校验：必须至少包含一名原告和一名被告。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 当事人结构不完整时抛出。
        """
        # 通过枚举取值比对，避免成员名歧义
        role_values: set[str] = {party.role.value for party in self.parties}
        if "原告" not in role_values:
            raise ValueError("当事人列表中必须至少包含一名原告")
        if "被告" not in role_values:
            raise ValueError("当事人列表中必须至少包含一名被告")
        return self
