"""
用户相关Schema
"""
from pydantic import BaseModel, Field, EmailStr, field_validator
from typing import Optional, List
from datetime import datetime

from app.schemas.auth import validate_password_strength


class UserBase(BaseModel):
    """用户基础信息"""
    username: str = Field(..., description="用户名")
    email: EmailStr = Field(..., description="邮箱")
    phone: Optional[str] = Field(None, description="手机号")
    real_name: Optional[str] = Field(None, description="真实姓名")
    department: Optional[str] = Field(None, description="部门")
    position: Optional[str] = Field(None, description="职位")
    avatar: Optional[str] = Field(None, description="头像URL")
    status: int = Field(default=1, description="状态：0-禁用，1-启用")
    is_superuser: int = Field(default=0, description="是否超级管理员")


class UserCreate(UserBase):
    """创建用户"""
    password: str = Field(..., description="密码（至少8位，含字母和数字）", min_length=8)
    role_ids: Optional[List[int]] = Field(None, description="角色ID列表")
    dept_id: Optional[int] = Field(None, description="部门ID")
    user_type: Optional[str] = Field("staff", description="账号类型：staff/referrer")
    partner_id: Optional[int] = Field(None, description="介绍人关联合作方ID")
    wecom_userid: Optional[str] = Field(None, description="企业微信UserID")

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        """校验初始密码强度。"""
        return validate_password_strength(value)


class UserUpdate(BaseModel):
    """更新用户"""
    email: Optional[EmailStr] = Field(None, description="邮箱")
    phone: Optional[str] = Field(None, description="手机号")
    real_name: Optional[str] = Field(None, description="真实姓名")
    department: Optional[str] = Field(None, description="部门")
    position: Optional[str] = Field(None, description="职位")
    avatar: Optional[str] = Field(None, description="头像URL")
    status: Optional[int] = Field(None, description="状态")
    role_ids: Optional[List[int]] = Field(None, description="角色ID列表")
    dept_id: Optional[int] = Field(None, description="部门ID")
    user_type: Optional[str] = Field(None, description="账号类型：staff/referrer")
    partner_id: Optional[int] = Field(None, description="介绍人关联合作方ID")
    wecom_userid: Optional[str] = Field(None, description="企业微信UserID")


class UserResponse(UserBase):
    """用户响应"""
    id: int = Field(..., description="用户ID")
    last_login_at: Optional[datetime] = Field(None, description="最后登录时间")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class UserDetailResponse(UserResponse):
    """用户详情响应"""
    roles: List[dict] = Field(default=[], description="角色列表")
    permissions: List[str] = Field(default=[], description="权限列表")


class UserListResponse(BaseModel):
    """用户列表响应"""
    items: List[UserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ResetPasswordRequest(BaseModel):
    """重置密码请求"""
    new_password: str = Field(..., description="新密码（至少8位，含字母和数字）", min_length=8)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        """校验新密码强度。"""
        return validate_password_strength(value)


class UpdateStatusRequest(BaseModel):
    """更新状态请求"""
    status: int = Field(..., description="状态：0-禁用，1-启用")
