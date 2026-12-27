"""
跟进任务与日历路由

设计说明：
- 直接复用现有 reminders 表中的跟进提醒记录（reminder_type 为 follow / customer_follow），
  与销售写跟进时自动生成的下次跟进提醒完全同源，不另建重复任务表。
- 新建 / 完成 / 取消 / 改期任务后，同步刷新 Customer.next_follow_at 为该客户最早的待办任务时间，
  保证客户列表「下次跟进」列与任务日历保持一致。
"""
from datetime import datetime, date, time, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.customer import Customer
from app.models.customer_ext import Reminder
from app.models.user import User
from app.api.common import (
    ok, d, get_me, add_reminder, parse_dt, parse_date, scope_user_ids, check_scope_by_uid,
)

router = APIRouter()

FOLLOW_TASK_TYPES = ('follow', 'customer_follow')


def _task_base_query(db: Session, me: User):
    """跟进任务基础查询（关联未删除客户，并按当前用户数据范围过滤）。

    Args:
        db: 数据库会话。
        me: 当前登录用户。

    Returns:
        Query: 以 Reminder 为主的联表查询对象。
    """
    q = db.query(Reminder).join(Customer, Customer.id == Reminder.customer_id).filter(
        Reminder.is_deleted == 0,
        Reminder.reminder_type.in_(FOLLOW_TASK_TYPES),
        Customer.is_deleted == 0,
    )
    ids = scope_user_ids(db, me)
    if ids is not None:
        q = q.filter(or_(Customer.owner_id.in_(ids), Reminder.owner_id.in_(ids)))
    return q


def _apply_task_filters(
    q,
    status_filter: str = 'pending',
    keyword: Optional[str] = None,
    owner_id: Optional[int] = None,
    day_str: Optional[str] = None,
):
    """按状态、关键词、执行人、指定日期筛选跟进任务查询。"""
    now = datetime.now()
    today_start = datetime.combine(now.date(), time.min)
    tomorrow_start = today_start + timedelta(days=1)

    sf = (status_filter or 'pending').strip()
    if sf == 'pending':
        q = q.filter(Reminder.status == 'pending')
    elif sf == 'done':
        q = q.filter(Reminder.status == 'done')
    elif sf == 'overdue':
        q = q.filter(Reminder.status == 'pending', Reminder.remind_at < today_start)
    elif sf == 'today':
        q = q.filter(
            Reminder.status == 'pending',
            Reminder.remind_at >= today_start,
            Reminder.remind_at < tomorrow_start,
        )
    elif sf == 'active':
        q = q.filter(Reminder.status.in_(['pending', 'done']))
    elif sf in ('cancelled',):
        q = q.filter(Reminder.status == 'cancelled')
    # sf == 'all' 不过滤状态

    if keyword and keyword.strip():
        kw = keyword.strip()
        q = q.filter(or_(
            Customer.name.contains(kw),
            Reminder.title.contains(kw),
            Reminder.content.contains(kw),
        ))
    if owner_id:
        q = q.filter(Reminder.owner_id == owner_id)
    if day_str:
        d0 = parse_date(day_str)
        if d0:
            q = q.filter(
                Reminder.remind_at >= datetime.combine(d0, time.min),
                Reminder.remind_at < datetime.combine(d0 + timedelta(days=1), time.min),
            )
    return q


def _task_stats(db: Session, base_q) -> dict:
    """计算顶部 4 个摘要指标：今日待办、逾期、本周待办、本月完成率。"""
    today = datetime.now().date()
    today_start = datetime.combine(today, time.min)
    tomorrow_start = today_start + timedelta(days=1)
    week_start = today_start - timedelta(days=today.weekday())
    next_week_start = week_start + timedelta(days=7)
    month_start = datetime(today.year, today.month, 1)
    next_month_start = (
        datetime(today.year + 1, 1, 1) if today.month == 12
        else datetime(today.year, today.month + 1, 1)
    )

    today_pending = base_q.filter(
        Reminder.status == 'pending',
        Reminder.remind_at >= today_start,
        Reminder.remind_at < tomorrow_start,
    ).count()
    overdue = base_q.filter(
        Reminder.status == 'pending',
        Reminder.remind_at < today_start,
    ).count()
    week_pending = base_q.filter(
        Reminder.status == 'pending',
        Reminder.remind_at >= week_start,
        Reminder.remind_at < next_week_start,
    ).count()
    m_q = base_q.filter(
        Reminder.status.in_(['pending', 'done']),
        Reminder.remind_at >= month_start,
        Reminder.remind_at < next_month_start,
    )
    month_total = m_q.count()
    month_done = m_q.filter(Reminder.status == 'done').count()
    return {
        'today_pending': today_pending,
        'overdue': overdue,
        'week_pending': week_pending,
        'month_total': month_total,
        'month_done': month_done,
        'month_completion_rate': round(month_done * 100.0 / month_total, 1) if month_total else None,
    }


