"""
用户管理路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from typing import Optional, List
from datetime import datetime

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token, get_password_hash
from app.models.user import User, Role
from app.schemas import (
    UserCreate, UserUpdate, UserResponse, UserListResponse,
    ResetPasswordRequest, UpdateStatusRequest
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
async def get_users(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    status: Optional[int] = Query(None, description="状态"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取用户列表"""
    query = db.query(User).filter(User.is_deleted == 0)
    
    # 应用筛选条件
    if keyword:
        query = query.filter(
            or_(
                User.username.contains(keyword),
                User.real_name.contains(keyword),
                User.email.contains(keyword)
            )
        )
    if status is not None:
        query = query.filter(User.status == status)
    
    # 统计总数
    total = query.count()
    
    # 分页
    users = query.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for user in users:
        items.append({
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "phone": user.phone,
            "real_name": user.real_name,
            "department": user.department,
            "position": user.position,
            "avatar": user.avatar,
            "status": user.status,
            "is_superuser": user.is_superuser,
            "dept_id": user.dept_id,
            "user_type": user.user_type,
            "partner_id": user.partner_id,
            "wecom_userid": user.wecom_userid,
            "roles": [{"id": r.id, "name": r.name} for r in (user.roles or []) if r.status == 1 and not r.is_deleted],
            "last_login_at": user.last_login_at,
            "created_at": user.created_at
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
async def create_user(
    data: UserCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建用户"""
    # 检查用户名是否已存在
    existing = db.query(User).filter(
        User.username == data.username,
        User.is_deleted == 0
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="用户名已存在"
        )
    
    # 检查邮箱是否已存在
    existing_email = db.query(User).filter(
        User.email == data.email,
        User.is_deleted == 0
    ).first()
    
    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="邮箱已存在"
        )
    
    # 创建用户
    user = User(
        username=data.username,
        email=data.email,
        phone=data.phone,
        password_hash=get_password_hash(data.password),
        real_name=data.real_name,
        department=data.department,
        position=data.position,
        avatar=data.avatar,
        status=data.status,
        is_superuser=data.is_superuser,
        dept_id=data.dept_id,
        user_type=data.user_type or 'staff',
        partner_id=data.partner_id,
        wecom_userid=data.wecom_userid,
        created_by=current_user_id,
        updated_by=current_user_id
    )
    if data.role_ids:
        user.roles = db.query(Role).filter(Role.id.in_(data.role_ids), Role.is_deleted == 0).all()
    
    db.add(user)
    db.commit()
    db.refresh(user)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": user.id,
            "username": user.username,
            "created_at": user.created_at
        }
    }


@router.get("/{user_id}", response_model=dict)
async def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取用户详情"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "phone": user.phone,
            "real_name": user.real_name,
            "department": user.department,
            "position": user.position,
            "avatar": user.avatar,
            "status": user.status,
            "is_superuser": user.is_superuser,
            "dept_id": user.dept_id,
            "user_type": user.user_type,
            "partner_id": user.partner_id,
            "wecom_userid": user.wecom_userid,
            "role_ids": [r.id for r in (user.roles or [])],
            "roles": [{"id": r.id, "name": r.name} for r in (user.roles or []) if r.status == 1 and not r.is_deleted],
            "last_login_at": user.last_login_at,
            "created_at": user.created_at,
            "updated_at": user.updated_at
        }
    }


@router.put("/{user_id}", response_model=dict)
async def update_user(
    user_id: int,
    data: UserUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新用户"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    # 更新字段
    update_data = data.model_dump(exclude_unset=True)
    role_ids = update_data.pop('role_ids', None)
    for field, value in update_data.items():
        if value is not None:
            setattr(user, field, value)
    if role_ids is not None:
        user.roles = db.query(Role).filter(Role.id.in_(role_ids), Role.is_deleted == 0).all()
    
    user.updated_by = current_user_id
    user.updated_at = datetime.now()
    
    db.commit()
    db.refresh(user)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": user.id,
            "updated_at": user.updated_at
        }
    }


@router.put("/{user_id}/reset-password", response_model=dict)
async def reset_password(
    user_id: int,
    data: ResetPasswordRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """重置密码"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    user.password_hash = get_password_hash(data.new_password)
    user.updated_by = current_user_id
    user.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "密码重置成功",
        "data": None
    }


@router.put("/{user_id}/status", response_model=dict)
async def update_user_status(
    user_id: int,
    data: UpdateStatusRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新用户状态"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    user.status = data.status
    user.updated_by = current_user_id
    user.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "状态更新成功",
        "data": {
            "id": user.id,
            "status": user.status
        }
    }


@router.delete("/{user_id}", response_model=dict)
async def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除用户"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    # 不能删除自己
    if user_id == current_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不能删除当前登录用户"
        )
    
    user.is_deleted = 1
    user.updated_by = current_user_id
    user.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }
