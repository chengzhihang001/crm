"""
认证路由
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from datetime import timedelta
from typing import Optional

from app.core.database import get_db
from app.core.security import (
    verify_password, 
    create_access_token, 
    create_refresh_token,
    decode_token,
    get_password_hash,
    oauth2_scheme
)
from app.models.user import User
from app.api.common import effective_permissions
from app.schemas import LoginRequest, LoginResponse, RefreshTokenRequest, ChangePasswordRequest

router = APIRouter()


@router.post("/login", response_model=dict)
async def login(
    username: str = None,
    password: str = None,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """用户登录"""
    # 优先使用表单数据，如果没有则使用查询参数
    login_username = form_data.username if form_data.username else username
    login_password = form_data.password if form_data.password else password
    
    if not login_username or not login_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户名和密码不能为空"
        )
    
    # 查询用户
    user = db.query(User).filter(
        User.username == login_username,
        User.is_deleted == 0
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # 验证密码
    if not verify_password(login_password, user.password_hash):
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
async def refresh_token(refresh_token: str, db: Session = Depends(get_db)):
    """刷新令牌"""
    payload = decode_token(refresh_token)
    if not payload or payload.get("type") != "refresh":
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
    """修改密码"""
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
    
    # 验证旧密码
    if not verify_password(data.old_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="旧密码错误"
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
async def logout(token: str = Depends(oauth2_scheme)):
    """用户登出"""
    # TODO: 将token加入黑名单
    return {
        "code": 200,
        "message": "登出成功",
        "data": None
    }
