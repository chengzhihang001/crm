# -*- coding: utf-8 -*-
"""案件日期字段规范化工具（配合工作台同步与历史数据清洗）。

``cases`` 表的日期字段在库中为 String 且历史格式混排（``2026.09.02``、``2026.4.1``、
``2026-04-01``、``2026/4/20 9:30``、``2026年12月31日``、``2026.09``、空等），
工作台 ``/cases/push`` 仍直接写字符串，因此**不修改列类型**，改为在写入侧与清洗脚本中
统一规范化为 ``YYYY-MM-DD``（仅年月为 ``YYYY-MM``），无法识别的值原样保留，绝不丢数据。
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any, Optional

logger = logging.getLogger(__name__)

# 需要规范的案件日期字段（与 cases 表列名一致，含保全相关字段）
DATE_FIELDS: tuple[str, ...] = (
    'filing_submit_date',
    'filing_pass_date',
    'mail_date',
    'fee_pay_date',
    'hearing_date',
    'judgment_date',
    'judgment_effective_date',
    'preservation_date',
    'preservation_ruling_date',
)

# 标准写法快速路径：已是 YYYY-MM-DD / YYYY-MM 时直接返回，不做拆分
_STD_DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_STD_YEAR_MONTH_PATTERN = re.compile(r'^\d{4}-\d{2}$')
# 完整日期：年(2~4位) + 分隔符 + 月(1~2位) + 分隔符 + 日(1~2位)，可带「日」字与时间部分
_FULL_DATE_PATTERN = re.compile(
    r'^\s*(\d{2,4})\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})\s*日?'
    r'(?:[T\s]+\d{1,2}\s*[:：时]\s*\d{1,2}(?:\s*[:：分]\s*\d{1,2})?\s*秒?)?\s*$'
)
# 仅年月：年(2~4位) + 分隔符 + 月(1~2位)，可带「月」字
_YEAR_MONTH_PATTERN = re.compile(r'^\s*(\d{2,4})\s*[年./\-]\s*(\d{1,2})\s*月?\s*$')
# 两位年份可确定为 20xx 的上限（00~69 → 2000~2069；其余无法确定则原样返回）
_TWO_DIGIT_YEAR_MAX = 69


def _expand_year(raw_year: int) -> Optional[int]:
    """把年份数字展开为四位年份。

    Args:
        raw_year: 正则捕获到的年份数字（2 位或 4 位）。

    Returns:
        Optional[int]: 四位年份；两位年份无法确定为 20xx 时返回 None。
    """
    if 1000 <= raw_year <= 9999:
        return raw_year
    if 0 <= raw_year <= _TWO_DIGIT_YEAR_MAX:
        return 2000 + raw_year
    return None


def normalize_date_str(raw: str | None) -> str:
    """把混排日期字符串规范化为 ``YYYY-MM-DD``（仅年月为 ``YYYY-MM``）。

    支持 ``.``、``-``、``/``、``年/月/日`` 作为分隔符；允许前导零缺失（``2026.4.1``）；
    允许带时间部分（如 ``2026/4/20 9:30``，规范化时丢弃时间只留日期）；
    两位年份（如 ``26.4.1``）仅在可确定为 20xx 时展开为 ``2026-04-01``。
    无法识别的值原样返回（不抛异常、不丢数据）；空值统一返回空字符串。

    Args:
        raw: 数据库原始值或请求传入值，可为 None。

    Returns:
        str: 规范化后的日期字符串；无法识别时返回原文；空值返回 ``''``。

    Examples:
        >>> normalize_date_str('2026.4.1')
        '2026-04-01'
        >>> normalize_date_str('2026.09')
        '2026-09'
        >>> normalize_date_str('abc')
        'abc'
    """
    if raw is None:
        return ''
    text = str(raw).strip()
    if not text:
        return ''
    # 已是标准写法：直接返回，避免多余的正则扫描
    if _STD_DATE_PATTERN.match(text) or _STD_YEAR_MONTH_PATTERN.match(text):
        return text

    match = _FULL_DATE_PATTERN.match(text)
    if match:
        year = _expand_year(int(match.group(1)))
        if year is None:
            return text
        month, day = int(match.group(2)), int(match.group(3))
        try:
            normalized = date(year, month, day)
        except ValueError:
            # 非法月日（如 2026-02-30）不猜测，原样保留
            return text
        return normalized.strftime('%Y-%m-%d')

    match = _YEAR_MONTH_PATTERN.match(text)
    if match:
        year = _expand_year(int(match.group(1)))
        month = int(match.group(2))
        if year is None or not 1 <= month <= 12:
            return text
        return f"{year:04d}-{month:02d}"

    return text


def normalize_case_dates(case_obj: Any) -> dict[str, tuple[str, str]]:
    """就地对案件对象的日期字段做规范化。

    ``None`` 值保持原样（避免把空值改写成空字符串产生无意义变更）；
    只有规范化结果与旧值不同的字段才会被改写并出现在返回值中。

    Args:
        case_obj: 带有 ``DATE_FIELDS`` 中属性的案件对象（ORM 实例或任意同名对象）。

    Returns:
        dict[str, tuple[str, str]]: 变更映射，键为字段名，值为 (旧值, 新值)。
    """
    changes: dict[str, tuple[str, str]] = {}
    for field in DATE_FIELDS:
        old_value = getattr(case_obj, field, None)
        if old_value is None:
            continue
        new_value = normalize_date_str(old_value)
        if new_value == old_value:
            continue
        setattr(case_obj, field, new_value)
        changes[field] = (str(old_value), new_value)
    return changes
