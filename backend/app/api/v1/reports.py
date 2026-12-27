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
from app.models.opportunity import SalesOpportunity
from app.models.case import Case
from app.models.user import User
from app.api.common import apply_data_scope, scope_user_ids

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
