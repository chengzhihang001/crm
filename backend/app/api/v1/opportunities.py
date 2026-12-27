"""
销售机会路由
"""
from fastapi import APIRouter, Body, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from typing import Any, Optional, List
from datetime import datetime, date
from decimal import Decimal, InvalidOperation

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.opportunity import SalesOpportunity, Contract
from app.models.customer import Customer
from app.models.user import User
from app.models.payment import Payment
from app.api.common import apply_data_scope, check_scope_by_uid, scope_user_ids, parse_dt
from app.schemas.customer import normalize_customer_status
from app.schemas import (
    SalesOpportunityCreate, SalesOpportunityUpdate, SalesOpportunityResponse,
    SalesOpportunityListResponse, UpdateStageRequest, SalesFunnelResponse,
    OpportunityFilterParams, ContractCreate, ContractUpdate, ContractResponse,
    ContractListResponse
)

router = APIRouter()


from app.api.common import get_active_uid as get_current_user_id


OPPORTUNITY_STAGES: tuple[str, ...] = (
    'lead', 'qualified', 'proposal', 'negotiation', 'closed_won', 'closed_lost',
)


def _to_date_value(value: Any) -> Optional[date]:
    """将日期、时间或字符串宽松转换为 date。

    Args:
        value: 待转换的日期值。

    Returns:
        Optional[date]: 转换后的日期，无法解析时返回 None。
    """
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    dt = parse_dt(value)
    if dt is not None:
        return dt.date()
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def _to_decimal_value(value: Any) -> Decimal:
    """将数字或带逗号/元/万后缀的字符串转换为 Decimal。

    Args:
        value: 原始金额值。

    Returns:
        Decimal: 金额数值。

    Raises:
        HTTPException: 金额无法解析时返回 400。
    """
    if value in (None, ''):
        return Decimal('0')
    if isinstance(value, Decimal):
        return value
    try:
        s = str(value).strip().replace(',', '').replace('，', '').replace('元', '')
        s = s.replace('¥', '').replace('￥', '').replace(' ', '')
        multiplier = Decimal('10000') if s.endswith('万') else Decimal('1')
        if s.endswith('万'):
            s = s[:-1]
        return Decimal(s) * multiplier
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"金额格式不正确：{value}") from exc


def _next_contract_no(db: Session, preferred: Any = None) -> str:
    """生成不重复的短合同编号（不超过 20 字符，含已软删记录查重）。

    Args:
        db: 数据库会话。
        preferred: 可选期望编号（外部源单号），合法且不重复时优先采用。

    Returns:
        str: 唯一合同编号。
    """
    req_no = str(preferred or '').strip()
    if req_no and len(req_no) <= 20:
        exists = db.query(Contract.id).filter(Contract.contract_no == req_no).first()
        if not exists:
            return req_no
    day_str = datetime.now().strftime('%Y%m%d')
    seq = int(db.query(func.count(Contract.id)).scalar() or 0) + 1
    while True:
        candidate = f"CT{day_str}{seq:04d}"
        if not db.query(Contract.id).filter(Contract.contract_no == candidate).first():
            return candidate
        seq += 1


