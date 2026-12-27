"""
报表统计路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_
from typing import Optional, List
from datetime import datetime, date, time, timedelta

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.customer import Customer
from app.models.service import Service
from app.models.opportunity import SalesOpportunity, Contract
from app.models.case import Case
from app.models.user import User
from app.models.follow_record import FollowRecord
from app.models.payment import Payment
from app.models.customer_ext import Approval
from app.models.basedata import Department
from app.api.common import apply_data_scope, scope_user_ids, d

router = APIRouter()


from app.api.common import get_active_uid as get_current_user_id


def _filter_created_at_range(query, model, start_date: Optional[date], end_date: Optional[date]):
    """按 created_at 闭区间过滤（含 end_date 当天全天；不传参时不过滤）。

    Args:
        query: SQLAlchemy 查询对象。
        model: 业务模型类（需具备 created_at 字段）。
        start_date: 开始日期（含）。
        end_date: 结束日期（含当天 00:00:00 至次日 00:00:00 前）。

    Returns:
        过滤后的 SQLAlchemy 查询对象。
    """
    if start_date is not None:
        query = query.filter(model.created_at >= datetime.combine(start_date, time.min))
    if end_date is not None:
        next_day = end_date + timedelta(days=1)
        query = query.filter(model.created_at < datetime.combine(next_day, time.min))
    return query


@router.get("/dashboard", response_model=dict)
async def get_dashboard(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取Dashboard数据（按当前用户数据范围统计）。

    data.statistics 新增字段说明：
        case_ledger_received: 案件台账累计回款（手填台账口径），单位元（float），
            直接汇总 Case.repaid_amount 字段（不改动原始回款字段、不生成收款单）。
            数据范围与案件列表口径一致：全量范围用户统计全部未删除案件，非全量范围用户
            按客户归属（Customer.owner_id）/ 服务归属（Service.owner_id）/ created_by 过滤。

    Args:
        db: 数据库会话。
        current_user_id: 当前登录用户 ID。

    Returns:
        dict: 含 statistics / trends / distribution 的标准响应。
    """
    today = date.today()
    month_start = today.replace(day=1)
    me = db.query(User).filter(User.id == current_user_id).first()

    def cq(q):
        return apply_data_scope(q, Customer, me) if me else q

    def sq(q):
        return apply_data_scope(q, Service, me) if me else q

    def oq(q):
        return apply_data_scope(q, SalesOpportunity, me) if me else q

    # 客户统计
    total_customers = cq(db.query(func.count(Customer.id)).filter(Customer.is_deleted == 0)).scalar()
    new_customers_today = cq(db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        func.date(Customer.created_at) == today
    )).scalar()
    new_customers_month = cq(db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= month_start
    )).scalar()

    # 服务统计
    total_services = sq(db.query(func.count(Service.id)).filter(Service.is_deleted == 0)).scalar()
    processing_services = sq(db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "processing"
    )).scalar()
    completed_services_month = sq(db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "completed",
        Service.updated_at >= month_start
    )).scalar()

    # 销售机会统计
    total_opportunities = oq(db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0
    )).scalar()
    opportunities_amount = oq(db.query(func.sum(SalesOpportunity.expected_amount)).filter(
        SalesOpportunity.is_deleted == 0
    )).scalar() or 0

    closed_amount_month = oq(db.query(func.sum(SalesOpportunity.actual_amount)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_won",
        SalesOpportunity.actual_close_date >= month_start
    )).scalar() or 0

    # 案件台账累计回款（手填台账口径）：与 cases.py 列表 scope 口径一致
    case_received_query = db.query(func.coalesce(func.sum(Case.repaid_amount), 0)).filter(
        Case.is_deleted == 0
    )
    if me:
        scope_ids = scope_user_ids(db, me)
        if scope_ids is not None:
            scope_cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(scope_ids))
            scope_svc_ids = db.query(Service.id).filter(Service.owner_id.in_(scope_ids))
            case_received_query = case_received_query.filter(or_(
                Case.customer_id.in_(scope_cust_ids),
                Case.service_id.in_(scope_svc_ids),
                Case.created_by.in_(scope_ids),
            ))
    case_ledger_received = float(case_received_query.scalar() or 0)

    # 客户等级分布
    customer_levels = cq(db.query(
        Customer.level,
        func.count(Customer.id)
    ).filter(Customer.is_deleted == 0)).group_by(Customer.level).all()

    customer_level_distribution = [
        {"level": level, "count": count} for level, count in customer_levels
    ]

    # 客户状态分布
    customer_statuses = cq(db.query(
        Customer.status,
        func.count(Customer.id)
    ).filter(Customer.is_deleted == 0)).group_by(Customer.status).all()

    customer_status_distribution = [
        {"status": status, "count": count} for status, count in customer_statuses
    ]

    # 最近7天趋势
    trend_data = []
    for i in range(6, -1, -1):
        trend_date = today - timedelta(days=i)
        count = cq(db.query(func.count(Customer.id)).filter(
            Customer.is_deleted == 0,
            func.date(Customer.created_at) == trend_date
        )).scalar()
        trend_data.append({
            "date": trend_date.strftime("%Y-%m-%d"),
            "count": count
        })

    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "statistics": {
                "total_customers": total_customers,
                "new_customers_today": new_customers_today,
                "new_customers_month": new_customers_month,
                "total_services": total_services,
                "processing_services": processing_services,
                "completed_services_month": completed_services_month,
                "total_opportunities": total_opportunities,
                "opportunities_amount": float(opportunities_amount),
                "closed_amount_month": float(closed_amount_month),
                "case_ledger_received": case_ledger_received
            },
            "trends": {
                "customer_trend": trend_data
            },
            "distribution": {
                "customer_level": customer_level_distribution,
                "customer_status": customer_status_distribution
            }
        }
    }


