"""
客户管理路由
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from sqlalchemy.exc import SQLAlchemyError
from typing import Optional, List
from datetime import datetime

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.customer import Customer, CustomerTag, customer_tag_relations
from app.models.user import User
from app.models.customer_ext import CustomerAlias
from app.api.common import next_no, apply_data_scope, check_scope_by_uid, d, log_change
from app.utils.textnorm import norm_text, norm_phone
from app.utils.excel import xlsx_response
from app.schemas import (
    CustomerCreate, CustomerUpdate, CustomerResponse, CustomerListResponse,
    CustomerTagCreate, CustomerTagResponse, FollowRecordCreate, FollowRecordResponse,
    TransferCustomerRequest, CustomerFilterParams
)
from app.schemas.customer import normalize_customer_status

router = APIRouter()

logger = logging.getLogger(__name__)

_CUSTOMER_LABELS: dict = {
    'name': '客户名称', 'type': '客户类型', 'level': '客户等级', 'status': '客户状态',
    'contact_name': '联系人', 'contact_phone': '联系电话', 'source': '来源',
    'owner_id': '负责人ID', 'is_in_pool': '是否公海', 'is_deleted': '是否删除',
    'remark': '备注', 'tag_ids': '标签ID列表',
}


from app.api.common import get_active_uid as get_current_user_id


@router.get("", response_model=dict)
async def get_customers(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    type: Optional[str] = Query(None, description="客户类型"),
    level: Optional[str] = Query(None, description="客户等级"),
    status: Optional[str] = Query(None, description="客户状态"),
    source: Optional[str] = Query(None, description="客户来源"),
    owner_id: Optional[int] = Query(None, description="负责人ID"),
    is_in_pool: Optional[int] = Query(None, description="是否在公海池"),
    tag_id: Optional[int] = Query(None, description="标签ID"),
    pool_group: Optional[str] = Query(None, description="所属公海分组"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取客户列表（支持标签、公海分组筛选）"""
    query = db.query(Customer).filter(Customer.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    # 公海客户无负责人（owner_id 为空），查询公海列表时不按负责人数据范围过滤，保证普通销售可领取
    if me and is_in_pool != 1:
        query = apply_data_scope(query, Customer, me)

    # 应用筛选条件
    if keyword:
        nk = norm_text(keyword)
        alias_ids = [r[0] for r in db.query(CustomerAlias.customer_id).filter(
            CustomerAlias.is_deleted == 0, CustomerAlias.norm_alias.contains(nk)).all()]
        conds = [
            Customer.name.contains(keyword),
            Customer.contact_name.contains(keyword),
            Customer.contact_phone.contains(keyword),
            Customer.norm_name.contains(nk),
        ]
        if alias_ids:
            conds.append(Customer.id.in_(alias_ids))
        query = query.filter(or_(*conds))
    if type:
        query = query.filter(Customer.type == type)
    if level:
        query = query.filter(Customer.level == level)
    if status:
        try:
            norm_status = normalize_customer_status(status)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if norm_status:
            query = query.filter(Customer.status == norm_status)
    if source:
        query = query.filter(Customer.source == source)
    if owner_id:
        query = query.filter(Customer.owner_id == owner_id)
    if is_in_pool is not None:
        query = query.filter(Customer.is_in_pool == is_in_pool)
    if tag_id is not None:
        query = query.filter(Customer.tags.any(CustomerTag.id == tag_id))
    if pool_group:
        query = query.filter(Customer.extra_json["pool_group"].as_string() == pool_group)

    # 统计总数
    total = query.count()
    
    # 分页
    customers = query.order_by(Customer.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for customer in customers:
        owner = None
        if customer.owner_id:
            owner_user = db.query(User).filter(User.id == customer.owner_id).first()
            if owner_user:
                owner = {"id": owner_user.id, "real_name": owner_user.real_name}
        
        tags = []
        for tag in customer.tags:
            tags.append({
                "id": tag.id,
                "name": tag.name,
                "color": tag.color
            })
        
        items.append({
            "id": customer.id,
            "customer_no": customer.customer_no,
            "name": customer.name,
            "contact_name": customer.contact_name,
            "contact_phone": customer.contact_phone,
            "contact_email": customer.contact_email,
            "type": customer.type,
            "level": customer.level,
            "status": customer.status,
            "source": customer.source,
            "owner": owner,
            "tags": tags,
            "is_in_pool": customer.is_in_pool,
            "extra_json": customer.extra_json or {},
            "pool_group": (customer.extra_json or {}).get('pool_group'),
            "pool_reason": customer.pool_reason,
            "last_follow_at": customer.last_follow_at,
            "next_follow_at": customer.next_follow_at,
            "created_at": customer.created_at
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
async def create_customer(
    data: CustomerCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建客户（强制查重：同名/别名/同手机号拦截并提示合并，不重复建档）"""
    name = (data.name or '').strip()
    if not name:
        raise HTTPException(status_code=400, detail="客户名称不能为空")
    norm = norm_text(name)
    phone_norm = norm_phone(data.contact_phone) if data.contact_phone else ''
    dup = db.query(Customer).filter(Customer.is_deleted == 0, Customer.norm_name == norm).first()
    if not dup:
        alias = db.query(CustomerAlias).filter(CustomerAlias.is_deleted == 0,
                                               CustomerAlias.norm_alias == norm).first()
        if alias:
            dup = db.query(Customer).filter(Customer.id == alias.customer_id, Customer.is_deleted == 0).first()
    if not dup and phone_norm:
        dup = db.query(Customer).filter(Customer.is_deleted == 0, Customer.parsed_phone == phone_norm).first()
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"客户已存在：{dup.name}（{dup.customer_no}，ID {dup.id}），请打开原档案或添加别名"
        )
    try:
        cust_status = normalize_customer_status(data.status) or 'lead'
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    customer_no = next_no(db, 'customer')
    me = db.query(User).filter(User.id == current_user_id).first()
    customer = Customer(
        customer_no=customer_no,
        name=name,
        norm_name=norm,
        parsed_phone=phone_norm or None,
        contact_name=data.contact_name,
        contact_phone=data.contact_phone,
        contact_email=data.contact_email,
        address=data.address,
        type=data.type,
        level=data.level,
        status=cust_status,
        source=data.source,
        industry=data.industry,
        scale=data.scale,
        remark=data.remark,
        extra_json=dict(data.extra_json or {}),
        owner_id=current_user_id,
        department_id=(getattr(data, 'department_id', None) or (me.dept_id if me else None)),
        created_by=current_user_id,
        updated_by=current_user_id
    )

    db.add(customer)
    db.flush()
    log_change(
        db, current_user_id, 'customers', 'CREATE',
        f"创建客户 {customer.name}（{customer.customer_no}）",
        before=None,
        after={'name': customer.name, 'type': customer.type, 'level': customer.level,
               'status': customer.status, 'contact_name': customer.contact_name,
               'contact_phone': customer.contact_phone, 'source': customer.source},
        labels=_CUSTOMER_LABELS,
    )
    db.commit()
    db.refresh(customer)
    
    # 添加标签关联
    if data.tag_ids:
        for tag_id in data.tag_ids:
            tag = db.query(CustomerTag).filter(CustomerTag.id == tag_id).first()
            if tag:
                customer.tags.append(tag)
        db.commit()
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": customer.id,
            "customer_no": customer.customer_no,
            "name": customer.name,
            "created_at": customer.created_at
        }
    }


@router.get("/export")
def export_customers(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    type: Optional[str] = Query(None, description="客户类型"),
    level: Optional[str] = Query(None, description="客户等级"),
    status: Optional[str] = Query(None, description="客户状态"),
    source: Optional[str] = Query(None, description="客户来源"),
    owner_id: Optional[int] = Query(None, description="负责人ID"),
    is_in_pool: Optional[int] = Query(None, description="是否在公海池"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """导出客户列表（xlsx，沿用列表筛选与数据范围）"""
    query = db.query(Customer).filter(Customer.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        query = apply_data_scope(query, Customer, me)
    if keyword:
        nk = norm_text(keyword)
        alias_ids = [r[0] for r in db.query(CustomerAlias.customer_id).filter(
            CustomerAlias.is_deleted == 0, CustomerAlias.norm_alias.contains(nk)).all()]
        conds = [
            Customer.name.contains(keyword),
            Customer.contact_name.contains(keyword),
            Customer.contact_phone.contains(keyword),
            Customer.norm_name.contains(nk),
        ]
        if alias_ids:
            conds.append(Customer.id.in_(alias_ids))
        query = query.filter(or_(*conds))
    if type:
        query = query.filter(Customer.type == type)
    if level:
        query = query.filter(Customer.level == level)
    if status:
        try:
            norm_status = normalize_customer_status(status)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if norm_status:
            query = query.filter(Customer.status == norm_status)
    if source:
        query = query.filter(Customer.source == source)
    if owner_id:
        query = query.filter(Customer.owner_id == owner_id)
    if is_in_pool is not None:
        query = query.filter(Customer.is_in_pool == is_in_pool)
    rows_data = query.order_by(Customer.created_at.desc()).limit(50000).all()
    owner_ids = {c.owner_id for c in rows_data if c.owner_id}
    owners = {}
    if owner_ids:
        owners = {u.id: (u.real_name or u.username) for u in db.query(User).filter(User.id.in_(owner_ids)).all()}
    type_map = {'enterprise': '企业', 'personal': '个人'}
    headers = ["客户编号", "客户名称", "类型", "等级", "状态", "来源", "主联系人", "联系电话", "邮箱",
               "负责人", "是否公海", "最近跟进时间", "创建时间", "备注"]
    rows = []
    for c in rows_data:
        rows.append([
            c.customer_no, c.name, type_map.get(c.type, c.type or ''), c.level or '', c.status or '',
            c.source or '', c.contact_name or '', c.contact_phone or '', c.contact_email or '',
            owners.get(c.owner_id, ''), '是' if c.is_in_pool else '否',
            d(c.last_follow_at), d(c.created_at), c.remark or '',
        ])
    return xlsx_response("客户列表", headers, rows, sheet_title="客户列表")


@router.get("/{customer_id}", response_model=dict)
async def get_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取客户详情"""
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    owner = None
    if customer.owner_id:
        owner_user = db.query(User).filter(User.id == customer.owner_id).first()
        if owner_user:
            owner = {"id": owner_user.id, "real_name": owner_user.real_name}
    
    tags = []
    for tag in customer.tags:
        tags.append({
            "id": tag.id,
            "name": tag.name,
            "color": tag.color
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": customer.id,
            "customer_no": customer.customer_no,
            "name": customer.name,
            "contact_name": customer.contact_name,
            "contact_phone": customer.contact_phone,
            "contact_email": customer.contact_email,
            "address": customer.address,
            "type": customer.type,
            "level": customer.level,
            "status": customer.status,
            "source": customer.source,
            "industry": customer.industry,
            "scale": customer.scale,
            "owner": owner,
            "tags": tags,
            "is_in_pool": customer.is_in_pool,
            "extra_json": customer.extra_json or {},
            "pool_group": (customer.extra_json or {}).get('pool_group'),
            "last_follow_at": customer.last_follow_at,
            "next_follow_at": customer.next_follow_at,
            "remark": customer.remark,
            "created_at": customer.created_at,
            "updated_at": customer.updated_at
        }
    }


@router.put("/{customer_id}", response_model=dict)
async def update_customer(
    customer_id: int,
    data: CustomerUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新客户"""
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    # 更新字段（status 先归一化为标准 5 值，未知非空状态返回 422）
    update_data = data.model_dump(exclude_unset=True)
    if 'status' in update_data:
        try:
            norm_status = normalize_customer_status(update_data['status'])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if norm_status is None:
            update_data.pop('status')
        else:
            update_data['status'] = norm_status

    # 处理标签与扩展字段（extra_json 浅合并，保留未提交的已有键）
    tag_ids = update_data.pop('tag_ids', None)
    incoming_extra = update_data.pop('extra_json', None)
    before_snap = {field: getattr(customer, field, None) for field in update_data}
    before_tags = sorted(t.id for t in (customer.tags or [])) if tag_ids is not None else None

    for field, value in update_data.items():
        if value is not None:
            setattr(customer, field, value)

    if incoming_extra is not None:
        before_snap['extra_json'] = dict(customer.extra_json or {})
        merged_extra = dict(customer.extra_json or {})
        merged_extra.update(incoming_extra)
        customer.extra_json = merged_extra

    customer.updated_by = current_user_id
    customer.updated_at = datetime.now()

    # 客户状态由非成交变为成交时，自动生成办案台账记录（已有台账或无法律类服务单时不建案）；
    # 用独立 savepoint 包裹子操作，自动建案失败只回滚该子操作，不影响客户更新本身
    previous_status = before_snap.get('status')
    if update_data.get('status') == 'deal' and previous_status != 'deal':
        from app.api.v1.ledger import auto_create_case_on_deal

        try:
            with db.begin_nested():
                auto_create_case_on_deal(db, customer, current_user_id)
        except (SQLAlchemyError, ValueError) as exc:
            logger.warning("客户成交自动生成办案台账失败（customer_id=%s）：%s",
                           customer.id, exc.__class__.__name__)

    # 更新标签
    if tag_ids is not None:
        customer.tags = []
        for tag_id in tag_ids:
            tag = db.query(CustomerTag).filter(CustomerTag.id == tag_id).first()
            if tag:
                customer.tags.append(tag)

    after_snap = {field: getattr(customer, field, None) for field in before_snap}
    if tag_ids is not None:
        before_snap['tag_ids'] = before_tags
        after_snap['tag_ids'] = sorted(t.id for t in (customer.tags or []))
    log_change(
        db, current_user_id, 'customers', 'UPDATE',
        f"修改客户 {customer.name}（{customer.customer_no}，ID {customer.id}）",
        before=before_snap, after=after_snap, labels=_CUSTOMER_LABELS,
    )

    db.commit()
    db.refresh(customer)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": customer.id,
            "updated_at": customer.updated_at
        }
    }


@router.delete("/{customer_id}", response_model=dict)
async def delete_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除客户"""
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    customer.is_deleted = 1
    customer.updated_by = current_user_id
    customer.updated_at = datetime.now()

    log_change(
        db, current_user_id, 'customers', 'DELETE',
        f"删除客户 {customer.name}（{customer.customer_no}，ID {customer.id}）",
        before={'name': customer.name, 'is_deleted': 0},
        after={'name': customer.name, 'is_deleted': 1}, labels=_CUSTOMER_LABELS,
    )
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


@router.post("/{customer_id}/transfer", response_model=dict)
async def transfer_customer(
    customer_id: int,
    data: TransferCustomerRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """转移客户"""
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    # 检查新负责人是否存在
    new_owner = db.query(User).filter(User.id == data.new_owner_id).first()
    if not new_owner:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新负责人不存在"
        )
    
    old_owner_id = customer.owner_id
    old_in_pool = customer.is_in_pool
    customer.owner_id = data.new_owner_id
    customer.is_in_pool = 0
    customer.updated_by = current_user_id
    customer.updated_at = datetime.now()

    log_change(
        db, current_user_id, 'customers', 'UPDATE',
        f"转移客户负责人：{customer.name}（{customer.customer_no}）",
        before={'owner_id': old_owner_id, 'is_in_pool': old_in_pool},
        after={'owner_id': customer.owner_id, 'is_in_pool': customer.is_in_pool},
        labels=_CUSTOMER_LABELS,
    )
    db.commit()
    
    return {
        "code": 200,
        "message": "转移成功",
        "data": {
            "id": customer.id,
            "new_owner_id": data.new_owner_id
        }
    }


@router.post("/{customer_id}/claim", response_model=dict)
async def claim_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """领取客户（从公海池）"""
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0,
        Customer.is_in_pool == 1
    ).first()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在或不在公海池"
        )
    
    old_owner_id = customer.owner_id
    customer.owner_id = current_user_id
    customer.is_in_pool = 0
    customer.updated_by = current_user_id
    customer.updated_at = datetime.now()

    log_change(
        db, current_user_id, 'customers', 'UPDATE',
        f"领取公海客户：{customer.name}（{customer.customer_no}）",
        before={'owner_id': old_owner_id, 'is_in_pool': 1},
        after={'owner_id': customer.owner_id, 'is_in_pool': 0},
        labels=_CUSTOMER_LABELS,
    )
    db.commit()
    
    return {
        "code": 200,
        "message": "领取成功",
        "data": {
            "id": customer.id,
            "owner_id": current_user_id
        }
    }


@router.put("/{customer_id}/return-to-pool", response_model=dict)
async def return_to_pool(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """退回公海池"""
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    old_owner_id = customer.owner_id
    old_in_pool = customer.is_in_pool
    customer.owner_id = None
    customer.is_in_pool = 1
    customer.pool_entered_at = datetime.now()
    customer.updated_by = current_user_id
    customer.updated_at = datetime.now()

    log_change(
        db, current_user_id, 'customers', 'UPDATE',
        f"退回客户到公海池：{customer.name}（{customer.customer_no}）",
        before={'owner_id': old_owner_id, 'is_in_pool': old_in_pool},
        after={'owner_id': None, 'is_in_pool': 1},
        labels=_CUSTOMER_LABELS,
    )
    db.commit()
    
    return {
        "code": 200,
        "message": "退回公海池成功",
        "data": {
            "id": customer.id
        }
    }


# 客户标签管理
@router.get("/tags/list", response_model=dict)
async def get_customer_tags(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取客户标签列表"""
    tags = db.query(CustomerTag).filter(
        CustomerTag.is_deleted == 0,
        CustomerTag.status == 1
    ).order_by(CustomerTag.sort_order).all()
    
    items = []
    for tag in tags:
        items.append({
            "id": tag.id,
            "name": tag.name,
            "color": tag.color,
            "description": tag.description,
            "sort_order": tag.sort_order
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": items
    }


@router.post("/tags", response_model=dict)
async def create_customer_tag(
    data: CustomerTagCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建客户标签"""
    # 检查标签名是否已存在
    existing = db.query(CustomerTag).filter(
        CustomerTag.name == data.name,
        CustomerTag.is_deleted == 0
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="标签名称已存在"
        )
    
    tag = CustomerTag(
        name=data.name,
        color=data.color,
        description=data.description
    )
    
    db.add(tag)
    db.commit()
    db.refresh(tag)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": tag.id,
            "name": tag.name
        }
    }
