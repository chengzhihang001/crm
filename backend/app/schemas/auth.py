"""
认证相关Schema
"""
import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator


def validate_password_strength(value: str) -> str:
    """校验密码强度：至少 8 位，且同时包含字母与数字。

    Args:
        value: 明文密码。

    Returns:
        str: 校验通过的密码。

    Raises:
        ValueError: 长度不足或字符组成不符合要求。
    """
    if not isinstance(value, str) or len(value) < 8:
        raise ValueError("密码长度至少 8 位")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("密码必须同时包含字母和数字")
    return value


class LoginRequest(BaseModel):
    """登录请求"""
    username: str = Field(..., description="用户名")
    password: str = Field(..., description="密码")


class LoginResponse(BaseModel):
    """登录响应数据"""
    access_token: str = Field(..., description="访问令牌")
    refresh_token: str = Field(..., description="刷新令牌")
    token_type: str = Field(default="bearer", description="令牌类型")
    expires_in: int = Field(..., description="过期时间（秒）")


class TokenData(BaseModel):
    """令牌数据"""
    user_id: Optional[int] = None
    username: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    """修改密码请求"""
    old_password: str = Field(..., description="旧密码")
    new_password: str = Field(..., description="新密码（至少8位，含字母和数字）", min_length=8)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        """校验新密码强度。"""
        return validate_password_strength(value)


class RefreshTokenRequest(BaseModel):
    """刷新令牌请求"""
    refresh_token: str = Field(..., description="刷新令牌")


class LogoutRequest(BaseModel):
    """登出请求（可选携带刷新令牌一并吊销）"""
    refresh_token: Optional[str] = Field(None, description="刷新令牌")
