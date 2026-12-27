"""
认证路由：登录（含失败限流）、刷新令牌（单次轮换）、登出（令牌吊销）、当前用户、修改密码
"""
import threading
import time
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    oauth2_scheme,
    revoke_token,
    verify_password,
)
from app.models.user import User
from app.api.common import effective_permissions
from app.schemas import LoginRequest, LoginResponse, RefreshTokenRequest, ChangePasswordRequest
from app.schemas.auth import LogoutRequest

router = APIRouter()

# 登录失败限流参数：15 分钟内连续失败 5 次 → 锁定 15 分钟（内存实现，单进程有效）
_LOGIN_MAX_FAILS = 5
_LOGIN_WINDOW_SECONDS = 15 * 60
_LOGIN_LOCK_SECONDS = 15 * 60
_login_guard = threading.Lock()
_login_failures: dict[str, dict] = {}


def _login_key(username: str, request: Request) -> str:
    """生成登录限流键：用户名 + 客户端 IP。

    Args:
        username: 登录用户名。
        request: 当前请求对象。

    Returns:
        str: 限流键。
    """
    ip = request.client.host if request.client else ""
    return f"{(username or '').strip().lower()}|{ip}"


def _login_lock_remaining(key: str) -> int:
    """查询限流键剩余锁定秒数，0 表示未锁定。

    Args:
        key: 限流键。

    Returns:
        int: 剩余锁定秒数。
    """
    now = time.time()
    with _login_guard:
        rec = _login_failures.get(key)
        if not rec:
            return 0
        lock_until = float(rec.get("lock_until") or 0)
        if lock_until > now:
            return int(lock_until - now) + 1
        if lock_until or now - float(rec.get("first") or now) > _LOGIN_WINDOW_SECONDS:
            _login_failures.pop(key, None)
        return 0


def _record_login_failure(key: str) -> None:
    """记录一次登录失败，达到阈值后锁定。

    Args:
        key: 限流键。
    """
    now = time.time()
    with _login_guard:
        rec = _login_failures.get(key)
        if not rec or now - float(rec.get("first") or now) > _LOGIN_WINDOW_SECONDS:
            rec = {"count": 0, "first": now, "lock_until": 0.0}
        rec["count"] = int(rec.get("count") or 0) + 1
        if rec["count"] >= _LOGIN_MAX_FAILS:
            rec["lock_until"] = now + _LOGIN_LOCK_SECONDS
            rec["count"] = 0
            rec["first"] = now
        _login_failures[key] = rec


def _clear_login_failures(key: str) -> None:
    """登录成功后清空失败记录。

    Args:
        key: 限流键。
    """
    with _login_guard:
        _login_failures.pop(key, None)


@router.post("/login", response_model=dict)
async def login(
    request: Request,
    username: str = None,
    password: str = None,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """用户登录（连续失败 5 次锁定 15 分钟）"""
    # 优先使用表单数据，如果没有则使用查询参数
    login_username = form_data.username if form_data.username else username
    login_password = form_data.password if form_data.password else password

    if not login_username or not login_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户名和密码不能为空"
        )

    limit_key = _login_key(login_username, request)
    if _login_lock_remaining(limit_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录失败次数过多，请 15 分钟后再试"
        )

    # 查询用户
    user = db.query(User).filter(
        User.username == login_username,
        User.is_deleted == 0
    ).first()

    if not user:
        _record_login_failure(limit_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 验证密码
    if not verify_password(login_password, user.password_hash):
        _record_login_failure(limit_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 检查用户状态
    if user.status != 1:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="用户已被禁用"
        )

    _clear_login_failures(limit_key)

    # 创建令牌
    access_token = create_access_token(data={"sub": str(user.id)})
    refresh_token = create_refresh_token(data={"sub": str(user.id)})

    return {
        "code": 200,
        "message": "登录成功",
        "data": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": 900
        }
    }


@router.post("/refresh", response_model=dict)
async def refresh_token(data: RefreshTokenRequest, db: Session = Depends(get_db)):
    """刷新令牌（仅接受 refresh 类型令牌，刷新后旧令牌立即失效）"""
    payload = decode_token(data.refresh_token, expected_type="refresh")
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的刷新令牌"
        )

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id, User.is_deleted == 0).first()

    if not user or user.status != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在或已被禁用"
        )

    # 轮换：旧刷新令牌立即吊销，防止重复使用
    revoke_token(data.refresh_token, expected_type="refresh")

    # 创建新令牌
    access_token = create_access_token(data={"sub": str(user.id)})
    new_refresh_token = create_refresh_token(data={"sub": str(user.id)})

    return {
        "code": 200,
        "message": "刷新成功",
        "data": {
            "access_token": access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer",
            "expires_in": 900
        }
    }


@router.get("/me", response_model=dict)
async def get_current_user_info(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
):
    """获取当前用户信息"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的令牌"
        )

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id, User.is_deleted == 0).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    if user.status != 1:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="用户已被禁用"
        )

    role_list = [r for r in (user.roles or []) if r.status == 1 and not r.is_deleted]
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "phone": user.phone,
            "real_name": user.real_name,
            "avatar": user.avatar,
            "department": user.department,
            "position": user.position,
            "is_superuser": user.is_superuser,
            "user_type": user.user_type,
            "partner_id": user.partner_id,
            "dept_id": user.dept_id,
            "wecom_userid": user.wecom_userid,
            "roles": [{"id": r.id, "name": r.name, "code": r.code, "data_scope": r.data_scope}
                      for r in role_list],
            # 权限点列表；None 表示超级管理员不受限，[] 表示未分配任何权限
            "permissions": effective_permissions(user),
        }
    }


@router.put("/password", response_model=dict)
async def change_password(
    data: ChangePasswordRequest,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
):
    """修改密码（新密码需至少 8 位且包含字母和数字，且不能与旧密码相同）"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的令牌"
        )

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id, User.is_deleted == 0).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    if user.status != 1:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="用户已被禁用"
        )

    # 验证旧密码
    if not verify_password(data.old_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="旧密码错误"
        )
    if data.new_password == data.old_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新密码不能与旧密码相同"
        )

    # 更新密码
    user.password_hash = get_password_hash(data.new_password)
    db.commit()

    return {
        "code": 200,
        "message": "密码修改成功",
        "data": None
    }


@router.post("/logout", response_model=dict)
async def logout(
    token: str = Depends(oauth2_scheme),
    data: Optional[LogoutRequest] = Body(default=None)
):
    """用户登出：将当前访问令牌（及可选的刷新令牌）加入吊销黑名单"""
    revoke_token(token, expected_type="access")
    if data and data.refresh_token:
        revoke_token(data.refresh_token, expected_type="refresh")
    return {
        "code": 200,
        "message": "登出成功",
        "data": None
    }