def _serialize_tasks(db: Session, rows: list[Reminder]) -> list[dict]:
    """批量补充客户与负责人名称，组装任务返回项。"""
    if not rows:
        return []
    cust_ids = {r.customer_id for r in rows if r.customer_id}
    cust_map = {}
    if cust_ids:
        cust_map = {
            c.id: c
            for c in db.query(Customer).filter(Customer.id.in_(cust_ids)).all()
        }
    user_ids = {r.owner_id for r in rows if r.owner_id}
    user_map = {}
    if user_ids:
        user_map = {
            u.id: (u.real_name or u.username)
            for u in db.query(User).filter(User.id.in_(user_ids)).all()
        }
    now = datetime.now()
    today = now.date()
    today_start = datetime.combine(today, time.min)
    tomorrow_start = today_start + timedelta(days=1)

    items = []
    for r in rows:
        c = cust_map.get(r.customer_id)
        if r.status == 'done':
            display = 'done'
        elif r.status == 'cancelled':
            display = 'cancelled'
        elif r.remind_at and r.remind_at < today_start:
            display = 'overdue'
        elif r.remind_at and r.remind_at < tomorrow_start:
            display = 'today'
        else:
            display = 'pending'
        items.append({
            'id': r.id,
            'customer_id': r.customer_id,
            'customer_name': c.name if c else None,
            'customer_no': c.customer_no if c else None,
            'customer_status': c.status if c else None,
            'title': r.title,
            'content': r.content,
            'owner_id': r.owner_id,
            'owner_name': user_map.get(r.owner_id),
            'remind_at': r.remind_at.strftime('%Y-%m-%d %H:%M:%S') if r.remind_at else None,
            'status': r.status,
            'display_status': display,
            'is_overdue': display == 'overdue',
            'done_at': d(r.done_at),
            'created_at': d(r.created_at),
        })
    return items


def _sync_customer_next_follow(db: Session, customer_id: int) -> Optional[datetime]:
    """将客户的下次跟进时间同步为最早的待办跟进任务时间（无待办则为空）。"""
    db.flush()
    next_dt = db.query(func.min(Reminder.remind_at)).filter(
        Reminder.customer_id == customer_id,
        Reminder.reminder_type.in_(FOLLOW_TASK_TYPES),
        Reminder.status == 'pending',
        Reminder.is_deleted == 0,
    ).scalar()
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if customer:
        customer.next_follow_at = next_dt
        customer.updated_at = datetime.now()
    return next_dt


def _get_scoped_task(db: Session, me: User, task_id: int) -> Reminder:
    """按 ID 获取跟进任务并校验数据范围。"""
    r = db.query(Reminder).filter(
        Reminder.id == task_id,
        Reminder.is_deleted == 0,
        Reminder.reminder_type.in_(FOLLOW_TASK_TYPES),
    ).first()
    if not r:
        raise HTTPException(404, '跟进任务不存在')
    customer = db.query(Customer).filter(Customer.id == r.customer_id).first()
    if customer:
        check_scope_by_uid(db, me.id, 'customer', customer, '客户')
    elif r.owner_id and scope_user_ids(db, me) is not None and r.owner_id not in scope_user_ids(db, me):
        raise HTTPException(403, '无权访问该跟进任务')
    return r


