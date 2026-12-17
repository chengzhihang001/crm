"""
角色管理路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import Optional, List
from datetime import datetime

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.user import Role
from app.schemas import RoleCreate, RoleUpdate, RoleResponse, RoleListResponse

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
async def get_roles(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取角色列表"""
    query = db.query(Role).filter(Role.is_deleted == 0)
    
    total = query.count()
    roles = query.order_by(Role.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    items = []
    for role in roles:
        items.append({
            "id": role.id,
            "name": role.name,
            "code": role.code,
            "description": role.description,
            "data_scope": role.data_scope,
            "created_at": role.created_at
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
async def create_role(
    data: RoleCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建角色"""
    # 检查角色名是否已存在
    existing = db.query(Role).filter(Role.name == data.name, Role.is_deleted == 0).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="角色名称已存在"
        )
    
    code = (getattr(data, 'code', None) or '').strip()
    if code:
        if db.query(Role).filter(Role.code == code, Role.is_deleted == 0).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="角色编码已存在")
    else:
        code = 'role_%s' % int(datetime.now().timestamp() * 1000)
        while db.query(Role).filter(Role.code == code, Role.is_deleted == 0).first():
            code = 'role_%s' % int(datetime.now().timestamp() * 1000)
    scope = getattr(data, 'data_scope', 'self') or 'self'
    if scope not in ('self', 'dept', 'all'):
        scope = 'self'
    role = Role(
        name=data.name,
        code=code,
        description=data.description,
        data_scope=scope,
        permissions=[],
    )
    
    db.add(role)
    db.commit()
    db.refresh(role)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": role.id,
            "name": role.name,
            "code": role.code,
            "data_scope": role.data_scope,
            "created_at": role.created_at
        }
    }


@router.get("/{role_id}", response_model=dict)
async def get_role(
    role_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取角色详情"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": role.id,
            "name": role.name,
            "code": role.code,
            "description": role.description,
            "data_scope": role.data_scope,
            "created_at": role.created_at
        }
    }


@router.put("/{role_id}", response_model=dict)
async def update_role(
    role_id: int,
    data: RoleUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新角色"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    
    # 检查角色名是否冲突
    if data.name and data.name != role.name:
        existing = db.query(Role).filter(Role.name == data.name, Role.is_deleted == 0).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="角色名称已存在"
            )
        role.name = data.name
    
    if data.description is not None:
        role.description = data.description
    scope = getattr(data, 'data_scope', None)
    if scope in ('self', 'dept', 'all'):
        role.data_scope = scope
    
    role.updated_at = datetime.now()
    db.commit()
    db.refresh(role)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": role.id,
            "name": role.name,
            "data_scope": role.data_scope,
            "updated_at": role.updated_at
        }
    }


@router.delete("/{role_id}", response_model=dict)
async def delete_role(
    role_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除角色"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    
    role.is_deleted = 1
    role.updated_at = datetime.now()
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


@router.get("/{role_id}/permissions", response_model=dict)
async def get_role_permissions(
    role_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取角色权限"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    
    # 解析权限（JSON 列可能是列表或逗号分隔字符串）
    permissions = []
    if role.permissions:
        if isinstance(role.permissions, str):
            permissions = [x.strip() for x in role.permissions.split(',') if x.strip()]
        elif isinstance(role.permissions, list):
            permissions = role.permissions
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "role_id": role_id,
            "permissions": permissions
        }
    }


@router.put("/{role_id}/permissions", response_model=dict)
async def update_role_permissions(
    role_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新角色权限"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    
    permissions = data.get('permissions', [])
    if isinstance(permissions, str):
        permissions = [x.strip() for x in permissions.split(',') if x.strip()]
    role.permissions = list(permissions)
    if 'data_scope' in data and data['data_scope'] in ('self', 'dept', 'all'):
        role.data_scope = data['data_scope']
    role.updated_at = datetime.now()
    db.commit()
    
    return {
        "code": 200,
        "message": "权限更新成功",
        "data": {
            "role_id": role_id,
            "permissions": permissions
        }
    }