@router.get("/sales-cockpit", response_model=dict)
async def get_sales_cockpit(
    range: str = Query("month", description="时间范围：today/week/month/all"),
    department_id: Optional[int] = Query(None, description="部门ID（按成员所属部门筛选，受数据范围约束）"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
) -> dict:
    """销售驾驶舱聚合数据（KPI、工作清单、近 12 月趋势、真实赢率、团队排行与转化漏斗）。

    Args:
        range: 时间窗口 today（今日零点起）/ week（本周一起）/ month（本月 1 日起）/ all（不限）。
        department_id: 可选部门 ID，筛选后全部 KPI、趋势、漏斗与排行均收敛到该部门成员。
        db: 数据库会话。
        current_user_id: 当前登录用户 ID。

    Returns:
        dict: 驾驶舱完整数据结构，所有查询均按数据范围与未删除口径过滤。
    """
    if range not in ('today', 'week', 'month', 'all'):
        raise HTTPException(status_code=400, detail="range 仅支持 today/week/month/all")

    me = db.query(User).filter(User.id == current_user_id).first()
    if not me:
        raise HTTPException(status_code=401, detail="用户不存在")
    ids = scope_user_ids(db, me)
    dept_id_val = department_id if isinstance(department_id, int) else None

    # 可选部门下拉列表：受当前用户数据范围约束
    dept_query = db.query(Department).filter(Department.status == 1, Department.is_deleted == 0)
    if ids is not None:
        visible_dept_rows = db.query(User.dept_id).filter(
            User.id.in_(ids), User.dept_id.isnot(None), User.is_deleted == 0,
        ).distinct().all()
        visible_dept_ids = [r[0] for r in visible_dept_rows if r[0]]
        dept_query = dept_query.filter(Department.id.in_(visible_dept_ids or [-1]))
    dept_options = [
        {"id": d.id, "name": d.name}
        for d in dept_query.order_by(Department.sort_order.asc(), Department.id.asc()).all()
    ]

    # 指定部门时，将 ids 收敛为「该部门成员 ∩ 原数据范围」，下游各查询自动按新 ids 过滤
    if dept_id_val is not None:
        if dept_id_val not in {d['id'] for d in dept_options}:
            raise HTTPException(status_code=403, detail="无权查看该部门数据")
        dept_user_ids = [
            r[0] for r in db.query(User.id).filter(
                User.dept_id == dept_id_val, User.is_deleted == 0,
            ).all()
        ]
        if ids is None:
            ids = dept_user_ids
        else:
            allowed_uids = set(ids)
            ids = [u for u in dept_user_ids if u in allowed_uids]

    now = datetime.now()
    today = now.date()
    tomorrow_dt = datetime.combine(today + timedelta(days=1), time.min)
    if range == 'today':
        start_dt = datetime.combine(today, time.min)
    elif range == 'week':
        week_day = today - timedelta(days=today.weekday())
        start_dt = datetime.combine(week_day, time.min)
    elif range == 'month':
        start_dt = datetime.combine(today.replace(day=1), time.min)
    else:
        start_dt = None
    start_d = start_dt.date() if start_dt else None

    scoped_cust_q = db.query(Customer.id).filter(Customer.is_deleted == 0)
    if ids is not None:
        scoped_cust_q = scoped_cust_q.filter(Customer.owner_id.in_(ids))

    def customer_base():
        q = db.query(Customer).filter(Customer.is_deleted == 0)
        if ids is not None:
            q = q.filter(Customer.owner_id.in_(ids))
        return q

    def opp_base():
        q = db.query(SalesOpportunity).filter(SalesOpportunity.is_deleted == 0)
        if ids is not None:
            q = q.filter(SalesOpportunity.owner_id.in_(ids))
        return q

    def contract_base():
        q = db.query(Contract).filter(Contract.is_deleted == 0)
        if ids is not None:
            q = q.filter(or_(
                Contract.customer_id.in_(scoped_cust_q),
                Contract.created_by.in_(ids),
            ))
        return q

    def follow_base():
        q = db.query(FollowRecord).filter(FollowRecord.is_deleted == 0)
        if ids is not None:
            q = q.filter(FollowRecord.customer_id.in_(scoped_cust_q))
        return q

    def payment_base():
        q = db.query(Payment).filter(Payment.is_deleted == 0)
        if ids is not None:
            q = q.filter(or_(
                Payment.created_by.in_(ids),
                Payment.customer_id.in_(scoped_cust_q),
            ))
        return q

    # KPI 指标
    nc_q = customer_base()
    no_q = opp_base()
    fc_q = follow_base()
    won_q = opp_base().filter(SalesOpportunity.stage == 'closed_won')
    won_amt_q = contract_base()
    if start_dt is not None:
        nc_q = nc_q.filter(Customer.created_at >= start_dt)
        no_q = no_q.filter(SalesOpportunity.created_at >= start_dt)
        fc_q = fc_q.filter(FollowRecord.created_at >= start_dt)
        won_q = won_q.filter(SalesOpportunity.actual_close_date >= start_d)
        won_amt_q = won_amt_q.filter(Contract.sign_date >= start_d)

    opp_amount_rows = no_q.with_entities(SalesOpportunity.expected_amount).all()
    opportunity_amount = float(sum(float(r[0] or 0) for r in opp_amount_rows))
    won_amount_rows = won_amt_q.with_entities(Contract.amount).all()
    won_amount = float(sum(float(r[0] or 0) for r in won_amount_rows))

    kpis = {
        "new_customers": nc_q.count(),
        "new_opportunities": no_q.count(),
        "opportunity_amount": opportunity_amount,
        "follow_count": fc_q.count(),
        "won_count": won_q.count(),
        "won_amount": won_amount,
    }

    # 工作清单（count 为全部符合条件条数，items 取前 10 条）
    limit_n = 10
    due_q = customer_base().filter(
        Customer.is_in_pool == 0,
        Customer.next_follow_at.isnot(None),
        Customer.next_follow_at < tomorrow_dt,
    )
    due_rows = due_q.order_by(Customer.next_follow_at.asc()).limit(limit_n).all()
    due_items = [{
        "id": c.id, "name": c.name, "contact_name": c.contact_name,
        "contact_phone": c.contact_phone, "next_follow_at": d(c.next_follow_at),
    } for c in due_rows]

    active_q = opp_base().filter(SalesOpportunity.stage.notin_(['closed_won', 'closed_lost']))
    active_count = active_q.count()
    active_rows = active_q.order_by(
        SalesOpportunity.updated_at.desc(), SalesOpportunity.id.desc()
    ).limit(limit_n).all()
    active_cust_ids = {o.customer_id for o in active_rows if o.customer_id}
    active_cust_names = {}
    if active_cust_ids:
        active_cust_names = {
            c.id: c.name for c in db.query(Customer).filter(Customer.id.in_(active_cust_ids)).all()
        }
    active_items = [{
        "id": o.id, "name": o.name, "stage": o.stage,
        "expected_amount": float(o.expected_amount) if o.expected_amount is not None else 0.0,
        "customer_name": active_cust_names.get(o.customer_id),
    } for o in active_rows]

    week_start_dt = now - timedelta(days=7)
    week_new_q = customer_base().filter(Customer.created_at >= week_start_dt)
    week_new_count = week_new_q.count()
    week_new_rows = week_new_q.order_by(Customer.created_at.desc()).limit(limit_n).all()
    week_new_items = [{
        "id": c.id, "name": c.name, "created_at": d(c.created_at),
        "contact_phone": c.contact_phone,
    } for c in week_new_rows]

    appr_q = db.query(Approval).filter(Approval.status == 'pending', Approval.is_deleted == 0)
    if ids is not None:
        appr_q = appr_q.filter(or_(Approval.applicant_id == me.id, Approval.handler_id == me.id))
    appr_count = appr_q.count()
    appr_rows = appr_q.order_by(Approval.created_at.desc()).limit(limit_n).all()
    appr_items = [{
        "id": a.id, "title": a.title,
        "amount": float(a.amount) if a.amount is not None else 0.0,
        "created_at": d(a.created_at),
    } for a in appr_rows]

    worklists = {
        "due_follow": {"count": due_q.count(), "items": due_items},
        "active_opportunities": {"count": active_count, "items": active_items},
        "week_new_customers": {"count": week_new_count, "items": week_new_items},
        "pending_approvals": {"count": appr_count, "items": appr_items},
    }

    # 近 12 个自然月趋势（Python 聚合，缺月补 0）
    month_labels: List[str] = []
    for i in (11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0):
        idx = today.year * 12 + (today.month - 1) - i
        yy, mm0 = divmod(idx, 12)
        month_labels.append(f"{yy:04d}-{mm0 + 1:02d}")
    first_label = month_labels[0]
    trend_start_d = date(int(first_label[:4]), int(first_label[5:]), 1)
    next_idx = today.year * 12 + today.month
    next_y, next_m0 = divmod(next_idx, 12)
    trend_end_d = date(next_y, next_m0 + 1, 1)
    trend_end_dt = datetime.combine(trend_end_d, time.min)

    c_rows = contract_base().with_entities(Contract.sign_date, Contract.amount).filter(
        Contract.sign_date.isnot(None),
        Contract.sign_date >= trend_start_d,
        Contract.sign_date < trend_end_d,
    ).all()
    p_rows = payment_base().with_entities(Payment.payment_date, Payment.amount).filter(
        Payment.payment_date.isnot(None),
        Payment.payment_date >= datetime.combine(trend_start_d, time.min),
        Payment.payment_date < trend_end_dt,
    ).all()

    c_map: dict[str, float] = {label: 0.0 for label in month_labels}
    p_map: dict[str, float] = {label: 0.0 for label in month_labels}
    for sign_d, amt in c_rows:
        if sign_d is not None:
            key = sign_d.strftime('%Y-%m')
            if key in c_map:
                c_map[key] += float(amt or 0)
    for pay_dt, amt in p_rows:
        if pay_dt is not None:
            key = pay_dt.strftime('%Y-%m')
            if key in p_map:
                p_map[key] += float(amt or 0)
    monthly_trend = [{
        "month": label,
        "contract_amount": round(c_map[label], 2),
        "payment_amount": round(p_map[label], 2),
    } for label in month_labels]

    # 漏斗（均基于未删除且在客户数据范围内的去重客户数）
    funnel_customers = customer_base().count()
    with_opp = db.query(func.count(func.distinct(SalesOpportunity.customer_id))).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.customer_id.in_(scoped_cust_q),
    ).scalar() or 0
    with_contract = db.query(func.count(func.distinct(Contract.customer_id))).filter(
        Contract.is_deleted == 0,
        Contract.customer_id.in_(scoped_cust_q),
    ).scalar() or 0
    with_payment = db.query(func.count(func.distinct(Payment.customer_id))).filter(
        Payment.is_deleted == 0,
        Payment.customer_id.in_(scoped_cust_q),
    ).scalar() or 0

    # 真实赢率统计：赢单数 / (赢单数 + 输单数)，按实际关闭日期归入所选时间窗口
    closed_scope = opp_base().filter(SalesOpportunity.stage.in_(['closed_won', 'closed_lost']))
    if start_d is not None:
        closed_scope = closed_scope.filter(SalesOpportunity.actual_close_date >= start_d)
    win_n = closed_scope.filter(SalesOpportunity.stage == 'closed_won').count()
    lost_n = closed_scope.filter(SalesOpportunity.stage == 'closed_lost').count()
    closed_n = win_n + lost_n
    win_rate = round(win_n * 100.0 / closed_n, 1) if closed_n else None
    reason_rows = closed_scope.filter(SalesOpportunity.stage == 'closed_lost').with_entities(
        SalesOpportunity.lost_reason, func.count(SalesOpportunity.id)
    ).group_by(SalesOpportunity.lost_reason).all()
    reason_map: dict[str, int] = {}
    for r_text, r_cnt in reason_rows:
        key = (str(r_text).strip() if r_text else '') or '未填写原因'
        reason_map[key] = reason_map.get(key, 0) + int(r_cnt or 0)
    lost_reasons = [
        {"reason": k, "count": v}
        for k, v in sorted(reason_map.items(), key=lambda kv: -kv[1])[:6]
    ]
    win_stats = {
        "won_count": win_n,
        "lost_count": lost_n,
        "closed_count": closed_n,
        "win_rate": win_rate,
        "lost_reasons": lost_reasons,
    }

    # 团队签约排行：按客户负责人（无则合同创建人）归属签约额，结合新增客户与跟进次数综合展示
    member_q = db.query(User).filter(User.status == 1, User.is_deleted == 0)
    if ids is not None:
        member_q = member_q.filter(User.id.in_(ids))
    members = member_q.all()
    all_dept_map = {
        d.id: d.name
        for d in db.query(Department).filter(Department.is_deleted == 0).all()
    }
    rank_map: dict[int, dict] = {
        u.id: {
            "user_id": u.id,
            "name": u.real_name or u.username,
            "dept_id": u.dept_id,
            "dept_name": all_dept_map.get(u.dept_id, '未分配部门'),
            "sign_amount": 0.0,
            "sign_count": 0,
            "new_customers": 0,
            "follow_count": 0,
        }
        for u in members
    }
    rank_uids = list(rank_map.keys())
    if rank_uids:
        # 1) 签约金额与合同数：归属客户负责人（为空则取创建人）
        ct_q = contract_base().filter(Contract.status != 'draft')
        if hasattr(Contract, 'direction'):
            ct_q = ct_q.filter(Contract.direction == 'sale')
        if start_d is not None:
            ct_q = ct_q.filter(Contract.sign_date >= start_d)
        ct_rows = ct_q.with_entities(Contract.customer_id, Contract.amount, Contract.created_by).all()
        ct_cust_ids = {r[0] for r in ct_rows if r[0]}
        cust_owner_map = {}
        if ct_cust_ids:
            cust_owner_map = dict(
                db.query(Customer.id, Customer.owner_id).filter(Customer.id.in_(ct_cust_ids)).all()
            )
        for cust_id, amount, creator_id in ct_rows:
            owner_uid = cust_owner_map.get(cust_id) or creator_id
            if owner_uid in rank_map:
                rank_map[owner_uid]["sign_amount"] += float(amount or 0)
                rank_map[owner_uid]["sign_count"] += 1

        # 2) 新增客户数（按客户负责人归属）
        nc_base = customer_base().filter(Customer.owner_id.isnot(None))
        if start_dt is not None:
            nc_base = nc_base.filter(Customer.created_at >= start_dt)
        nc_rows = nc_base.with_entities(Customer.owner_id, func.count(Customer.id)).group_by(Customer.owner_id).all()
        for uid, cnt in nc_rows:
            if uid in rank_map:
                rank_map[uid]["new_customers"] = int(cnt or 0)

        # 3) 跟进次数（按实际写跟进人归属）
        fc_base = db.query(FollowRecord).filter(
            FollowRecord.is_deleted == 0,
            FollowRecord.created_by.in_(rank_uids),
        )
        if start_dt is not None:
            fc_base = fc_base.filter(FollowRecord.created_at >= start_dt)
        fc_rows = fc_base.with_entities(FollowRecord.created_by, func.count(FollowRecord.id)).group_by(FollowRecord.created_by).all()
        for uid, cnt in fc_rows:
            if uid in rank_map:
                rank_map[uid]["follow_count"] = int(cnt or 0)

    active_rank = [
        {**v, "sign_amount": round(v["sign_amount"], 2)}
        for v in rank_map.values()
        if v["sign_count"] > 0 or v["new_customers"] > 0 or v["follow_count"] > 0
    ]
    active_rank.sort(key=lambda x: (-x["sign_amount"], -x["sign_count"], -x["new_customers"], -x["follow_count"]))
    for idx, row in enumerate(active_rank[:20], start=1):
        row["rank"] = idx
    team_ranking = active_rank[:20]

    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "range": range,
            "department_id": dept_id_val,
            "departments": dept_options,
            "kpis": kpis,
            "worklists": worklists,
            "monthly_trend": monthly_trend,
            "win_stats": win_stats,
            "team_ranking": team_ranking,
            "funnel": {
                "customers": funnel_customers,
                "with_opportunity": int(with_opp),
                "with_contract": int(with_contract),
                "with_payment": int(with_payment),
            },
        },
    }