@router.get('/calendar', response_model=dict)
async def get_follow_calendar(
    year: int = Query(..., ge=2000, le=2100, description='年份'),
    month: int = Query(..., ge=1, le=12, description='月份'),
    keyword: Optional[str] = Query(None, description='客户/任务关键词'),
    status_filter: str = Query('active', alias='status', description='状态筛选：active/pending/done/overdue/all'),
    owner_id: Optional[int] = Query(None, description='执行人 ID'),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """获取指定月份每日跟进任务分布，供日历角标渲染。"""
    m_start = datetime(year, month, 1)
    m_end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    q = _task_base_query(db, me).filter(
        Reminder.remind_at >= m_start,
        Reminder.remind_at < m_end,
    )
    q = _apply_task_filters(q, status_filter, keyword, owner_id)
    rows = q.with_entities(Reminder.remind_at, Reminder.status).all()

    now = datetime.now()
    today_start = datetime.combine(now.date(), time.min)
    days: dict[str, dict[str, int]] = {}
    for remind_dt, st in rows:
        if not remind_dt:
            continue
        key = remind_dt.strftime('%Y-%m-%d')
        bucket = days.setdefault(key, {'total': 0, 'pending': 0, 'overdue': 0, 'done': 0})
        bucket['total'] += 1
        if st == 'done':
            bucket['done'] += 1
        elif st == 'pending':
            bucket['pending'] += 1
            if remind_dt < today_start:
                bucket['overdue'] += 1
    return ok({'month': f'{year:04d}-{month:02d}', 'days': days})


@router.get('', response_model=dict)
async def list_follow_tasks(
    status_filter: str = Query('pending', alias='status', description='状态：pending/done/overdue/today/active/all/cancelled'),
    keyword: Optional[str] = Query(None, description='客户/任务关键词'),
    owner_id: Optional[int] = Query(None, description='执行人 ID'),
    day: Optional[str] = Query(None, description='指定日期 YYYY-MM-DD（选中某天查看明细）'),
    date_from: Optional[str] = Query(None, description='日期范围起 YYYY-MM-DD'),
    date_to: Optional[str] = Query(None, description='日期范围止 YYYY-MM-DD'),
    page: int = Query(1, ge=1, description='页码'),
    page_size: int = Query(50, ge=1, le=1000, description='每页条数'),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """分页查询跟进任务列表，并附带全局摘要统计（不受当前 status 筛选影响）。"""
    base_q = _task_base_query(db, me)
    stats = _task_stats(db, base_q)
    q = _apply_task_filters(base_q, status_filter, keyword, owner_id, day)
    df = parse_date(date_from) if date_from else None
    dt_end = parse_date(date_to) if date_to else None
    if df:
        q = q.filter(Reminder.remind_at >= datetime.combine(df, time.min))
    if dt_end:
        q = q.filter(Reminder.remind_at < datetime.combine(dt_end + timedelta(days=1), time.min))

    total = q.count()
    rows = q.order_by(
        Reminder.status.desc() if status_filter in ('done', 'all') else Reminder.status.asc(),
        Reminder.remind_at.asc(),
        Reminder.id.desc(),
    ).offset((page - 1) * page_size).limit(page_size).all()

    return ok({
        'items': _serialize_tasks(db, rows),
        'total': total,
        'page': page,
        'page_size': page_size,
        'stats': stats,
    })


@router.post('', response_model=dict)
async def create_follow_task(
    data: dict = Body(...),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """新建跟进任务（不生成跟进记录，仅生成计划提醒并同步客户下次跟进时间）。"""
    customer_id = data.get('customer_id')
    if not customer_id:
        raise HTTPException(400, '请选择客户')
    customer = db.query(Customer).filter(
        Customer.id == customer_id, Customer.is_deleted == 0,
    ).first()
    if not customer:
        raise HTTPException(404, '客户不存在')
    check_scope_by_uid(db, me.id, 'customer', customer, '客户')

    content = str(data.get('content') or '').strip()
    if not content:
        raise HTTPException(400, '请填写跟进事项')
    remind_dt = parse_dt(data.get('remind_at'))
    if not remind_dt:
        raise HTTPException(400, '请选择计划跟进时间')

    owner_id = data.get('owner_id') or customer.owner_id or me.id
    r = add_reminder(
        db, owner_id, 'follow', f"跟进任务：{customer.name}", remind_dt,
        biz_type='customer', biz_id=customer.id, customer_id=customer.id,
        content=content[:500],
    )
    _sync_customer_next_follow(db, customer.id)
    db.commit()
    db.refresh(r)
    return ok({'id': r.id}, '跟进任务已创建')


@router.put('/{task_id}/complete', response_model=dict)
async def complete_follow_task(
    task_id: int,
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """将指定跟进任务标记为已完成，并同步客户下次跟进时间。"""
    r = _get_scoped_task(db, me, task_id)
    now = datetime.now()
    if r.status != 'done':
        r.status = 'done'
        r.done_at = now
        r.done_by = me.id
        r.updated_at = now
        _sync_customer_next_follow(db, r.customer_id)
        db.commit()
    return ok({'id': r.id}, '任务已完成')


@router.put('/{task_id}/cancel', response_model=dict)
async def cancel_follow_task(
    task_id: int,
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """取消指定待办跟进任务（保留记录供追溯），并同步客户下次跟进时间。"""
    r = _get_scoped_task(db, me, task_id)
    if r.status == 'pending':
        r.status = 'cancelled'
        r.done_at = datetime.now()
        r.done_by = me.id
        _sync_customer_next_follow(db, r.customer_id)
        db.commit()
    return ok({'id': r.id}, '任务已取消')


@router.put('/{task_id}', response_model=dict)
async def update_follow_task(
    task_id: int,
    data: dict = Body(...),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """修改跟进任务的计划时间与事项内容（改期），仅限未完成任务。"""
    r = _get_scoped_task(db, me, task_id)
    if r.status != 'pending':
        raise HTTPException(400, '仅待完成任务支持改期或修改')
    if 'remind_at' in data:
        dt = parse_dt(data.get('remind_at'))
        if not dt:
            raise HTTPException(400, '计划跟进时间格式不正确')
        r.remind_at = dt
    if 'content' in data:
        content = str(data.get('content') or '').strip()
        if not content:
            raise HTTPException(400, '跟进事项不能为空')
        r.content = content[:500]
    r.updated_at = datetime.now()
    _sync_customer_next_follow(db, r.customer_id)
    db.commit()
    return ok({'id': r.id}, '任务已更新')
