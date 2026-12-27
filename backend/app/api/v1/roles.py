"""
角色管理路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import Optional, List
from datetime import datetime

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.user import Role, User
from app.api.common import get_active_uid, get_me, has_perm, log_change
from app.schemas import RoleCreate, RoleUpdate, RoleResponse, RoleListResponse

router = APIRouter()

get_current_user_id = get_active_uid

_ROLE_LABELS: dict = {
    'name': '角色名称', 'code': '角色编码', 'description': '角色描述',
    'data_scope': '数据范围', 'permissions': '权限列表', 'is_deleted': '是否删除',
}

_SCOPE_RANK = {'self': 0, 'dept': 1, 'all': 2}


def _role_permission_codes(role: Role) -> list[str]:
    """解析角色权限点列表（兼容 JSON 列表与逗号分隔字符串）。"""
    perms = role.permissions
    if not perms:
        return []
    if isinstance(perms, str):
        return [x.strip() for x in perms.split(',') if x.strip()]
    return [str(x).strip() for x in perms if str(x).strip()]


def _my_scope_rank(me: User) -> int:
    """当前用户拥有的最大数据范围等级（self=0/dept=1/all=2）。"""
    if me.is_superuser:
        return _SCOPE_RANK['all']
    roles = [r for r in (me.roles or []) if r.status == 1 and not r.is_deleted]
    return max((_SCOPE_RANK.get(r.data_scope or 'self', 0) for r in roles), default=0)


def _ensure_scope_grantable(me: User, scope: str) -> None:
    """非超管不得授予超出自身范围的数据范围。"""
    if _SCOPE_RANK.get(scope or 'self', 0) > _my_scope_rank(me):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权授予超出自身范围的数据范围"
        )


def _ensure_permissions_grantable(me: User, codes: list[str]) -> None:
    """非超管不得授予超出自身权限范围的权限点（含通配符 *）。"""
    if me.is_superuser:
        return
    for code in codes:
        if code == '*' or not has_perm(me, code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"无权授予超出自身范围的权限点：{code}"
            )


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
    me: User = Depends(get_me)
):
    """创建角色（非超管不得创建数据范围超出自身的角色）"""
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
    _ensure_scope_grantable(me, scope)
    role = Role(
        name=data.name,
        code=code,
        description=data.description,
        data_scope=scope,
        permissions=[],
    )
    
    db.add(role)
    db.flush()
    log_change(
        db, me.id, 'roles', 'CREATE',
        f"新增角色 {role.name}（编码 {role.code}，ID {role.id}）",
        before=None,
        after={'name': role.name, 'code': role.code, 'data_scope': role.data_scope,
               'description': role.description, 'permissions': []},
        labels=_ROLE_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """更新角色（非超管不得修改权限超出自身范围的角色或授予更大数据范围）"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    if not me.is_superuser:
        _ensure_permissions_grantable(me, _role_permission_codes(role))

    before_snap = {'name': role.name, 'description': role.description, 'data_scope': role.data_scope}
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
        _ensure_scope_grantable(me, scope)
        role.data_scope = scope
    
    role.updated_at = datetime.now()
    after_snap = {'name': role.name, 'description': role.description, 'data_scope': role.data_scope}
    log_change(
        db, me.id, 'roles', 'UPDATE',
        f"修改角色 {role.name}（ID {role.id}）",
        before=before_snap, after=after_snap, labels=_ROLE_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """删除角色（非超管不得删除权限超出自身范围的角色）"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    if not me.is_superuser:
        _ensure_permissions_grantable(me, _role_permission_codes(role))
    
    role.is_deleted = 1
    role.updated_at = datetime.now()
    log_change(
        db, me.id, 'roles', 'DELETE',
        f"删除角色 {role.name}（ID {role.id}）",
        before={'name': role.name, 'is_deleted': 0},
        after={'name': role.name, 'is_deleted': 1},
        labels=_ROLE_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """更新角色权限（非超管只能授予自身已拥有且范围不超过自身的权限）"""
    role = db.query(Role).filter(Role.id == role_id, Role.is_deleted == 0).first()
    
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="角色不存在"
        )
    
    permissions = data.get('permissions', [])
    if isinstance(permissions, str):
        permissions = [x.strip() for x in permissions.split(',') if x.strip()]
    permissions = [str(x).strip() for x in permissions if str(x).strip()]
    _ensure_permissions_grantable(me, permissions)
    if not me.is_superuser:
        _ensure_permissions_grantable(me, _role_permission_codes(role))
    before_snap = {'permissions': _role_permission_codes(role), 'data_scope': role.data_scope}
    role.permissions = list(permissions)
    if 'data_scope' in data and data['data_scope'] in ('self', 'dept', 'all'):
        _ensure_scope_grantable(me, data['data_scope'])
        role.data_scope = data['data_scope']
    role.updated_at = datetime.now()
    after_snap = {'permissions': list(permissions), 'data_scope': role.data_scope}
    log_change(
        db, me.id, 'roles', 'UPDATE',
        f"修改角色权限点与数据范围：{role.name}（ID {role.id}）",
        before=before_snap, after=after_snap, labels=_ROLE_LABELS,
    )
    db.commit()
    
    return {
        "code": 200,
        "message": "权限更新成功",
        "data": {
            "role_id": role_id,
            "permissions": permissions
        }
    }