@router.get("/customers", response_model=dict)
async def get_customer_statistics(
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取客户统计（按当前用户数据范围过滤）。

    日期过滤说明：传入 start_date/end_date 时，所有统计与等级/状态/来源分布均叠加客户
    created_at 闭区间过滤（含 end_date 当天全天）；本月/本季/本年新增仍在日期范围内
    叠加各自自然周期起始日；不传日期参数时结果与未过滤完全一致。
    """
    today = date.today()
    month_start = today.replace(day=1)
    quarter_start = today.replace(month=((today.month - 1) // 3) * 3 + 1, day=1)
    year_start = today.replace(month=1, day=1)
    me = db.query(User).filter(User.id == current_user_id).first()

    def cq(q):
        """按当前用户数据范围及创建日期区间过滤客户查询。"""
        scoped = apply_data_scope(q, Customer, me) if me else q
        return _filter_created_at_range(scoped, Customer, start_date, end_date)

    # 基础统计
    total_count = cq(db.query(func.count(Customer.id)).filter(Customer.is_deleted == 0)).scalar()
    new_count_month = cq(db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= month_start
    )).scalar()
    new_count_quarter = cq(db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= quarter_start
    )).scalar()
    new_count_year = cq(db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= year_start
    )).scalar()
    
    # 按等级分布
    level_stats = cq(db.query(
        Customer.level,
        func.count(Customer.id)
    ).filter(Customer.is_deleted == 0)).group_by(Customer.level).all()
    
    by_level = [{"name": level, "count": count} for level, count in level_stats]
    
    # 按状态分布
    status_stats = cq(db.query(
        Customer.status,
        func.count(Customer.id)
    ).filter(Customer.is_deleted == 0)).group_by(Customer.status).all()
    
    by_status = [{"name": status, "count": count} for status, count in status_stats]
    
    # 按来源分布
    source_stats = cq(db.query(
        Customer.source,
        func.count(Customer.id)
    ).filter(
        Customer.is_deleted == 0,
        Customer.source.isnot(None)
    )).group_by(Customer.source).all()
    
    by_source = [{"name": source or "未知", "count": count} for source, count in source_stats]
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "total_count": total_count,
            "new_count_month": new_count_month,
            "new_count_quarter": new_count_quarter,
            "new_count_year": new_count_year,
            "by_level": by_level,
            "by_status": by_status,
            "by_source": by_source
        }
    }


@router.get("/services", response_model=dict)
async def get_service_statistics(
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取服务统计（按当前用户数据范围过滤）。

    日期过滤说明：传入 start_date/end_date 时，所有数量、金额及类型/状态分布均按服务单
    created_at 闭区间过滤（含 end_date 当天全天）；不传日期参数时结果与未过滤一致。
    """
    me = db.query(User).filter(User.id == current_user_id).first()

    def sq(q):
        """按当前用户数据范围及创建日期区间过滤服务单查询。"""
        scoped = apply_data_scope(q, Service, me) if me else q
        return _filter_created_at_range(scoped, Service, start_date, end_date)

    # 基础统计
    total_count = sq(db.query(func.count(Service.id)).filter(Service.is_deleted == 0)).scalar()
    processing_count = sq(db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "processing"
    )).scalar()
    completed_count = sq(db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "completed"
    )).scalar()
    cancelled_count = sq(db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "cancelled"
    )).scalar()
    
    # 金额统计
    total_amount = sq(db.query(func.sum(Service.cost)).filter(
        Service.is_deleted == 0
    )).scalar() or 0
    
    paid_amount = sq(db.query(func.sum(Service.paid_amount)).filter(
        Service.is_deleted == 0
    )).scalar() or 0
    
    # 按类型分布
    type_stats = sq(db.query(
        Service.type,
        func.count(Service.id)
    ).filter(Service.is_deleted == 0)).group_by(Service.type).all()
    
    by_type = [{"name": type_name, "count": count} for type_name, count in type_stats]
    
    # 按状态分布
    status_stats = sq(db.query(
        Service.status,
        func.count(Service.id)
    ).filter(Service.is_deleted == 0)).group_by(Service.status).all()
    
    by_status = [{"name": status, "count": count} for status, count in status_stats]
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "total_count": total_count,
            "processing_count": processing_count,
            "completed_count": completed_count,
            "cancelled_count": cancelled_count,
            "total_amount": float(total_amount),
            "paid_amount": float(paid_amount),
            "by_type": by_type,
            "by_status": by_status
        }
    }