def _create_contract_record(
    db: Session,
    customer: Customer,
    payload: dict[str, Any],
    current_user_id: int,
    default_name: Optional[str] = None,
    default_amount: Any = None,
) -> Contract:
    """按统一默认值规则构建合同并加入会话（flush，不提交事务）。

    Args:
        db: 数据库会话。
        customer: 合同所属客户对象。
        payload: 合同字段字典（支持 ContractCreate.model_dump() 或普通 dict）。
        current_user_id: 当前操作人 ID。
        default_name: 名称为空时的兜底名称；不传则按“客户前20字-第N份合同”生成。
        default_amount: 金额为空时的默认金额。

    Returns:
        Contract: 已 flush 的合同 ORM 对象。

    Raises:
        HTTPException: 日期或金额不合法时返回 400。
    """
    payload = payload or {}
    sign_d = _to_date_value(payload.get('sign_date')) or date.today()
    start_d = _to_date_value(payload.get('start_date')) or sign_d
    end_d = _to_date_value(payload.get('end_date'))
    if end_d is None:
        end_d = date(start_d.year, 12, 31)
    if end_d < start_d:
        raise HTTPException(status_code=400, detail="合同结束日期不能早于开始日期")

    name = str(payload.get('name') or '').strip()
    if not name:
        if default_name:
            name = default_name
        else:
            cnt = db.query(func.count(Contract.id)).filter(
                Contract.customer_id == customer.id,
                Contract.is_deleted == 0,
            ).scalar() or 0
            name = f"{customer.name[:20]}-第{cnt + 1}份合同"
    name = name[:100]

    raw_amount = payload.get('amount')
    if raw_amount in (None, ''):
        raw_amount = default_amount if default_amount is not None else Decimal('0')
    amount = _to_decimal_value(raw_amount)

    contract_status = str(payload.get('status') or 'active').strip() or 'active'
    approval_status = str(payload.get('approval_status') or 'approved').strip() or 'approved'

    contract = Contract(
        contract_no=_next_contract_no(db, payload.get('contract_no')),
        customer_id=customer.id,
        opportunity_id=payload.get('opportunity_id'),
        name=name,
        type=str(payload.get('type') or '').strip() or '服务合同',
        amount=amount,
        start_date=start_d,
        end_date=end_d,
        sign_date=sign_d,
        status=contract_status,
        approval_status=approval_status,
        description=payload.get('description'),
        direction=payload.get('direction') or 'sale',
        created_by=current_user_id,
        updated_by=current_user_id,
        is_deleted=0,
    )
    db.add(contract)
    db.flush()
    return contract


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
            "lost_reason": opp.lost_reason,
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


@router.post("/{opportunity_id}/advance", response_model=dict)
async def advance_opportunity(
    opportunity_id: int,
    data: dict = Body(default_factory=dict),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
) -> dict:
    """精简推进销售机会阶段（支持默认映射或显式目标阶段）。

    Args:
        opportunity_id: 商机 ID。
        data: 推进参数（target_stage / lost_reason / expected_amount）。
        db: 数据库会话。
        current_user_id: 当前登录用户 ID。

    Returns:
        dict: 推进后的阶段、赢率与实际成交金额。
    """
    opp = db.query(SalesOpportunity).filter(
        SalesOpportunity.id == opportunity_id,
        SalesOpportunity.is_deleted == 0,
    ).first()
    if not opp:
        raise HTTPException(status_code=404, detail="销售机会不存在")
    check_scope_by_uid(db, current_user_id, 'opportunity', opp, '销售机会')

    body = data or {}
    if body.get('expected_amount') not in (None, ''):
        opp.expected_amount = _to_decimal_value(body.get('expected_amount'))

    target = str(body.get('target_stage') or '').strip()
    if target:
        if target not in OPPORTUNITY_STAGES:
            raise HTTPException(status_code=400, detail=f"不支持的销售阶段：{target}")
    elif opp.stage in ('lead', 'qualified'):
        target = 'proposal'
    elif opp.stage in ('proposal', 'negotiation'):
        target = 'closed_won'
    else:
        target = opp.stage or 'lead'

    today = date.today()
    opp.stage = target
    if target == 'closed_won':
        opp.win_probability = 100
        opp.actual_close_date = today
        if opp.actual_amount is None:
            opp.actual_amount = opp.expected_amount
        opp.lost_reason = None
    elif target == 'closed_lost':
        opp.win_probability = 0
        opp.actual_close_date = today
        if 'lost_reason' in body:
            opp.lost_reason = body.get('lost_reason')
    elif target == 'lead':
        opp.win_probability = 30
    elif target == 'qualified':
        opp.win_probability = 40
    elif target == 'proposal':
        opp.win_probability = 60
    elif target == 'negotiation':
        opp.win_probability = 80

    opp.updated_by = current_user_id
    opp.updated_at = datetime.now()

    if target == 'closed_won':
        customer = db.query(Customer).filter(
            Customer.id == opp.customer_id, Customer.is_deleted == 0
        ).first()
        if customer and customer.status != 'deal':
            customer.status = normalize_customer_status('deal') or 'deal'
            customer.updated_by = current_user_id
            customer.updated_at = datetime.now()

    db.commit()
    return {
        "code": 200,
        "message": "阶段推进成功",
        "data": {
            "id": opp.id,
            "stage": opp.stage,
            "win_probability": opp.win_probability,
            "actual_amount": float(opp.actual_amount) if opp.actual_amount is not None else None,
        },
    }


