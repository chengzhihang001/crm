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
from app.api.common import get_active_uid, get_me, has_perm, log_change
from app.schemas import (
    UserCreate, UserUpdate, UserResponse, UserListResponse,
    ResetPasswordRequest, UpdateStatusRequest
)

router = APIRouter()

get_current_user_id = get_active_uid

_USER_LABELS: dict = {
    'username': '用户名', 'real_name': '真实姓名', 'email': '邮箱', 'phone': '手机号',
    'status': '账号状态', 'is_superuser': '是否超管', 'dept_id': '所属部门ID',
    'department': '部门', 'position': '职位', 'user_type': '账号类型',
    'is_deleted': '是否删除', 'role_ids': '角色ID列表',
}


def _user_safe_snapshot(user: User, fields: list[str]) -> dict:
    """提取用户指定字段的安全快照（仅白名单字段，绝不包含密码或密码哈希）。

    Args:
        user: 用户模型对象。
        fields: 需要提取的字段名列表。

    Returns:
        dict: 字段值快照。
    """
    return {k: getattr(user, k, None) for k in fields if k in _USER_LABELS and k != 'role_ids'}


def _role_permission_codes(role: Role) -> list[str]:
    """解析角色的权限点列表（兼容 JSON 列表与逗号分隔字符串）。

    Args:
        role: 角色对象。

    Returns:
        list[str]: 权限点编码列表。
    """
    perms = role.permissions
    if not perms:
        return []
    if isinstance(perms, str):
        return [x.strip() for x in perms.split(',') if x.strip()]
    return [str(x).strip() for x in perms if str(x).strip()]


def _can_grant_role(me: User, role: Role) -> bool:
    """判断当前用户是否有权分配该角色（非超管只能分配权限不超过自身的角色）。

    Args:
        me: 当前操作人。
        role: 待分配角色。

    Returns:
        bool: 可分配返回 True。
    """
    if me.is_superuser:
        return True
    for code in _role_permission_codes(role):
        if code == '*' or not has_perm(me, code):
            return False
    return True


def _ensure_roles_grantable(me: User, roles: list[Role]) -> None:
    """校验待分配角色均不超过当前用户授权范围，否则 403。"""
    for role in roles:
        if not _can_grant_role(me, role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"无权分配角色「{role.name}」（权限超出您的授权范围）"
            )


def _ensure_manageable(me: User, target: User) -> None:
    """校验当前用户有权管理目标账号：非超管不得操作超管或权限高于自己的账号。"""
    if me.is_superuser:
        return
    if target.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅超级管理员可操作超级管理员账号"
        )
    for role in (target.roles or []):
        if not _can_grant_role(me, role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权操作权限高于您的账号"
            )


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
    me: User = Depends(get_me)
):
    """创建用户（非超管不得创建超管账号，也不得分配权限超出自身的角色）"""
    # 仅超级管理员可创建超级管理员账号，防止提权
    if data.is_superuser and not me.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅超级管理员可创建超级管理员账号"
        )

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
        created_by=me.id,
        updated_by=me.id
    )
    if data.role_ids:
        roles = db.query(Role).filter(Role.id.in_(data.role_ids), Role.is_deleted == 0).all()
        _ensure_roles_grantable(me, roles)
        user.roles = roles
    
    db.add(user)
    db.flush()
    after_snap = _user_safe_snapshot(
        user, ['username', 'real_name', 'email', 'phone', 'status', 'is_superuser', 'dept_id', 'user_type']
    )
    after_snap['role_ids'] = sorted(r.id for r in (user.roles or []))
    log_change(
        db, me.id, 'users', 'CREATE',
        f"创建用户 {user.username}（{user.real_name or ''}，ID {user.id}）",
        before=None, after=after_snap, labels=_USER_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """更新用户（非超管不得操作超管账号，也不得分配权限超出自身的角色）"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )

    _ensure_manageable(me, user)
    
    # 更新字段
    update_data = data.model_dump(exclude_unset=True)
    role_ids = update_data.pop('role_ids', None)
    changed_fields = [k for k, v in update_data.items() if v is not None]
    before_snap = _user_safe_snapshot(user, changed_fields)
    before_roles = sorted(r.id for r in (user.roles or [])) if role_ids is not None else None

    for field, value in update_data.items():
        if value is not None:
            setattr(user, field, value)
    if role_ids is not None:
        roles = db.query(Role).filter(Role.id.in_(role_ids), Role.is_deleted == 0).all()
        _ensure_roles_grantable(me, roles)
        user.roles = roles

    user.updated_by = me.id
    user.updated_at = datetime.now()

    after_snap = _user_safe_snapshot(user, changed_fields)
    if role_ids is not None:
        before_snap['role_ids'] = before_roles
        after_snap['role_ids'] = sorted(r.id for r in (user.roles or []))
    log_change(
        db, me.id, 'users', 'UPDATE',
        f"更新用户 {user.username}（ID {user.id}）",
        before=before_snap, after=after_snap, labels=_USER_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """重置密码（非超管不得重置超管或权限高于自己的账号密码）"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )

    _ensure_manageable(me, user)
    
    user.password_hash = get_password_hash(data.new_password)
    user.updated_by = me.id
    user.updated_at = datetime.now()

    # 安全要求：重置密码仅记录动作本身，绝不传入密码明文或哈希快照
    log_change(
        db, me.id, 'users', 'UPDATE',
        f"重置用户 {user.username}（ID {user.id}）登录密码",
        before=None, after=None, labels=_USER_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """更新用户状态（非超管不得启停超管或权限高于自己的账号）"""
    user = db.query(User).filter(
        User.id == user_id,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )

    _ensure_manageable(me, user)
    
    before_status = user.status
    user.status = data.status
    user.updated_by = me.id
    user.updated_at = datetime.now()

    action_word = '启用' if user.status == 1 else ('禁用' if user.status == 0 else '变更状态')
    log_change(
        db, me.id, 'users', 'UPDATE',
        f"{action_word}用户 {user.username}（ID {user.id}）",
        before={'status': before_status}, after={'status': user.status},
        labels=_USER_LABELS,
    )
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
    me: User = Depends(get_me)
):
    """删除用户（非超管不得删除超管或权限高于自己的账号）"""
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
    if user_id == me.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不能删除当前登录用户"
        )

    _ensure_manageable(me, user)
    
    user.is_deleted = 1
    user.updated_by = me.id
    user.updated_at = datetime.now()

    log_change(
        db, me.id, 'users', 'DELETE',
        f"删除用户 {user.username}（ID {user.id}）",
        before={'username': user.username, 'is_deleted': 0},
        after={'username': user.username, 'is_deleted': 1},
        labels=_USER_LABELS,
    )
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }
