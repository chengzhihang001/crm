# -*- coding: utf-8 -*-
"""办案台账接口：列表（5 个视图）、台账行更新、按成交客户生成、Excel 导出，以及客户成交自动建案钩子。

视图判定完全依据 ``cases.source_sheet`` 字段（导入时的来源子表），与工作台四张业务表一致：
主表/空 → active；待完结 → pending；完结表 → completed；律所三方 → third_party。
数据范围与 ``app/api/v1/cases.py`` 列表口径保持一致（客户归属 / 服务单归属 / 创建人）。
"""
import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import case as sa_case
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.common import (
    check_scope_by_uid,
    get_active_uid,
    log_change,
    scope_user_ids,
)
from app.core.database import get_db
from app.models.case import Case
from app.models.customer import Customer
from app.models.service import Service
from app.models.user import User
from app.services import date_normalize

logger = logging.getLogger(__name__)

router = APIRouter()

# 台账视图（前端 Tab）：active 在办 / pending 待完结 / completed 完结 / third_party 律所三方 / all 全部
LEDGER_VIEWS: tuple[str, ...] = ('active', 'pending', 'completed', 'third_party', 'all')
# 来源子表名 → 视图
SHEET_OF_VIEW: dict[str, str] = {
    'pending': '待完结',
    'completed': '完结表',
    'third_party': '律所三方',
}
# 列表返回的台账字段（顺序即前端表格列顺序）
LEDGER_FIELDS: tuple[str, ...] = (
    'case_no', 'court', 'filing_submit_date', 'filing_pass_date', 'mail_date', 'tracking_no',
    'fee_pay_date', 'hearing_date', 'judgment_date', 'judgment_effective_date',
    'service_org', 'sales_person', 'account_manager', 'legal_specialist',
    'filing_progress', 'service_result', 'remark',
)
# PUT 严格白名单（白名单外字段一律忽略）
WRITABLE_FIELDS: frozenset[str] = frozenset(LEDGER_FIELDS) | {'court_phone', 'repaid_amount'}
# 允许的日期筛选字段
DATE_FIELDS: tuple[str, ...] = (
    'filing_submit_date', 'filing_pass_date', 'hearing_date', 'judgment_date',
)
# 台账字段 → 中文名称（审计日志展示与导出表头）
LEDGER_LABELS: dict[str, str] = {
    'case_no': '案号', 'court': '立案法院', 'court_phone': '法院电话',
    'filing_submit_date': '立案提交日期', 'filing_pass_date': '立案通过时间',
    'mail_date': '材料邮寄时间', 'tracking_no': '邮寄单号', 'fee_pay_date': '缴纳诉讼费时间',
    'hearing_date': '开庭时间', 'judgment_date': '判决日', 'judgment_effective_date': '判决生效日',
    'service_org': '服务机构', 'sales_person': '业务人员', 'account_manager': '管户经理',
    'legal_specialist': '法务专员', 'filing_progress': '立案进度', 'service_result': '服务结果',
    'remark': '备注', 'repaid_amount': '累计回款',
}
# 导出列顺序（与前端台账表头一致）
EXPORT_COLUMNS: tuple[tuple[str, str], ...] = (
    ('customer_name', '客户名称'), ('case_no', '案号'), ('court', '立案法院'),
    ('court_phone', '法院电话'), ('filing_submit_date', '立案提交日期'),
    ('filing_pass_date', '立案通过时间'), ('mail_date', '材料邮寄时间'),
    ('tracking_no', '邮寄单号'), ('fee_pay_date', '缴纳诉讼费时间'),
    ('hearing_date', '开庭时间'), ('judgment_date', '判决日'),
    ('judgment_effective_date', '判决生效日'), ('service_org', '服务机构'),
    ('sales_person', '业务人员'), ('account_manager', '管户经理'),
    ('legal_specialist', '法务专员'), ('filing_progress', '立案进度'),
    ('service_result', '服务结果'), ('repaid_amount', '累计回款'), ('remark', '备注'),
)
# 兼容多种日期写法：2026.4.1 / 2026-04-01 / 2026/4/1 / 2026年4月1日 / 2026.12.15 09:40
_DATE_PATTERN = re.compile(r'(\d{4})\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})')
_COMPACT_DATE_PATTERN = re.compile(r'^(\d{4})(\d{2})(\d{2})$')
# 标准写法快速路径：清洗后绝大多数值命中此格式，直接按字符串比较/解析，不做额外正则提取
_STD_DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')
# 日期粗筛允许的最大年份跨度（超过则跳过粗筛，直接全量取回后按解析结果精确过滤）
MAX_PREFILTER_YEARS = 20
# 单次导出行数上限：超过则提示缩小筛选范围，避免一次性取回全部数据并生成超大文件
EXPORT_ROW_LIMIT = 20000


