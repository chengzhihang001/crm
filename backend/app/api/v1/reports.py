"""
报表统计路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from typing import Optional, List
from datetime import datetime, date, timedelta

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.customer import Customer
from app.models.service import Service
from app.models.opportunity import SalesOpportunity
from app.models.user import User
from app.api.common import apply_data_scope

router = APIRouter()


def get_current_user_id(token: str = Depends(oauth2_scheme)) -> int:
    """获取当前用户ID"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的令牌"
        )
    return int(payload.get("sub"))


@router.get("/dashboard", response_model=dict)
async def get_dashboard(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取Dashboard数据（按当前用户数据范围统计）"""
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
                "satisfaction_score": 4.5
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
    """获取客户统计"""
    today = date.today()
    month_start = today.replace(day=1)
    quarter_start = today.replace(month=((today.month - 1) // 3) * 3 + 1, day=1)
    year_start = today.replace(month=1, day=1)
    
    # 基础统计
    total_count = db.query(func.count(Customer.id)).filter(Customer.is_deleted == 0).scalar()
    new_count_month = db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= month_start
    ).scalar()
    new_count_quarter = db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= quarter_start
    ).scalar()
    new_count_year = db.query(func.count(Customer.id)).filter(
        Customer.is_deleted == 0,
        Customer.created_at >= year_start
    ).scalar()
    
    # 按等级分布
    level_stats = db.query(
        Customer.level,
        func.count(Customer.id)
    ).filter(Customer.is_deleted == 0).group_by(Customer.level).all()
    
    by_level = [{"name": level, "count": count} for level, count in level_stats]
    
    # 按状态分布
    status_stats = db.query(
        Customer.status,
        func.count(Customer.id)
    ).filter(Customer.is_deleted == 0).group_by(Customer.status).all()
    
    by_status = [{"name": status, "count": count} for status, count in status_stats]
    
    # 按来源分布
    source_stats = db.query(
        Customer.source,
        func.count(Customer.id)
    ).filter(
        Customer.is_deleted == 0,
        Customer.source.isnot(None)
    ).group_by(Customer.source).all()
    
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
    """获取服务统计"""
    # 基础统计
    total_count = db.query(func.count(Service.id)).filter(Service.is_deleted == 0).scalar()
    processing_count = db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "processing"
    ).scalar()
    completed_count = db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "completed"
    ).scalar()
    cancelled_count = db.query(func.count(Service.id)).filter(
        Service.is_deleted == 0,
        Service.status == "cancelled"
    ).scalar()
    
    # 金额统计
    total_amount = db.query(func.sum(Service.cost)).filter(
        Service.is_deleted == 0
    ).scalar() or 0
    
    paid_amount = db.query(func.sum(Service.paid_amount)).filter(
        Service.is_deleted == 0
    ).scalar() or 0
    
    # 按类型分布
    type_stats = db.query(
        Service.type,
        func.count(Service.id)
    ).filter(Service.is_deleted == 0).group_by(Service.type).all()
    
    by_type = [{"name": type_name, "count": count} for type_name, count in type_stats]
    
    # 按状态分布
    status_stats = db.query(
        Service.status,
        func.count(Service.id)
    ).filter(Service.is_deleted == 0).group_by(Service.status).all()
    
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
    """获取销售统计"""
    # 基础统计
    total_opportunities = db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0
    ).scalar()
    
    total_amount = db.query(func.sum(SalesOpportunity.expected_amount)).filter(
        SalesOpportunity.is_deleted == 0
    ).scalar() or 0
    
    won_count = db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_won"
    ).scalar()
    
    won_amount = db.query(func.sum(SalesOpportunity.actual_amount)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_won"
    ).scalar() or 0
    
    lost_count = db.query(func.count(SalesOpportunity.id)).filter(
        SalesOpportunity.is_deleted == 0,
        SalesOpportunity.stage == "closed_lost"
    ).scalar()
    
    # 计算转化率
    closed_count = won_count + lost_count
    conversion_rate = f"{int(won_count / closed_count * 100)}%" if closed_count > 0 else "0%"
    
    # 按阶段分布
    stage_stats = db.query(
        SalesOpportunity.stage,
        func.count(SalesOpportunity.id)
    ).filter(SalesOpportunity.is_deleted == 0).group_by(SalesOpportunity.stage).all()
    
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
