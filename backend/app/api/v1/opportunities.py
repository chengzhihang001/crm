"""
销售机会路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from typing import Optional, List
from datetime import datetime, date

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.opportunity import SalesOpportunity, Contract
from app.models.customer import Customer
from app.models.user import User
from app.api.common import apply_data_scope, check_scope_by_uid, scope_user_ids
from app.schemas import (
    SalesOpportunityCreate, SalesOpportunityUpdate, SalesOpportunityResponse,
    SalesOpportunityListResponse, UpdateStageRequest, SalesFunnelResponse,
    OpportunityFilterParams, ContractCreate, ContractUpdate, ContractResponse,
    ContractListResponse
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


@router.get("", response_model=dict)
async def get_opportunities(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    customer_id: Optional[int] = Query(None, description="客户ID"),
    stage: Optional[str] = Query(None, description="阶段"),
    owner_id: Optional[int] = Query(None, description="负责人ID"),
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售机会列表"""
    query = db.query(SalesOpportunity).filter(SalesOpportunity.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        query = apply_data_scope(query, SalesOpportunity, me)
    
    # 应用筛选条件
    if keyword:
        query = query.filter(SalesOpportunity.name.contains(keyword))
    if customer_id:
        query = query.filter(SalesOpportunity.customer_id == customer_id)
    if stage:
        query = query.filter(SalesOpportunity.stage == stage)
    if owner_id:
        query = query.filter(SalesOpportunity.owner_id == owner_id)
    if start_date:
        query = query.filter(SalesOpportunity.created_at >= start_date)
    if end_date:
        query = query.filter(SalesOpportunity.created_at <= end_date)
    
    # 统计总数
    total = query.count()
    
    # 分页
    opportunities = query.order_by(SalesOpportunity.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for opp in opportunities:
        customer = db.query(Customer).filter(Customer.id == opp.customer_id).first()
        customer_info = {"id": customer.id, "name": customer.name} if customer else None
        
        owner = None
        if opp.owner_id:
            owner_user = db.query(User).filter(User.id == opp.owner_id).first()
            if owner_user:
                owner = {"id": owner_user.id, "real_name": owner_user.real_name}
        
        items.append({
            "id": opp.id,
            "opportunity_no": opp.opportunity_no,
            "name": opp.name,
            "stage": opp.stage,
            "source": opp.source,
            "expected_amount": float(opp.expected_amount) if opp.expected_amount else None,
            "expected_close_date": opp.expected_close_date,
            "actual_amount": float(opp.actual_amount) if opp.actual_amount else None,
            "actual_close_date": opp.actual_close_date,
            "win_probability": opp.win_probability,
            "customer": customer_info,
            "owner": owner,
            "created_at": opp.created_at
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


@router.post("", response_model=dict)
async def create_opportunity(
    data: SalesOpportunityCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建销售机会"""
    # 检查客户是否存在
    customer = db.query(Customer).filter(
        Customer.id == data.customer_id,
        Customer.is_deleted == 0
    ).first()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    # 生成机会编号
    count = db.query(func.count(SalesOpportunity.id)).scalar()
    opportunity_no = f"O{datetime.now().strftime('%Y%m%d')}{count + 1:04d}"
    
    # 创建机会
    opportunity = SalesOpportunity(
        opportunity_no=opportunity_no,
        customer_id=data.customer_id,
        name=data.name,
        stage=data.stage,
        source=data.source,
        expected_amount=data.expected_amount,
        expected_close_date=data.expected_close_date,
        win_probability=data.win_probability,
        description=data.description,
        owner_id=current_user_id,
        created_by=current_user_id,
        updated_by=current_user_id
    )
    
    db.add(opportunity)
    db.commit()
    db.refresh(opportunity)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": opportunity.id,
            "opportunity_no": opportunity.opportunity_no,
            "name": opportunity.name,
            "stage": opportunity.stage,
            "created_at": opportunity.created_at
        }
    }


@router.get("/{opportunity_id}", response_model=dict)
async def get_opportunity(
    opportunity_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售机会详情"""
    opp = db.query(SalesOpportunity).filter(
        SalesOpportunity.id == opportunity_id,
        SalesOpportunity.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'opportunity', opp, '销售机会')
    
    if not opp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="销售机会不存在"
        )
    
    customer = db.query(Customer).filter(Customer.id == opp.customer_id).first()
    customer_info = {"id": customer.id, "name": customer.name} if customer else None
    
    owner = None
    if opp.owner_id:
        owner_user = db.query(User).filter(User.id == opp.owner_id).first()
        if owner_user:
            owner = {"id": owner_user.id, "real_name": owner_user.real_name}
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": opp.id,
            "opportunity_no": opp.opportunity_no,
            "name": opp.name,
            "stage": opp.stage,
            "source": opp.source,
            "expected_amount": float(opp.expected_amount) if opp.expected_amount else None,
            "expected_close_date": opp.expected_close_date,
            "actual_amount": float(opp.actual_amount) if opp.actual_amount else None,
            "actual_close_date": opp.actual_close_date,
            "win_probability": opp.win_probability,
            "description": opp.description,
            "lost_reason": opp.lost_reason,
            "customer": customer_info,
            "owner": owner,
            "created_at": opp.created_at,
            "updated_at": opp.updated_at
        }
    }


@router.put("/{opportunity_id}", response_model=dict)
async def update_opportunity(
    opportunity_id: int,
    data: SalesOpportunityUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新销售机会"""
    opp = db.query(SalesOpportunity).filter(
        SalesOpportunity.id == opportunity_id,
        SalesOpportunity.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'opportunity', opp, '销售机会')
    
    if not opp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="销售机会不存在"
        )
    
    # 更新字段
    update_data = data.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        if value is not None:
            setattr(opp, field, value)
    
    opp.updated_by = current_user_id
    opp.updated_at = datetime.now()
    
    db.commit()
    db.refresh(opp)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": opp.id,
            "updated_at": opp.updated_at
        }
    }


@router.put("/{opportunity_id}/stage", response_model=dict)
async def update_opportunity_stage(
    opportunity_id: int,
    data: UpdateStageRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新销售阶段"""
    opp = db.query(SalesOpportunity).filter(
        SalesOpportunity.id == opportunity_id,
        SalesOpportunity.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'opportunity', opp, '销售机会')
    
    if not opp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="销售机会不存在"
        )
    
    opp.stage = data.stage
    
    if data.stage == "closed_won":
        opp.actual_close_date = date.today()
        opp.actual_amount = opp.expected_amount
    elif data.stage == "closed_lost":
        opp.actual_close_date = date.today()
        opp.lost_reason = data.lost_reason
    
    opp.updated_by = current_user_id
    opp.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "阶段更新成功",
        "data": {
            "id": opp.id,
            "stage": opp.stage
        }
    }


@router.delete("/{opportunity_id}", response_model=dict)
async def delete_opportunity(
    opportunity_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除销售机会"""
    opp = db.query(SalesOpportunity).filter(
        SalesOpportunity.id == opportunity_id,
        SalesOpportunity.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'opportunity', opp, '销售机会')
    
    if not opp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="销售机会不存在"
        )
    
    opp.is_deleted = 1
    opp.updated_by = current_user_id
    opp.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


@router.get("/funnel/data", response_model=dict)
async def get_sales_funnel(
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取销售漏斗数据"""
    query = db.query(SalesOpportunity).filter(SalesOpportunity.is_deleted == 0)
    
    if start_date:
        query = query.filter(SalesOpportunity.created_at >= start_date)
    if end_date:
        query = query.filter(SalesOpportunity.created_at <= end_date)
    
    opportunities = query.all()
    
    # 统计各阶段数据
    stages = ["lead", "qualified", "proposal", "negotiation", "closed_won", "closed_lost"]
    stage_names = {
        "lead": "线索",
        "qualified": "资质审核",
        "proposal": "方案报价",
        "negotiation": "谈判",
        "closed_won": "成交",
        "closed_lost": "流失"
    }
    
    funnel_data = []
    for stage in stages:
        stage_opps = [o for o in opportunities if o.stage == stage]
        count = len(stage_opps)
        amount = sum(float(o.expected_amount) for o in stage_opps if o.expected_amount)
        funnel_data.append({
            "stage": stage,
            "name": stage_names.get(stage, stage),
            "count": count,
            "amount": amount
        })
    
    # 计算转化率
    lead_count = funnel_data[0]["count"] if funnel_data else 0
    qualified_count = funnel_data[1]["count"] if len(funnel_data) > 1 else 0
    proposal_count = funnel_data[2]["count"] if len(funnel_data) > 2 else 0
    negotiation_count = funnel_data[3]["count"] if len(funnel_data) > 3 else 0
    closed_count = funnel_data[4]["count"] if len(funnel_data) > 4 else 0
    
    def calc_rate(numerator, denominator):
        if denominator == 0:
            return "0%"
        return f"{int(numerator / denominator * 100)}%"
    
    conversion_rates = {
        "lead_to_qualified": calc_rate(qualified_count, lead_count),
        "qualified_to_proposal": calc_rate(proposal_count, qualified_count),
        "proposal_to_negotiation": calc_rate(negotiation_count, proposal_count),
        "negotiation_to_closed": calc_rate(closed_count, negotiation_count)
    }
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "funnel": funnel_data,
            "conversion_rates": conversion_rates
        }
    }