def _parse_date_value(value: Any) -> Optional[date]:
    """从台账日期字段的原始字符串中解析出日期（兼容中文/点号/斜杠混排格式）。

    标准 ``YYYY-MM-DD`` 走快速解析路径（清洗后的数据），其余混排历史写法仍按正则兼容，
    保证未清洗的脏数据依旧能被筛选命中。

    Args:
        value: 数据库中的日期字段值或请求参数值。

    Returns:
        Optional[date]: 解析成功返回日期，无法识别返回 None。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    if _STD_DATE_PATTERN.match(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    match = _DATE_PATTERN.search(text) or _COMPACT_DATE_PATTERN.match(text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _parse_query_date(raw: Optional[str], name: str) -> Optional[date]:
    """解析筛选用的起止日期参数（YYYY-MM-DD，兼容 YYYY/M/D 等分隔符）。

    Args:
        raw: 请求传入的日期字符串。
        name: 参数名（用于错误提示）。

    Returns:
        Optional[date]: 解析结果；未传返回 None。

    Raises:
        HTTPException: 格式非法或不是有效日期时返回 400。
    """
    if raw is None or not str(raw).strip():
        return None
    parsed = _parse_date_value(raw)
    if parsed is None:
        raise HTTPException(status_code=400, detail=f"{name} 格式应为 YYYY-MM-DD，收到：{raw}")
    return parsed


def _scope_condition(db: Session, user: Optional[User]):
    """生成办案台账的数据范围过滤条件（与 /cases 列表口径一致）。

    Args:
        db: 数据库会话。
        user: 当前登录用户；为 None 时不限制。

    Returns:
        Optional[Any]: SQLAlchemy 过滤条件；None 表示不限（超管或 data_scope=all）。
    """
    if user is None:
        return None
    ids = scope_user_ids(db, user)
    if ids is None:
        return None
    cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
    svc_ids = db.query(Service.id).filter(Service.owner_id.in_(ids))
    return or_(Case.customer_id.in_(cust_ids), Case.service_id.in_(svc_ids),
               Case.created_by.in_(ids))


def _view_condition(view: str):
    """返回视图对应的 source_sheet 过滤条件。

    Args:
        view: 视图标识（active/pending/completed/third_party/all）。

    Returns:
        Optional[Any]: SQLAlchemy 过滤条件；all 返回 None。
    """
    if view in SHEET_OF_VIEW:
        return Case.source_sheet == SHEET_OF_VIEW[view]
    if view == 'active':
        # 主表的定稿写法：导入时写入「主表」，手工新建可能为空
        return or_(Case.source_sheet.is_(None), Case.source_sheet == '', Case.source_sheet == '主表')
    return None


def _check_view(view: str) -> str:
    """校验视图参数合法性。

    Args:
        view: 视图标识。

    Returns:
        str: 合法视图标识。

    Raises:
        HTTPException: 未知视图返回 400。
    """
    key = (view or 'active').strip()
    if key not in LEDGER_VIEWS:
        raise HTTPException(status_code=400, detail=f"未知视图：{view}（可选：{'/'.join(LEDGER_VIEWS)}）")
    return key


def _default_order_by() -> tuple[Any, ...]:
    """台账列表默认排序：立案提交日期有值的记录优先，其次按更新时间、主键倒序。

    立案提交日期在库中是 String 且格式混排（2026.09.02 / 2026.4.1 / 空），
    因此只用 IS NULL 或 TRIM 判空做「是否有值」的排序权重，不直接按字符串当日期排序；
    末尾追加 id DESC 兜底，保证分页结果稳定不重复。

    Returns:
        tuple[Any, ...]: 可直接展开传给 ``order_by`` 的排序表达式元组。
    """
    # 有值（TRIM 后非空）记 1，空值记 0，降序即「有值在前」
    has_filing_date = sa_case(
        (or_(Case.filing_submit_date.is_(None), func.trim(Case.filing_submit_date) == ''), 0),
        else_=1,
    )
    return (has_filing_date.desc(), Case.updated_at.desc(), Case.id.desc())


def _base_query(db: Session, user: Optional[User], view: str, keyword: Optional[str],
                owner: Optional[str]):
    """构建台账基础查询（联表客户名称 + 视图 + 关键词 + 负责人 + 数据范围）。

    Args:
        db: 数据库会话。
        user: 当前登录用户。
        view: 视图标识。
        keyword: 关键词（匹配客户名 / 案号 / 法院）。
        owner: 人员姓名（匹配业务人员 / 管户经理 / 法务专员任一）。

    Returns:
        Any: SQLAlchemy Query，元素为 (Case, customer_name)。
    """
    query = (db.query(Case, Customer.name.label('customer_name'))
             .outerjoin(Customer, Customer.id == Case.customer_id)
             .filter(Case.is_deleted == 0))
    condition = _view_condition(view)
    if condition is not None:
        query = query.filter(condition)
    scope = _scope_condition(db, user)
    if scope is not None:
        query = query.filter(scope)
    if keyword:
        like = f"%{keyword.strip()}%"
        query = query.filter(or_(Customer.name.like(like), Case.customer_name.like(like),
                                 Case.case_no.like(like), Case.court.like(like)))
    if owner:
        like = f"%{owner.strip()}%"
        query = query.filter(or_(Case.sales_person.like(like), Case.account_manager.like(like),
                                 Case.legal_specialist.like(like)))
    return query


def _collect_rows(db: Session, user: Optional[User], view: str, keyword: Optional[str],
                  owner: Optional[str], date_field: str,
                  start_date: Optional[date], end_date: Optional[date]) -> list[tuple[Case, Optional[str]]]:
    """取回满足全部筛选条件的台账行（日期按解析后的真实日期做闭区间过滤）。

    日期字段在库中是 String 且格式混排（2026.4.1 / 2026-04-01 / 2026/4/1 / 2026年4月1日），
    因此先用「年份包含」做 SQL 粗筛（仅剪切数据量，保证是超集），再按解析结果精确过滤，
    避免格式差异导致漏数据。

    Args:
        db: 数据库会话。
        user: 当前登录用户。
        view: 视图标识。
        keyword: 关键词。
        owner: 人员姓名。
        date_field: 日期字段名（DATE_FIELDS 之一）。
        start_date: 起始日期（含）。
        end_date: 截止日期（含）。

    Returns:
        list[tuple[Case, Optional[str]]]: (案件对象, 客户名称) 列表，按台账默认排序。
    """
    query = _base_query(db, user, view, keyword, owner)
    if start_date or end_date:
        col = getattr(Case, date_field)
        if start_date and end_date and 0 <= (end_date.year - start_date.year) <= MAX_PREFILTER_YEARS:
            years = range(start_date.year, end_date.year + 1)
            query = query.filter(or_(*[col.like(f"%{year}%") for year in years]))
    rows = query.order_by(*_default_order_by()).all()
    if not (start_date or end_date):
        return rows
    result: list[tuple[Case, Optional[str]]] = []
    for case, customer_name in rows:
        parsed = _parse_date_value(getattr(case, date_field, None))
        if parsed is None:
            continue
        if start_date and parsed < start_date:
            continue
        if end_date and parsed > end_date:
            continue
        result.append((case, customer_name))
    return result


def _count_rows(db: Session, user: Optional[User], view: str, keyword: Optional[str],
                owner: Optional[str], date_field: str,
                start_date: Optional[date], end_date: Optional[date]) -> int:
    """统计满足全部筛选条件的台账行数（导出前的行数上限校验用，不生成文件）。

    无日期筛选时直接走 SQL ``count()``，不取回明细行；有日期筛选时因库中日期为混排
    字符串、需按解析后的真实日期精确过滤，故与 ``_collect_rows`` 同口径计数，
    保证提示中的「当前匹配 N 行」与最终导出结果完全一致。

    Args:
        db: 数据库会话。
        user: 当前登录用户（为 None 时不限制数据范围）。
        view: 视图标识。
        keyword: 关键词。
        owner: 人员姓名。
        date_field: 日期字段名（DATE_FIELDS 之一）。
        start_date: 起始日期（含）。
        end_date: 截止日期（含）。

    Returns:
        int: 匹配的行数。
    """
    if start_date or end_date:
        return len(_collect_rows(db, user, view, keyword, owner, date_field,
                                 start_date, end_date))
    return int(_base_query(db, user, view, keyword, owner).count() or 0)


def _ledger_item(case: Case, customer_name: Optional[str]) -> dict:
    """把案件对象转换为台账行（结构与列表 items 单项一致）。

    Args:
        case: 案件对象。
        customer_name: 联表得到的客户名称。

    Returns:
        dict: 台账行字典。
    """
    item: dict[str, Any] = {
        'id': case.id,
        'customer_id': case.customer_id,
        'customer_name': customer_name or case.customer_name or '',
    }
    for field in LEDGER_FIELDS:
        item[field] = getattr(case, field, None) or ''
    # 法院电话在 PUT 白名单内但不在 LEDGER_FIELDS，必须显式返回，否则编辑弹窗永远为空
    item['court_phone'] = getattr(case, 'court_phone', None) or ''
    item['repaid_amount'] = float(case.repaid_amount) if case.repaid_amount is not None else 0
    item['source_sheet'] = case.source_sheet or ''
    item['updated_at'] = case.updated_at.isoformat() if case.updated_at else ''
    return item


def _customer_name_of(db: Session, customer_id: Optional[int]) -> Optional[str]:
    """按客户 ID 取客户名称（供单行返回使用）。

    Args:
        db: 数据库会话。
        customer_id: 客户 ID。

    Returns:
        Optional[str]: 客户名称；不存在返回 None。
    """
    if not customer_id:
        return None
    return db.query(Customer.name).filter(Customer.id == customer_id).scalar()


def _view_stats(db: Session, user: Optional[User]) -> dict[str, int]:
    """统计各视图总数（只受数据范围限制，不受 view/keyword 等筛选影响，供前端 Tab 徽标）。

    Args:
        db: 数据库会话。
        user: 当前登录用户。

    Returns:
        dict[str, int]: 视图标识到总数的映射。
    """
    stats: dict[str, int] = {}
    scope = _scope_condition(db, user)
    for view in LEDGER_VIEWS:
        query = db.query(func.count(Case.id)).filter(Case.is_deleted == 0)
        if scope is not None:
            query = query.filter(scope)
        condition = _view_condition(view)
        if condition is not None:
            query = query.filter(condition)
        stats[view] = int(query.scalar() or 0)
    return stats


@router.get("", response_model=dict)
def list_ledger(
    view: str = Query('active', description="视图：active/pending/completed/third_party/all"),
    keyword: Optional[str] = Query(None, description="模糊匹配客户名/案号/法院"),
    owner: Optional[str] = Query(None, description="业务人员/管户经理/法务专员"),
    date_field: str = Query('filing_submit_date', description="日期筛选字段"),
    start_date: Optional[str] = Query(None, description="起始日期 YYYY-MM-DD（含）"),
    end_date: Optional[str] = Query(None, description="截止日期 YYYY-MM-DD（含）"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_active_uid),
):
    """办案台账列表（分页 + 5 个视图 + 各视图总数）。

    Args:
        view: 视图标识。
        keyword: 关键词。
        owner: 人员姓名。
        date_field: 日期筛选字段（filing_submit_date/filing_pass_date/hearing_date/judgment_date）。
        start_date: 起始日期（含）。
        end_date: 截止日期（含）。
        page: 页码。
        page_size: 每页数量。
        db: 数据库会话。
        current_user_id: 当前用户 ID。

    Returns:
        dict: 统一响应结构，data 含 total/items/stats。
    """
    view_key = _check_view(view)
    if date_field not in DATE_FIELDS:
        raise HTTPException(status_code=400, detail=f"不支持的日期字段：{date_field}")
    start_d = _parse_query_date(start_date, 'start_date')
    end_d = _parse_query_date(end_date, 'end_date')
    if start_d and end_d and start_d > end_d:
        raise HTTPException(status_code=400, detail="start_date 不能晚于 end_date")

    me = db.query(User).filter(User.id == current_user_id).first()
    offset = (page - 1) * page_size
    if start_d or end_d:
        rows = _collect_rows(db, me, view_key, keyword, owner, date_field, start_d, end_d)
        total = len(rows)
        page_rows = rows[offset:offset + page_size]
    else:
        query = _base_query(db, me, view_key, keyword, owner)
        total = query.count()
        page_rows = (query.order_by(*_default_order_by())
                     .offset(offset).limit(page_size).all())

    return {
        "code": 200, "message": "查询成功",
        "data": {
            "total": total,
            "items": [_ledger_item(case, name) for case, name in page_rows],
            "stats": _view_stats(db, me),
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/export")
def export_ledger(
    view: str = Query('active', description="视图：active/pending/completed/third_party/all"),
    keyword: Optional[str] = Query(None, description="模糊匹配客户名/案号/法院"),
    owner: Optional[str] = Query(None, description="业务人员/管户经理/法务专员"),
    date_field: str = Query('filing_submit_date', description="日期筛选字段"),
    start_date: Optional[str] = Query(None, description="起始日期 YYYY-MM-DD（含）"),
    end_date: Optional[str] = Query(None, description="截止日期 YYYY-MM-DD（含）"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_active_uid),
):
    """导出办案台账（xlsx，沿用列表的视图/筛选/数据范围）。

    Args:
        view: 视图标识。
        keyword: 关键词。
        owner: 人员姓名。
        date_field: 日期筛选字段。
        start_date: 起始日期（含）。
        end_date: 截止日期（含）。
        db: 数据库会话。
        current_user_id: 当前用户 ID。

    Returns:
        StreamingResponse: xlsx 文件流，文件名「办案台账_YYYYMMDD.xlsx」。

    Raises:
        HTTPException: 视图/日期字段/日期格式非法返回 400；匹配行数超过
            ``EXPORT_ROW_LIMIT`` 返回 400 并提示缩小筛选范围。
    """
    view_key = _check_view(view)
    if date_field not in DATE_FIELDS:
        raise HTTPException(status_code=400, detail=f"不支持的日期字段：{date_field}")
    start_d = _parse_query_date(start_date, 'start_date')
    end_d = _parse_query_date(end_date, 'end_date')
    if start_d and end_d and start_d > end_d:
        raise HTTPException(status_code=400, detail="start_date 不能晚于 end_date")

    me = db.query(User).filter(User.id == current_user_id).first()
    total = _count_rows(db, me, view_key, keyword, owner, date_field, start_d, end_d)
    if total > EXPORT_ROW_LIMIT:
        logger.warning("台账导出超过行数上限：total=%s limit=%s operator=%s",
                       total, EXPORT_ROW_LIMIT, current_user_id)
        raise HTTPException(
            status_code=400,
            detail=(f"导出数据量超过 {EXPORT_ROW_LIMIT} 行，请缩小筛选范围"
                    f"（如按日期段或承办人）后重试，当前匹配 {total} 行"),
        )
    rows = _collect_rows(db, me, view_key, keyword, owner, date_field, start_d, end_d)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '办案台账'
    headers = [label for _code, label in EXPORT_COLUMNS]
    sheet.append(headers)
    header_fill = PatternFill('solid', fgColor='EEF3FB')
    for index in range(1, len(headers) + 1):
        cell = sheet.cell(row=1, column=index)
        cell.font = Font(bold=True, color='1F2D3D')
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')
    widths = [len(str(header)) * 2 + 2 for header in headers]
    for case, customer_name in rows:
        item = _ledger_item(case, customer_name)
        values = []
        for code, _label in EXPORT_COLUMNS:
            value = item.get(code)
            values.append('' if value is None else value)
        sheet.append(values)
        for index, value in enumerate(values):
            width = min(60, max(8, len(str(value)) * 2 + 2))
            if width > widths[index]:
                widths[index] = width
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = 'A2'

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    filename = f"办案台账_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        buffer,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.put("/{case_id}", response_model=dict)
def update_ledger_row(
    case_id: int,
    body: dict = Body(default={}),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_active_uid),
):
    """更新办案台账行（严格白名单字段；白名单外字段忽略）。

    Args:
        case_id: 案件 ID。
        body: 待更新字段字典。
        db: 数据库会话。
        current_user_id: 当前用户 ID。

    Returns:
        dict: 更新后的台账行（结构与列表 items 单项一致）。

    Raises:
        HTTPException: 案件不存在返回 404；越权返回 403；累计回款非数字返回 400。
    """
    case = db.query(Case).filter(Case.id == case_id, Case.is_deleted == 0).first()
    if not case:
        raise HTTPException(status_code=404, detail="案件不存在")
    check_scope_by_uid(db, current_user_id, 'case', case, '案件')

    payload = body if isinstance(body, dict) else {}
    target_keys = [key for key in payload.keys() if key in WRITABLE_FIELDS]
    before_snap = {key: getattr(case, key, None) for key in target_keys}
    changed: list[str] = []
    for key in target_keys:
        value = payload.get(key)
        if key == 'repaid_amount':
            if value is None or (isinstance(value, str) and not value.strip()):
                value = None
            else:
                try:
                    value = Decimal(str(value).strip())
                except (InvalidOperation, ValueError):
                    raise HTTPException(status_code=400,
                                        detail=f"累计回款必须是数字，收到：{payload.get(key)}")
        elif key in date_normalize.DATE_FIELDS:
            # 日期字段落库前统一规范（2026.3.15 → 2026-03-15），无法识别的原样保留
            value = date_normalize.normalize_date_str(None if value is None else str(value))
        elif value is None:
            value = ''
        setattr(case, key, value)
        changed.append(key)

    case.updated_by = current_user_id
    # 显式刷新版本时间，保证台账更新后 updated_at 一定前进
    case.updated_at = datetime.now()
    after_snap = {key: getattr(case, key, None) for key in target_keys}
    summary = '办案台账修改案件 #%s（%s）字段：%s' % (
        case_id, case.customer_name or '', ','.join(changed))
    log_change(db, current_user_id, 'cases', 'UPDATE', summary,
               before=before_snap, after=after_snap, labels=LEDGER_LABELS)
    db.commit()
    db.refresh(case)
    return {"code": 200, "message": "更新成功",
            "data": _ledger_item(case, _customer_name_of(db, case.customer_id))}


@router.delete("/{case_id}", response_model=dict)
def discard_ledger_row(
    case_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_active_uid),
):
    """作废办案台账行（软删除：只置 is_deleted=1，保留数据与审计可追溯）。

    权限沿用路由级 ``perm_guard("case")``（DELETE 属写操作，需 ``case:write``）；
    数据范围与列表口径一致，越权返回 403；已作废或不存在统一返回 404。

    Args:
        case_id: 案件 ID。
        db: 数据库会话。
        current_user_id: 当前用户 ID。

    Returns:
        dict: 统一响应结构，成功为 ``{"code": 200, "message": "已作废"}``。

    Raises:
        HTTPException: 案件不存在或已作废返回 404；不在数据范围内返回 403。
    """
    case = db.query(Case).filter(Case.id == case_id, Case.is_deleted == 0).first()
    if not case:
        raise HTTPException(status_code=404, detail="案件不存在或已作废")
    check_scope_by_uid(db, current_user_id, 'case', case, '案件')

    labels = dict(LEDGER_LABELS)
    labels.update({'customer_name': '客户名称', 'is_deleted': '是否作废'})
    before_snap = {
        'customer_name': case.customer_name,
        'case_no': case.case_no,
        'court': case.court,
        'is_deleted': case.is_deleted,
    }
    case.is_deleted = 1
    case.updated_by = current_user_id
    case.updated_at = datetime.now()
    after_snap = dict(before_snap, is_deleted=1)
    log_change(db, current_user_id, 'cases', 'DELETE',
               f"作废办案台账记录：{case.customer_name}（案件ID {case.id}）",
               before=before_snap, after=after_snap, labels=labels)
    db.commit()
    logger.info("办案台账行已作废：case_id=%s operator=%s", case_id, current_user_id)
    return {"code": 200, "message": "已作废"}


@router.post("/from-customer/{customer_id}", response_model=dict)
def create_ledger_from_customer(
    customer_id: int,
    body: dict = Body(default={}),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_active_uid),
):
    """按成交客户生成一条办案台账记录（前端手动生成按钮兜底）。

    Args:
        customer_id: 客户 ID。
        body: 可选参数，支持 service_id（指定服务单）。
        db: 数据库会话。
        current_user_id: 当前用户 ID。

    Returns:
        dict: 新建台账行。

    Raises:
        HTTPException: 客户不存在 404；越权 403；非成交客户 400；已存在台账 409。
    """
    customer = db.query(Customer).filter(Customer.id == customer_id,
                                         Customer.is_deleted == 0).first()
    if not customer:
        raise HTTPException(status_code=404, detail="客户不存在")
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    if customer.status != 'deal':
        raise HTTPException(status_code=400, detail="仅成交客户可生成台账")

    service_id = (body or {}).get('service_id') if isinstance(body, dict) else None
    if service_id:
        service = db.query(Service).filter(Service.id == int(service_id),
                                           Service.is_deleted == 0).first()
        if not service or service.customer_id != customer.id:
            raise HTTPException(status_code=400, detail="指定的服务单不存在或不属于该客户")
        service_id = int(service_id)
    else:
        service = (db.query(Service)
                   .filter(Service.customer_id == customer.id, Service.type == 'legal',
                           Service.is_deleted == 0)
                   .order_by(Service.id.desc()).first())
        service_id = service.id if service else None

    existing = (db.query(Case).filter(Case.customer_id == customer.id, Case.is_deleted == 0)
                .order_by(Case.id).first())
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"该客户已存在台账记录（case_id={existing.id}），请勿重复创建",
        )

    case = Case(customer_id=customer.id, customer_name=customer.name,
                service_id=service_id, source_sheet='主表',
                created_by=current_user_id)
    db.add(case)
    db.flush()
    log_change(db, current_user_id, 'cases', 'CREATE',
               f"按成交客户生成办案台账：{customer.name}（客户ID {customer.id}，案件ID {case.id}）")
    db.commit()
    db.refresh(case)
    return {"code": 200, "message": "生成成功",
            "data": _ledger_item(case, customer.name)}


def auto_create_case_on_deal(db: Session, customer: Optional[Customer],
                             operator_id: Optional[int]) -> Optional[Case]:
    """客户状态变为成交时自动生成台账记录（无法律类服务单则只记审计，不建案）。

    调用方需保证该方法运行在独立 savepoint（``db.begin_nested()``）内，
    以便本方法失败时只回滚该子操作而不影响客户更新的主事务。

    Args:
        db: 数据库会话（由调用方提交事务）。
        customer: 状态已更新为成交的客户对象。
        operator_id: 操作人用户 ID。

    Returns:
        Optional[Case]: 新建的案件对象；已存在案件或没有法律类服务单时返回 None。
    """
    if customer is None:
        return None
    exists = (db.query(Case.id)
              .filter(Case.customer_id == customer.id, Case.is_deleted == 0).first())
    if exists:
        # 已有台账记录：重复保存不重复建案
        return None
    service = (db.query(Service)
               .filter(Service.customer_id == customer.id, Service.type == 'legal',
                       Service.is_deleted == 0)
               .order_by(Service.id.desc()).first())
    if not service:
        logger.info("客户成交但无法律类服务单，未自动生成台账：customer_id=%s", customer.id)
        log_change(db, operator_id, 'cases', 'UPDATE',
                   f"客户成交自动生成台账跳过：{customer.name}（客户ID {customer.id}）"
                   f"暂无法律类服务单，可手动生成台账记录")
        return None
    case = Case(customer_id=customer.id, customer_name=customer.name,
                service_id=service.id, source_sheet='主表',
                created_by=operator_id)
    db.add(case)
    db.flush()
    log_change(db, operator_id, 'cases', 'CREATE',
               f"客户成交自动生成台账记录：{customer.name}（客户ID {customer.id}，"
               f"案件ID {case.id}，服务单 {service.service_no}）")
    return case