@router.post("/{opportunity_id}/convert-contract", response_model=dict)
async def convert_opportunity_to_contract(
    opportunity_id: int,
    data: Optional[dict] = Body(None),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
) -> dict:
    """将销售机会转为合同并标记赢单。

    Args:
        opportunity_id: 商机 ID。
        data: 可选合同字段（name / amount / type / start_date / end_date / sign_date）。
        db: 数据库会话。
        current_user_id: 当前登录用户 ID。

    Returns:
        dict: 新合同标识与编号信息。
    """
    opp = db.query(SalesOpportunity).filter(
        SalesOpportunity.id == opportunity_id,
        SalesOpportunity.is_deleted == 0,
    ).first()
    if not opp:
        raise HTTPException(status_code=404, detail="销售机会不存在")
    check_scope_by_uid(db, current_user_id, 'opportunity', opp, '销售机会')

    customer = db.query(Customer).filter(
        Customer.id == opp.customer_id, Customer.is_deleted == 0
    ).first()
    if not customer:
        raise HTTPException(status_code=400, detail="商机关联客户不存在")

    payload = dict(data or {})
    payload['opportunity_id'] = opp.id
    default_amount = opp.expected_amount if opp.expected_amount is not None else Decimal('0')
    contract = _create_contract_record(
        db, customer, payload, current_user_id,
        default_name=f"{customer.name} 服务合同",
        default_amount=default_amount,
    )

    today = date.today()
    opp.stage = 'closed_won'
    opp.win_probability = 100
    opp.actual_close_date = today
    opp.actual_amount = contract.amount
    opp.updated_by = current_user_id
    opp.updated_at = datetime.now()

    db.commit()
    db.refresh(contract)
    return {
        "code": 200,
        "message": "已生成合同",
        "data": {
            "id": contract.id,
            "contract_id": contract.id,
            "contract_no": contract.contract_no,
            "name": contract.name,
        },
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
    keyword: Optional[str] = Query(None, description="关键词搜索（合同名/编号/客户名）"),
    customer_id: Optional[int] = Query(None, description="客户ID"),
    status: Optional[str] = Query(None, description="状态"),
    approval_status: Optional[str] = Query(None, description="审批状态"),
    type: Optional[str] = Query(None, description="合同类型"),
    sign_date_start: Optional[date] = Query(None, description="签订日期起"),
    sign_date_end: Optional[date] = Query(None, description="签订日期止"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
) -> dict:
    """获取合同列表（含审批状态、回款合计、负责人姓名等聚合信息）。"""
    query = db.query(Contract).filter(Contract.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            query = query.filter(or_(Contract.customer_id.in_(cust_ids), Contract.created_by.in_(ids)))

    if keyword:
        matched_cust_ids = db.query(Customer.id).filter(Customer.name.contains(keyword))
        query = query.filter(or_(
            Contract.name.contains(keyword),
            Contract.contract_no.contains(keyword),
            Contract.customer_id.in_(matched_cust_ids),
        ))
    if customer_id:
        query = query.filter(Contract.customer_id == customer_id)
    if status:
        query = query.filter(Contract.status == status)
    if approval_status:
        query = query.filter(Contract.approval_status == approval_status)
    if type:
        query = query.filter(Contract.type == type)
    if sign_date_start:
        query = query.filter(Contract.sign_date >= sign_date_start)
    if sign_date_end:
        query = query.filter(Contract.sign_date <= sign_date_end)

    total = query.count()
    contracts = query.order_by(Contract.created_at.desc(), Contract.id.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()

    # 批量查询客户、回款合计与人员姓名，避免 N+1
    cust_ids_page = {c.customer_id for c in contracts if c.customer_id}
    cust_map = {}
    if cust_ids_page:
        cust_map = {
            c.id: c for c in db.query(Customer).filter(Customer.id.in_(cust_ids_page)).all()
        }

    contract_ids = [c.id for c in contracts]
    paid_map: dict[int, float] = {}
    if contract_ids:
        paid_rows = db.query(
            Payment.contract_id, func.sum(Payment.amount)
        ).filter(
            Payment.contract_id.in_(contract_ids),
            Payment.is_deleted == 0,
        ).group_by(Payment.contract_id).all()
        paid_map = {cid: float(total_paid or 0) for cid, total_paid in paid_rows}

    user_ids = {c.created_by for c in contracts if c.created_by}
    user_ids.update(c.owner_id for c in cust_map.values() if c.owner_id)
    user_names = {}
    if user_ids:
        user_names = {
            u.id: (u.real_name or u.username)
            for u in db.query(User).filter(User.id.in_(user_ids)).all()
        }

    items = []
    for contract in contracts:
        customer = cust_map.get(contract.customer_id)
        customer_info = {"id": customer.id, "name": customer.name} if customer else None
        owner_name = user_names.get(contract.created_by)
        if not owner_name and customer:
            owner_name = user_names.get(customer.owner_id)

        items.append({
            "id": contract.id,
            "contract_no": contract.contract_no,
            "name": contract.name,
            "type": contract.type,
            "amount": float(contract.amount) if contract.amount is not None else 0.0,
            "status": contract.status,
            "start_date": contract.start_date,
            "end_date": contract.end_date,
            "sign_date": contract.sign_date,
            "customer": customer_info,
            "created_at": contract.created_at,
            "approval_status": contract.approval_status,
            "opportunity_id": contract.opportunity_id,
            "description": contract.description,
            "owner_name": owner_name,
            "paid_amount": paid_map.get(contract.id, 0.0),
            "customer_id": contract.customer_id,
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
) -> dict:
    """创建合同（日期、名称、编号自动补齐默认值）。"""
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

    contract = _create_contract_record(db, customer, data.model_dump(), current_user_id)
    db.commit()
    db.refresh(contract)

    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": contract.id,
            "contract_no": contract.contract_no,
            "name": contract.name,
            "sign_date": contract.sign_date,
            "start_date": contract.start_date,
            "end_date": contract.end_date,
            "status": contract.status,
            "approval_status": contract.approval_status,
            "created_at": contract.created_at
        }
    }


@router.put("/contracts/{contract_id}", response_model=dict)
async def update_contract(
    contract_id: int,
    data: ContractUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
) -> dict:
    """更新合同非空字段（含审批状态）。"""
    contract = db.query(Contract).filter(
        Contract.id == contract_id,
        Contract.is_deleted == 0,
    ).first()
    if not contract:
        raise HTTPException(status_code=404, detail="合同不存在")
    check_scope_by_uid(db, current_user_id, 'contract', contract, '合同')

    update_data = data.model_dump(exclude_unset=True)
    new_start = update_data.get('start_date') if update_data.get('start_date') is not None else contract.start_date
    new_end = update_data.get('end_date') if update_data.get('end_date') is not None else contract.end_date
    if new_start and new_end and new_end < new_start:
        raise HTTPException(status_code=400, detail="合同结束日期不能早于开始日期")

    for field, value in update_data.items():
        if value is not None:
            setattr(contract, field, value)
    contract.updated_by = current_user_id
    contract.updated_at = datetime.now()

    db.commit()
    db.refresh(contract)
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": contract.id,
            "contract_no": contract.contract_no,
            "name": contract.name,
            "status": contract.status,
            "approval_status": contract.approval_status,
            "updated_at": contract.updated_at,
        },
    }


@router.delete("/contracts/{contract_id}", response_model=dict)
async def delete_contract(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
) -> dict:
    """软删除合同。"""
    contract = db.query(Contract).filter(
        Contract.id == contract_id,
        Contract.is_deleted == 0,
    ).first()
    if not contract:
        raise HTTPException(status_code=404, detail="合同不存在")
    check_scope_by_uid(db, current_user_id, 'contract', contract, '合同')

    contract.is_deleted = 1
    contract.updated_by = current_user_id
    contract.updated_at = datetime.now()
    db.commit()
    return {"code": 200, "message": "删除成功", "data": None}