@router.get("/sales", response_model=dict)
async def get_sales_statistics(
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售统计（按当前用户数据范围过滤）。

    日期过滤说明：传入 start_date/end_date 时，所有机会数量、金额、赢单/输单统计、转化率
    及阶段分布均按销售机会 created_at 闭区间过滤（含 end_date 当天全天）；不传参时不变。
    """
    me = db.query(User).filter(User.id == current_user_id).first()

    def oq(q):
        """按当前用户数据范围及创建日期区间过滤销售机会查询。"""
        scoped = apply_data_scope(q, SalesOpportunity, me) if me else q
        return _filter_created_at_range(scoped, SalesOpportunity, start_date, end_date)

    # 基础统计
    total_opportunities = oq(db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0
    )).scalar()
    
    total_amount = oq(db.query(func.sum(SalesOpportunity.expected_amount)).filter(
        SalesOpportunity.is_deleted == 0
    )).scalar() or 0
    
    won_count = oq(db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_won"
    )).scalar()
    
    won_amount = oq(db.query(func.sum(SalesOpportunity.actual_amount)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_won"
    )).scalar() or 0
    
    lost_count = oq(db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_lost"
    )).scalar()
    
    # 计算转化率
    closed_count = won_count + lost_count
    conversion_rate = f"{int(won_count / closed_count * 100)}%" if closed_count > 0 else "0%"
    
    # 按阶段分布
    stage_stats = oq(db.query(
        SalesOpportunity.stage,
        func.count(SalesOpportunity.id)
    ).filter(SalesOpportunity.is_deleted == 0)).group_by(SalesOpportunity.stage).all()
    
    by_stage = [{"name": stage, "count": count} for stage, count in stage_stats]
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "total_opportunities": total_opportunities,
            "total_amount": float(total_amount),
            "won_count": won_count,
            "won_amount": float(won_amount),
            "lost_count": lost_count,
            "conversion_rate": conversion_rate,
            "by_stage": by_stage
        }
    }