# 合同管理
@router.get("/contracts/list", response_model=dict)
async def get_contracts(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    customer_id: Optional[int] = Query(None, description="客户ID"),
    status: Optional[str] = Query(None, description="状态"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取合同列表"""
    query = db.query(Contract).filter(Contract.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            query = query.filter(or_(Contract.customer_id.in_(cust_ids), Contract.created_by.in_(ids)))
    
    if keyword:
        query = query.filter(Contract.name.contains(keyword))
    if customer_id:
        query = query.filter(Contract.customer_id == customer_id)
    if status:
        query = query.filter(Contract.status == status)
    
    total = query.count()
    contracts = query.order_by(Contract.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    items = []
    for contract in contracts:
        customer = db.query(Customer).filter(Customer.id == contract.customer_id).first()
        customer_info = {"id": customer.id, "name": customer.name} if customer else None
        
        items.append({
            "id": contract.id,
            "contract_no": contract.contract_no,
            "name": contract.name,
            "type": contract.type,
            "amount": float(contract.amount),
            "status": contract.status,
            "start_date": contract.start_date,
            "end_date": contract.end_date,
            "sign_date": contract.sign_date,
            "customer": customer_info,
            "created_at": contract.created_at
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


@router.post("/contracts", response_model=dict)
async def create_contract(
    data: ContractCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建合同"""
    # 检查客户是否存在
    customer = db.query(Customer).filter(
        Customer.id == data.customer_id,
        Customer.is_deleted == 0
    ).first()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    # 生成合同编号
    count = db.query(func.count(Contract.id)).scalar()
    contract_no = f"CT{datetime.now().strftime('%Y%m%d')}{count + 1:04d}"
    
    contract = Contract(
        contract_no=contract_no,
        customer_id=data.customer_id,
        opportunity_id=data.opportunity_id,
        name=data.name,
        type=data.type,
        amount=data.amount,
        start_date=data.start_date,
        end_date=data.end_date,
        description=data.description,
        created_by=current_user_id,
        updated_by=current_user_id
    )
    
    db.add(contract)
    db.commit()
    db.refresh(contract)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": contract.id,
            "contract_no": contract.contract_no,
            "name": contract.name,
            "created_at": contract.created_at
        }
    }
