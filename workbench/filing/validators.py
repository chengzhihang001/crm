"""立案字段自检与安全自动修正模块。

读入诉状后、以及点击「开始立案」前，按各字段的固有规律做自检：
    - 居民身份证号：18 位、GB 11643 校验码、出生日期、省份代码、性别与第 17 位一致；
    - 统一社会信用代码：18 位、GB 32100 字符集与校验码、登记管理部门代码、行政区划码；
    - 手机号 / 座机号、律师执业证号（17 位数字）、法院名称（以「人民法院」结尾）；
    - 名称、住所地、负责人、执业机构等文本：非空且不含站点禁用字符；
    - 护照、港澳台通行证等证件：只查空值与禁用字符。

同时提供不改变语义的安全自动修正：号码类字段去空格、全角转半角、字母 x 大写，
自然人性别按身份证号纠正。

本模块只做判断与文本修正，不访问网络与界面；入参为界面实体字典
（当事人 / 代理人面板的键名），可在 pydantic 模型构建之前使用。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from filing.models import Party

logger: logging.Logger = logging.getLogger(__name__)

# 证件类型文案（与界面取值一致）
ID_CARD: str = "居民身份证"
UNIFIED_CODE: str = "统一社会信用代码"

# 站点当事人/代理人表单禁用的特殊字符（站点提示"不支持输入~！@#￥%等特殊字符"，
# 此处为已确认命中的字符及其全角/半角变体；完整清单由站点服务端按字段下发）
FORM_FORBIDDEN_CHARS: tuple[str, ...] = (
    "~", "～", "!", "！", "@", "＠", "#", "＃", "$", "￥", "%", "％",
)

# 主体类型文案（界面表单取值）
TYPE_NATURAL: str = "自然人"
TYPE_LEGAL: str = "法人"
TYPE_ORGANIZATION: str = "其他组织"
# 组织类主体（法人 / 其他组织）：需要负责人信息，证件类型为统一社会信用代码
ORGANIZATION_TYPES: frozenset[str] = frozenset({TYPE_LEGAL, TYPE_ORGANIZATION})

# 代理人类型（界面表单取值）
AGENT_LAWYER: str = "律师"
AGENT_LEGAL_WORKER: str = "法律服务工作者"
AGENT_OTHER: str = "其他"

# GB 11643 居民身份证：前 17 位加权因子与校验码表
_ID_WEIGHTS: tuple[int, ...] = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_ID_CHECK_CHARS: str = "10X98765432"
# GB/T 2260 省级行政区代码（身份证前两位、信用代码行政区划码前两位）
_PROVINCE_CODES: frozenset[str] = frozenset(
    "11 12 13 14 15 21 22 23 31 32 33 34 35 36 37 41 42 43 44 45 46 "
    "50 51 52 53 54 61 62 63 64 65 71 81 82".split()
)
# GB 32100 统一社会信用代码：字符集、加权因子、登记管理部门代码
_CODE_CHARSET: str = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_CODE_WEIGHTS: tuple[int, ...] = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
_DEPT_CODES: frozenset[str] = frozenset("123456789ANY")

# 号码格式正则
_MOBILE_PATTERN: re.Pattern[str] = re.compile(r"^1[3-9]\d{9}$")
_DIGITS_PATTERN: re.Pattern[str] = re.compile(r"^\d+$")
_LICENSE_PATTERN: re.Pattern[str] = re.compile(r"^\d{17}$")

# 住所地最少字数（过短通常为诉状识别截断）
_MIN_ADDRESS_LENGTH: int = 6
# 被代理人多项之间的分隔符
_NAME_SEPARATORS: re.Pattern[str] = re.compile(r"[、,，;；\n/]+")


class IssueKind(str, Enum):
    """自检问题类别。"""

    EMPTY = "未填"
    FORBIDDEN = "禁用字符"
    FORMAT = "格式存疑"


@dataclass(frozen=True)
class CheckIssue:
    """一条自检问题。

    Attributes:
        subject: 问题所属对象，如「原告「张三」」「代理人2「李四」」。
        field: 字段名，如「住所地」「身份证号」。
        value: 字段值（证件号、电话等敏感字段为脱敏值）。
        kind: 问题类别。
        hint: 具体原因与修改建议。
    """

    subject: str
    field: str
    value: str
    kind: IssueKind
    hint: str

    @property
    def text(self) -> str:
        """问题的完整描述文本（用于弹窗与日志）。"""
        return f"{self.subject} · {self.field}：{self.value or '（空）'}，{self.hint}"


# ---- 基础工具 ----

def mask_value(value: str) -> str:
    """对证件号、电话等敏感字段做脱敏展示（保留首尾各 2 位）。

    Args:
        value: 原始字符串。

    Returns:
        脱敏后的字符串。
    """
    if len(value) <= 4:
        return "****"
    return f"{value[:2]}{'*' * (len(value) - 4)}{value[-2:]}"


def normalize_code(value: str) -> str:
    """规范化号码类文本：去空白、全角转半角、字母 x 大写（不改变号码本身）。

    Args:
        value: 原始文本。

    Returns:
        规范化后的文本。
    """
    chars: list[str] = []
    for char in value:
        code: int = ord(char)
        if char.isspace():
            continue
        if 0xFF01 <= code <= 0xFF5E:
            char = chr(code - 0xFEE0)
        chars.append("X" if char == "x" else char)
    return "".join(chars)


def find_forbidden_char(value: str) -> str:
    """返回文本中首个站点禁用的特殊字符。

    Args:
        value: 待检查的表单字段文本。

    Returns:
        命中的字符；未命中时返回空串。
    """
    for char in value:
        if char in FORM_FORBIDDEN_CHARS:
            return char
    return ""


def remove_forbidden_chars(value: str) -> str:
    """删除文本中全部站点禁用的特殊字符（用户选择「系统自动删除」时使用）。

    Args:
        value: 原始文本。

    Returns:
        删除禁用字符后的文本。
    """
    return "".join(char for char in value if char not in FORM_FORBIDDEN_CHARS)


def split_names(value: str) -> list[str]:
    """把被代理人文本按分隔符拆成姓名列表（去空白、去空项、保序去重）。

    Args:
        value: 被代理人文本，如「张三、李四」。

    Returns:
        姓名列表；为空时返回空列表。
    """
    names: list[str] = [name.strip() for name in _NAME_SEPARATORS.split(value)]
    return list(dict.fromkeys(name for name in names if name))


# ---- 单字段格式校验（返回空串表示通过） ----

def check_id_card(value: str) -> str:
    """校验 18 位居民身份证号（GB 11643）。

    Args:
        value: 身份证号码（已脱敏前原文，函数内先做规范化）。

    Returns:
        错误原因；校验通过返回空串。
    """
    number: str = normalize_code(value)
    if _DIGITS_PATTERN.fullmatch(number) and len(number) == 15:
        return "为 15 位旧号，请核对并升级为 18 位"
    if not _DIGITS_PATTERN.fullmatch(number[:17]) or number[-1:] not in set("0123456789X"):
        return "含非数字字符"
    if len(number) != 18:
        return f"位数不对（应为 18 位，实际 {len(number)} 位）"
    if number[:2] not in _PROVINCE_CODES:
        return f"前两位「{number[:2]}」不是有效的省份代码"
    try:
        birth: date = datetime.strptime(number[6:14], "%Y%m%d").date()
    except ValueError:
        return f"出生日期「{number[6:14]}」不是有效日期"
    if birth > date.today():
        return "出生日期晚于今天"
    total: int = sum(int(digit) * weight for digit, weight in zip(number[:17], _ID_WEIGHTS))
    expected: str = _ID_CHECK_CHARS[total % 11]
    if number[17] != expected:
        return f"校验码不符（按前 17 位计算，末位应为「{expected}」）"
    return ""


def check_credit_code(value: str) -> str:
    """校验 18 位统一社会信用代码（GB 32100）。

    Args:
        value: 统一社会信用代码原文。

    Returns:
        错误原因；校验通过返回空串。
    """
    # 统一社会信用代码的字母须大写（大小写不改变代码含义，属安全规范化）
    code: str = normalize_code(value).upper()
    if len(code) != 18:
        return f"位数不对（应为 18 位，实际 {len(code)} 位）"
    if any(char not in _CODE_CHARSET for char in code):
        return "含有非法字符（仅允许数字及除 I、O、Z、S、V 外的大写字母）"
    if code[0] not in _DEPT_CODES:
        return f"首位「{code[0]}」不是有效的登记管理部门代码"
    if not code[2:8].isdigit() or code[2:4] not in _PROVINCE_CODES:
        return f"行政区划码「{code[2:8]}」无效"
    total: int = sum(
        _CODE_CHARSET.index(char) * weight for char, weight in zip(code[:17], _CODE_WEIGHTS)
    )
    expected: str = _CODE_CHARSET[(31 - total % 31) % 31]
    if code[17] != expected:
        return f"校验码不符（按前 17 位计算，末位应为「{expected}」）"
    return ""


def check_phone(value: str, *, mobile_only: bool = False) -> str:
    """校验联系电话。

    规则：
        - 手机号：11 位，1 开头且第二位为 3-9；
        - 座机（带区号）：0 开头，区号 3-4 位 + 号码 7-8 位，共 10-12 位；
        - 座机（不带区号）：7-8 位；
        - 允许中间的连字符与空格。

    Args:
        value: 电话原文。
        mobile_only: True 表示站点该栏位仅接受手机号。

    Returns:
        错误原因；校验通过返回空串。
    """
    digits: str = normalize_code(value).replace("-", "")
    if not digits:
        return "未填写"
    if not _DIGITS_PATTERN.fullmatch(digits):
        return "含非数字字符"
    if _MOBILE_PATTERN.fullmatch(digits):
        return ""
    if mobile_only:
        return "不是有效手机号（应为 11 位，1 开头且第二位为 3-9）"
    if digits.startswith("1"):
        return f"以 1 开头应为手机号（应为 11 位，实际 {len(digits)} 位）"
    if digits.startswith("0"):
        if 10 <= len(digits) <= 12:
            return ""
        return f"座机位数不对（带区号应为 10-12 位，实际 {len(digits)} 位）"
    if 7 <= len(digits) <= 8:
        return ""
    return f"位数不对（手机 11 位或座机 7-12 位，实际 {len(digits)} 位）"


def check_license_number(value: str) -> str:
    """校验律师执业证号（17 位数字）。

    Args:
        value: 执业证号原文。

    Returns:
        错误原因；校验通过返回空串。
    """
    number: str = normalize_code(value)
    if _LICENSE_PATTERN.fullmatch(number):
        return ""
    if not number.isdigit():
        return "含非数字字符"
    return f"位数不对（应为 17 位，实际 {len(number)} 位）"


def check_court_name(value: str) -> str:
    """校验受理法院名称（应以「人民法院」结尾）。

    Args:
        value: 法院名称。

    Returns:
        错误原因；校验通过返回空串。
    """
    name: str = value.strip()
    if not name:
        return "未填写"
    if not name.endswith("人民法院"):
        return "名称不以「人民法院」结尾，请核对法院全称"
    return ""


# ---- 实体级自检 ----

def _check_text(
    issues: list[CheckIssue],
    subject: str,
    field: str,
    value: str,
    *,
    required: bool = True,
) -> None:
    """检查文本类字段：必填未填 / 禁用字符（结果追加到 issues）。

    Args:
        issues: 问题列表（原地追加）。
        subject: 所属对象描述。
        field: 字段名。
        value: 字段原文。
        required: True 表示未填写即计入问题。
    """
    value = value.strip()
    if not value:
        if required:
            issues.append(CheckIssue(subject, field, "", IssueKind.EMPTY, "必填项未填写"))
        return
    hit: str = find_forbidden_char(value)
    if hit:
        issues.append(
            CheckIssue(
                subject, field, value, IssueKind.FORBIDDEN, f"含站点不支持的字符「{hit}」"
            )
        )


def _check_code(
    issues: list[CheckIssue],
    subject: str,
    field: str,
    value: str,
    hint: str,
    *,
    required: bool,
) -> None:
    """检查号码类字段：必填未填 / 禁用字符 / 格式校验（结果追加到 issues）。

    Args:
        issues: 问题列表（原地追加）。
        subject: 所属对象描述。
        field: 字段名。
        value: 号码原文。
        hint: 格式校验返回的错误原因（空串表示通过）。
        required: True 表示未填写即计入问题。
    """
    value = value.strip()
    if not value:
        if required:
            issues.append(CheckIssue(subject, field, "", IssueKind.EMPTY, "必填项未填写"))
        return
    hit: str = find_forbidden_char(value)
    if hit:
        issues.append(
            CheckIssue(
                subject, field, mask_value(value), IssueKind.FORBIDDEN,
                f"含站点不支持的字符「{hit}」",
            )
        )
        return
    if hint:
        issues.append(CheckIssue(subject, field, mask_value(value), IssueKind.FORMAT, hint))


def check_party(entity: Mapping[str, str]) -> list[CheckIssue]:
    """自检一位当事人（自然人 / 法人 / 其他组织），按主体类型套用对应规则。

    Args:
        entity: 当事人面板实体字典。

    Returns:
        问题列表（空列表表示通过）。
    """
    role: str = entity.get("role", "")
    ptype: str = entity.get("type", TYPE_NATURAL)
    subject: str = f"{role}「{entity.get('name') or '未命名'}」"
    issues: list[CheckIssue] = []

    _check_text(
        issues, subject, "姓名" if ptype == TYPE_NATURAL else "名称", entity.get("name", "")
    )
    address: str = entity.get("address", "")
    _check_text(issues, subject, "住所地", address)
    if address.strip() and len(address.strip()) < _MIN_ADDRESS_LENGTH:
        issues.append(
            CheckIssue(subject, "住所地", address.strip(), IssueKind.FORMAT,
                       "内容过短，请核对是否识别截断")
        )
    _check_text(issues, subject, "国别或地区", entity.get("nationality", ""))

    if ptype in ORGANIZATION_TYPES:
        _check_text(issues, subject, "负责人", entity.get("legal_rep", ""))
        id_number: str = entity.get("id_number", "")
        _check_code(issues, subject, "统一社会信用代码", id_number,
                    check_credit_code(id_number), required=ptype == TYPE_LEGAL)
        rep_phone: str = entity.get("legal_rep_phone", "")
        # 「负责人手机号」仅原告法人为必填；其他组织的负责人电话填在「联系电话」栏
        _check_code(
            issues, subject, "负责人手机号", rep_phone,
            check_phone(rep_phone, mobile_only=True),
            required=ptype == TYPE_LEGAL and role == "原告",
        )
        rep_id_number: str = entity.get("legal_rep_id_number", "")
        rep_hint: str = (
            check_id_card(rep_id_number)
            if rep_id_number and entity.get("legal_rep_id_type", ID_CARD) == ID_CARD
            else ""
        )
        _check_code(issues, subject, "负责人证件号码", rep_id_number, rep_hint, required=False)
    else:
        id_type: str = entity.get("id_type", ID_CARD)
        id_number = entity.get("id_number", "")
        hint: str = check_id_card(id_number) if id_type == ID_CARD else ""
        _check_code(
            issues, subject, "身份证号" if id_type == ID_CARD else "证件号码",
            id_number, hint, required=True,
        )
    # 涉外自然人电话格式各国不一，不做位数校验
    foreign_natural: bool = (
        ptype not in ORGANIZATION_TYPES
        and entity.get("nationality", "中国") not in ("中国", "")
    )
    phone: str = entity.get("phone", "")
    phone_hint: str = ""
    if not foreign_natural:
        # 其他组织的「联系电话」对应站点必填的「主要负责人手机号码」，仅接受手机号
        phone_hint = check_phone(phone, mobile_only=ptype == TYPE_ORGANIZATION)
    _check_code(
        issues, subject, "负责人手机号" if ptype == TYPE_ORGANIZATION else "联系电话",
        phone, phone_hint, required=True,
    )
    return issues


def check_agent(
    entity: Mapping[str, str], party_names: Sequence[str] = (), index: int = 1
) -> list[CheckIssue]:
    """自检一位委托诉讼代理人。

    Args:
        entity: 代理人面板实体字典。
        party_names: 案件当事人名称全集（校验被代理人是否在其中）。
        index: 代理人序号（用于问题描述）。

    Returns:
        问题列表（空列表表示通过）。
    """
    subject: str = f"代理人{index}「{entity.get('name') or '未命名'}」"
    agent_type: str = entity.get("agent_type", AGENT_LAWYER)
    issues: list[CheckIssue] = []

    _check_text(issues, subject, "姓名", entity.get("name", ""))
    id_type: str = entity.get("id_type", ID_CARD)
    id_number: str = entity.get("id_number", "")
    hint: str = check_id_card(id_number) if id_type == ID_CARD else ""
    _check_code(
        issues, subject, "身份证号" if id_type == ID_CARD else "证件号码",
        id_number, hint, required=True,
    )
    if agent_type in (AGENT_LAWYER, AGENT_LEGAL_WORKER):
        license_number: str = entity.get("license_number", "")
        license_hint: str = (
            check_license_number(license_number) if agent_type == AGENT_LAWYER else ""
        )
        _check_code(issues, subject, "执业证号", license_number, license_hint, required=True)
        _check_text(issues, subject, "执业机构", entity.get("org", ""))
    else:
        _check_text(issues, subject, "单位", entity.get("org", ""), required=False)
        if not entity.get("subtype", "").strip():
            issues.append(
                CheckIssue(subject, "代理人类型", "", IssueKind.EMPTY,
                           "类型为「其他」时须选择站点「代理人类型」")
            )
    phone: str = entity.get("phone", "")
    _check_code(issues, subject, "联系电话", phone, check_phone(phone), required=True)
    known: set[str] = set(party_names)
    for name in split_names(entity.get("represented", "")):
        if name not in known:
            issues.append(
                CheckIssue(subject, "被代理人", name, IssueKind.FORMAT,
                           "不在当事人列表中，请核对名称")
            )
    return issues


def check_parties(parties: Sequence[Mapping[str, str]]) -> list[CheckIssue]:
    """批量自检当事人列表。

    Args:
        parties: 当事人实体字典列表。

    Returns:
        合并后的问题列表。
    """
    issues: list[CheckIssue] = []
    for party in parties:
        issues.extend(check_party(party))
    return issues


def check_agents(
    agents: Sequence[Mapping[str, str]], party_names: Sequence[str] = ()
) -> list[CheckIssue]:
    """批量自检代理人列表。

    Args:
        agents: 代理人实体字典列表。
        party_names: 案件当事人名称全集。

    Returns:
        合并后的问题列表。
    """
    issues: list[CheckIssue] = []
    for index, agent in enumerate(agents, start=1):
        issues.extend(check_agent(agent, party_names, index))
    return issues


def split_by_kind(
    issues: Sequence[CheckIssue], kind: IssueKind
) -> tuple[list[CheckIssue], list[CheckIssue]]:
    """把问题列表按类别拆成（该类别问题, 其余问题）。

    Args:
        issues: 问题列表。
        kind: 目标类别。

    Returns:
        (目标类别问题列表, 其余问题列表) 元组。
    """
    return [i for i in issues if i.kind is kind], [i for i in issues if i.kind is not kind]


# ---- 安全自动修正 ----

def apply_safe_fixes_party(entity: dict[str, str]) -> list[str]:
    """对一位当事人应用安全自动修正（原地修改）。

    修正内容：证件号码 / 电话去空格、全角转半角、字母 x 大写；自然人性别按身份证号
    纠正。不改动名称、地址等登记信息的正文。

    Args:
        entity: 当事人实体字典（原地修改）。

    Returns:
        修正说明列表（空列表表示无需修正）。
    """
    changes: list[str] = []
    prefix: str = f"{entity.get('role', '')}「{entity.get('name') or '未命名'}」"
    for key, label in (
        ("id_number", "证件号码"),
        ("legal_rep_phone", "负责人手机号"),
        ("legal_rep_id_number", "负责人证件号码"),
        ("phone", "联系电话"),
    ):
        before: str = entity.get(key, "")
        after: str = normalize_code(before)
        # 统一社会信用代码的字母统一转为大写
        if key == "id_number" and entity.get("id_type") == UNIFIED_CODE:
            after = after.upper()
        if after != before:
            entity[key] = after
            changes.append(f"{prefix}{label}（去空格/全角转半角/字母大写）")
            logger.info("已自动修正%s%s：%s → %s", prefix, label,
                        mask_value(before), mask_value(after))
    if (
        entity.get("type", TYPE_NATURAL) not in ORGANIZATION_TYPES
        and entity.get("id_type", ID_CARD) == ID_CARD
    ):
        derived: str = Party.gender_from_id_number(entity.get("id_number", ""))
        if derived and entity.get("gender", "") != derived:
            entity["gender"] = derived
            changes.append(f"{prefix}性别按身份证号纠正为「{derived}」")
            logger.info("已自动纠正%s性别：%s", prefix, derived)
    return changes


def apply_safe_fixes_agent(entity: dict[str, str]) -> list[str]:
    """对一位代理人应用安全自动修正（原地修改）。

    Args:
        entity: 代理人实体字典（原地修改）。

    Returns:
        修正说明列表（空列表表示无需修正）。
    """
    changes: list[str] = []
    prefix: str = f"代理人「{entity.get('name') or '未命名'}」"
    for key, label in (
        ("id_number", "证件号码"),
        ("license_number", "执业证号"),
        ("phone", "联系电话"),
    ):
        before: str = entity.get(key, "")
        after: str = normalize_code(before)
        if after != before:
            entity[key] = after
            changes.append(f"{prefix}{label}（去空格/全角转半角/字母大写）")
            logger.info("已自动修正%s%s：%s → %s", prefix, label,
                        mask_value(before), mask_value(after))
    return changes


def strip_forbidden_party(entity: dict[str, str]) -> list[str]:
    """删除当事人文本字段中的站点禁用字符（用户选择「系统自动删除」时调用）。

    仅处理会被站点做字符校验的文本字段：名称、住所地、负责人。

    Args:
        entity: 当事人实体字典（原地修改）。

    Returns:
        发生改动的字段说明列表。
    """
    changes: list[str] = []
    for key, label in (("name", "名称"), ("address", "住所地"), ("legal_rep", "负责人")):
        before: str = entity.get(key, "")
        after: str = remove_forbidden_chars(before)
        if after != before:
            entity[key] = after
            changes.append(f"{label}「{before}」→「{after}」")
    return changes


def strip_forbidden_agent(entity: dict[str, str]) -> list[str]:
    """删除代理人文本字段中的站点禁用字符（用户选择「系统自动删除」时调用）。

    Args:
        entity: 代理人实体字典（原地修改）。

    Returns:
        发生改动的字段说明列表。
    """
    changes: list[str] = []
    for key, label in (("name", "姓名"), ("org", "执业机构"), ("address", "地址")):
        before: str = entity.get(key, "")
        after: str = remove_forbidden_chars(before)
        if after != before:
            entity[key] = after
            changes.append(f"{label}「{before}」→「{after}」")
    return changes
