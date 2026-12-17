"""
跟进记录路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional, List
from datetime import datetime

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.follow_record import FollowRecord
from app.models.customer import Customer
from app.models.user import User
from app.api.common import check_scope_by_uid
from app.schemas import (
    FollowRecordCreate, FollowRecordResponse, FollowRecordListResponse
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


@router.get("/customer/{customer_id}", response_model=dict)
async def get_follow_records(
    customer_id: int,
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取客户的跟进记录列表"""
    check_scope_by_uid(db, current_user_id, 'customer',
                       db.query(Customer).filter(Customer.id == customer_id).first(), '客户')
    query = db.query(FollowRecord).filter(
        FollowRecord.customer_id == customer_id,
        FollowRecord.is_deleted == 0
    )
    
    # 统计总数
    total = query.count()
    
    # 分页
    records = query.order_by(FollowRecord.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for record in records:
        creator = None
        if record.created_by:
            creator_user = db.query(User).filter(User.id == record.created_by).first()
            if creator_user:
                creator = {"id": creator_user.id, "real_name": creator_user.real_name}
        
        items.append({
            "id": record.id,
            "customer_id": record.customer_id,
            "follow_type": record.follow_type,
            "follow_content": record.follow_content,
            "follow_result": record.follow_result,
            "next_follow_at": record.next_follow_at,
            "next_follow_content": record.next_follow_content,
            "creator": creator,
            "created_at": record.created_at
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


@router.post("/customer/{customer_id}", response_model=dict)
async def create_follow_record(
    customer_id: int,
    data: FollowRecordCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建跟进记录"""
    # 检查客户是否存在
    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.is_deleted == 0
    ).first()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    check_scope_by_uid(db, current_user_id, 'customer', customer, '客户')
    
    # 创建跟进记录
    record = FollowRecord(
        customer_id=customer_id,
        follow_type=data.follow_type,
        follow_content=data.follow_content,
        follow_result=data.follow_result,
        next_follow_at=data.next_follow_at,
        next_follow_content=data.next_follow_content,
        created_by=current_user_id
    )
    
    db.add(record)
    
    # 更新客户的最后跟进时间和下次跟进时间
    customer.last_follow_at = datetime.now()
    if data.next_follow_at:
        customer.next_follow_at = data.next_follow_at
    
    db.commit()
    db.refresh(record)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": record.id,
            "customer_id": record.customer_id,
            "created_at": record.created_at
        }
    }


@router.get("/{record_id}", response_model=dict)
async def get_follow_record(
    record_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取跟进记录详情"""
    record = db.query(FollowRecord).filter(
        FollowRecord.id == record_id,
        FollowRecord.is_deleted == 0
    ).first()
    
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="跟进记录不存在"
        )
    check_scope_by_uid(db, current_user_id, 'customer',
                       db.query(Customer).filter(Customer.id == record.customer_id).first(), '客户')
    
    creator = None
    if record.created_by:
        creator_user = db.query(User).filter(User.id == record.created_by).first()
        if creator_user:
            creator = {"id": creator_user.id, "real_name": creator_user.real_name}
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": record.id,
            "customer_id": record.customer_id,
            "follow_type": record.follow_type,
            "follow_content": record.follow_content,
            "follow_result": record.follow_result,
            "next_follow_at": record.next_follow_at,
            "next_follow_content": record.next_follow_content,
            "creator": creator,
            "created_at": record.created_at
        }
    }


@router.delete("/{record_id}", response_model=dict)
async def delete_follow_record(
    record_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除跟进记录"""
    record = db.query(FollowRecord).filter(
        FollowRecord.id == record_id,
        FollowRecord.is_deleted == 0
    ).first()
    
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="跟进记录不存在"
        )
    check_scope_by_uid(db, current_user_id, 'customer',
                       db.query(Customer).filter(Customer.id == record.customer_id).first(), '客户')
    
    record.is_deleted = 1
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }
