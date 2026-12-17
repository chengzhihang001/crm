"""
角色管理Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class RoleBase(BaseModel):
    """角色基础信息"""
    name: str = Field(..., description="角色名称", max_length=50)
    description: Optional[str] = Field(None, description="角色描述", max_length=200)


class RoleCreate(RoleBase):
    """创建角色"""
    code: Optional[str] = Field(None, description="角色编码（留空自动生成）")
    data_scope: Optional[str] = Field('self', description="数据范围：self/dept/all")


class RoleUpdate(BaseModel):
    """更新角色"""
    name: Optional[str] = Field(None, description="角色名称", max_length=50)
    description: Optional[str] = Field(None, description="角色描述", max_length=200)
    data_scope: Optional[str] = Field(None, description="数据范围：self/dept/all")


class RoleResponse(RoleBase):
    """角色响应"""
    id: int = Field(..., description="角色ID")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class RoleListResponse(BaseModel):
    """角色列表响应"""
    items: List[RoleResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class RolePermissionUpdate(BaseModel):
    """角色权限更新"""
    permissions: List[str] = Field(..., description="权限列表")
