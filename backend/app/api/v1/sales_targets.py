"""
销售目标与业绩统计路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from typing import Optional, List
from datetime import datetime, date

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.sales_target import SalesTarget, SalesPerformance
from app.models.opportunity import SalesOpportunity, Contract
from app.models.payment import Payment
from app.models.customer import Customer
from app.models.user import User
from app.schemas import (
    SalesTargetCreate, SalesTargetUpdate, SalesTargetResponse, SalesTargetListResponse,
    SalesPerformanceResponse, SalesPerformanceListResponse, PerformanceFilterParams,
    SalesRankingResponse, PerformanceTrendResponse
)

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


# 销售目标管理
@router.get("/targets", response_model=dict)
async def get_sales_targets(
    user_id: Optional[int] = Query(None, description="用户ID"),
    target_year: Optional[int] = Query(None, description="目标年份"),
    target_type: Optional[str] = Query(None, description="目标类型"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售目标列表"""
    query = db.query(SalesTarget).filter(SalesTarget.is_deleted == 0)
    
    if user_id:
        query = query.filter(SalesTarget.user_id == user_id)
    if target_year:
        query = query.filter(SalesTarget.target_year == target_year)
    if target_type:
        query = query.filter(SalesTarget.target_type == target_type)
    
    total = query.count()
    targets = query.order_by(SalesTarget.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    items = []
    for target in targets:
        user = db.query(User).filter(User.id == target.user_id).first()
        user_info = {"id": user.id, "real_name": user.real_name} if user else None
        
        # 计算完成率
        completion_rate = "0%"
        if target.target_amount > 0:
            rate = float(target.actual_amount) / float(target.target_amount) * 100
            completion_rate = f"{rate:.1f}%"
        
        items.append({
            "id": target.id,
            "user_id": target.user_id,
            "user": user_info,
            "target_year": target.target_year,
            "target_month": target.target_month,
            "target_quarter": target.target_quarter,
            "target_type": target.target_type,
            "target_amount": float(target.target_amount),
            "actual_amount": float(target.actual_amount),
            "target_count": target.target_count,
            "actual_count": target.actual_count,
            "completion_rate": completion_rate,
            "status": target.status,
            "remark": target.remark,
            "created_at": target.created_at
        })
    
    total_pages = (total + page_size - 1) // page_size
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages
        }
    }


@router.post("/targets", response_model=dict)
async def create_sales_target(
    data: SalesTargetCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建销售目标"""
    # 检查用户是否存在
    user = db.query(User).filter(User.id == data.user_id, User.is_deleted == 0).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    target = SalesTarget(
        user_id=data.user_id,
        target_year=data.target_year,
        target_month=data.target_month,
        target_quarter=data.target_quarter,
        target_type=data.target_type,
        target_amount=data.target_amount,
        target_count=data.target_count,
        remark=data.remark,
        created_by=current_user_id
    )
    
    db.add(target)
    db.commit()
    db.refresh(target)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": target.id,
            "created_at": target.created_at
        }
    }


@router.put("/targets/{target_id}", response_model=dict)
async def update_sales_target(
    target_id: int,
    data: SalesTargetUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新销售目标"""
    target = db.query(SalesTarget).filter(
        SalesTarget.id == target_id,
        SalesTarget.is_deleted == 0
    ).first()
    
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="销售目标不存在"
        )
    
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if value is not None:
            setattr(target, field, value)
    
    target.updated_at = datetime.now()
    db.commit()
    db.refresh(target)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": target.id,
            "updated_at": target.updated_at
        }
    }


@router.delete("/targets/{target_id}", response_model=dict)
async def delete_sales_target(
    target_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除销售目标"""
    target = db.query(SalesTarget).filter(
        SalesTarget.id == target_id,
        SalesTarget.is_deleted == 0
    ).first()
    
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="销售目标不存在"
        )
    
    target.is_deleted = 1
    target.updated_at = datetime.now()
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


# 销售业绩统计
@router.get("/performance", response_model=dict)
async def get_sales_performance(
    user_id: Optional[int] = Query(None, description="用户ID"),
    year: Optional[int] = Query(None, description="年份"),
    month: Optional[int] = Query(None, description="月份"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售业绩统计"""
    query = db.query(SalesPerformance)
    
    if user_id:
        query = query.filter(SalesPerformance.user_id == user_id)
    if year:
        query = query.filter(SalesPerformance.stat_year == year)
    if month:
        query = query.filter(SalesPerformance.stat_month == month)
    
    total = query.count()
    
    # 汇总统计
    total_won_amount = db.query(func.sum(SalesPerformance.won_amount)).scalar() or 0
    total_won_count = db.query(func.sum(SalesPerformance.won_opportunities)).scalar() or 0
    total_contract_amount = db.query(func.sum(SalesPerformance.contract_amount)).scalar() or 0
    
    performances = query.order_by(SalesPerformance.stat_year.desc(), SalesPerformance.stat_month.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    items = []
    for perf in performances:
        user = db.query(User).filter(User.id == perf.user_id).first()
        user_info = {"id": user.id, "real_name": user.real_name} if user else None
        
        items.append({
            "id": perf.id,
            "user_id": perf.user_id,
            "user": user_info,
            "stat_year": perf.stat_year,
            "stat_month": perf.stat_month,
            "new_customers": perf.new_customers,
            "new_opportunities": perf.new_opportunities,
            "won_opportunities": perf.won_opportunities,
            "lost_opportunities": perf.lost_opportunities,
            "opportunity_amount": float(perf.opportunity_amount),
            "won_amount": float(perf.won_amount),
            "contract_count": perf.contract_count,
            "contract_amount": float(perf.contract_amount),
            "payment_amount": float(perf.payment_amount),
            "conversion_rate": float(perf.conversion_rate) if perf.conversion_rate else None,
            "created_at": perf.created_at
        })
    
    total_pages = (total + page_size - 1) // page_size
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "summary": {
                "total_won_amount": float(total_won_amount),
                "total_won_count": int(total_won_count),
                "total_contract_amount": float(total_contract_amount)
            }
        }
    }


# 销售排名
@router.get("/ranking", response_model=dict)
async def get_sales_ranking(
    year: Optional[int] = Query(None, description="年份"),
    month: Optional[int] = Query(None, description="月份"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售排名"""
    # 如果没有指定年月，使用当前年月
    if not year:
        year = datetime.now().year
    
    query = db.query(
        SalesPerformance.user_id,
        func.sum(SalesPerformance.won_amount).label('total_won_amount'),
        func.sum(SalesPerformance.won_opportunities).label('total_won_count'),
        func.avg(SalesPerformance.conversion_rate).label('avg_conversion_rate')
    ).filter(SalesPerformance.stat_year == year)
    
    if month:
        query = query.filter(SalesPerformance.stat_month == month)
    
    query = query.group_by(SalesPerformance.user_id).order_by(func.sum(SalesPerformance.won_amount).desc())
    
    results = query.all()
    
    items = []
    for idx, result in enumerate(results, 1):
        user = db.query(User).filter(User.id == result.user_id).first()
        user_info = {"id": user.id, "real_name": user.real_name} if user else None
        
        conversion_rate = "0%"
        if result.avg_conversion_rate:
            conversion_rate = f"{float(result.avg_conversion_rate):.1f}%"
        
        items.append({
            "user_id": result.user_id,
            "user": user_info,
            "won_amount": float(result.total_won_amount),
            "won_count": int(result.total_won_count),
            "conversion_rate": conversion_rate,
            "rank": idx
        })
    
    period = f"{year}年"
    if month:
        period = f"{year}年{month}月"
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "period": period
        }
    }


# 业绩趋势
@router.get("/trend/{user_id}", response_model=dict)
async def get_performance_trend(
    user_id: int,
    year: Optional[int] = Query(None, description="年份"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取业绩趋势"""
    if not year:
        year = datetime.now().year
    
    performances = db.query(SalesPerformance).filter(
        SalesPerformance.user_id == user_id,
        SalesPerformance.stat_year == year
    ).order_by(SalesPerformance.stat_month).all()
    
    items = []
    for perf in performances:
        items.append({
            "period": f"{perf.stat_year}-{perf.stat_month:02d}",
            "won_amount": float(perf.won_amount),
            "won_count": perf.won_opportunities
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "user_id": user_id
        }
    }
