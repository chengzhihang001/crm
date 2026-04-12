"""
客户相关Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class CustomerTagBase(BaseModel):
    """客户标签基础"""
    name: str = Field(..., description="标签名称")
    color: str = Field(default="#1890ff", description="标签颜色")
    description: Optional[str] = Field(None, description="标签描述")


class CustomerTagCreate(CustomerTagBase):
    """创建客户标签"""
    pass


class CustomerTagResponse(CustomerTagBase):
    """客户标签响应"""
    id: int = Field(..., description="标签ID")
    sort_order: int = Field(default=0, description="排序顺序")
    status: int = Field(default=1, description="状态")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class CustomerBase(BaseModel):
    """客户基础信息"""
    name: str = Field(..., description="客户名称", max_length=100)
    contact_name: Optional[str] = Field(None, description="联系人姓名", max_length=50)
    contact_phone: Optional[str] = Field(None, description="联系人手机", max_length=20)
    contact_email: Optional[str] = Field(None, description="联系人邮箱", max_length=100)
    address: Optional[str] = Field(None, description="地址", max_length=255)
    type: str = Field(..., description="类型：enterprise-企业，individual-个人")
    level: str = Field(default="C", description="等级：A/B/C")
    status: str = Field(default="potential", description="状态：potential-潜在客户，following-跟进中，cooperating-合作中，lost-已流失")
    source: Optional[str] = Field(None, description="来源")
    industry: Optional[str] = Field(None, description="所属行业")
    scale: Optional[str] = Field(None, description="企业规模")
    remark: Optional[str] = Field(None, description="备注")


class CustomerCreate(CustomerBase):
    """创建客户"""
    tag_ids: Optional[List[int]] = Field(None, description="标签ID列表")


class CustomerUpdate(BaseModel):
    """更新客户"""
    name: Optional[str] = Field(None, description="客户名称", max_length=100)
    contact_name: Optional[str] = Field(None, description="联系人姓名", max_length=50)
    contact_phone: Optional[str] = Field(None, description="联系人手机", max_length=20)
    contact_email: Optional[str] = Field(None, description="联系人邮箱", max_length=100)
    address: Optional[str] = Field(None, description="地址", max_length=255)
    type: Optional[str] = Field(None, description="类型")
    level: Optional[str] = Field(None, description="等级")
    status: Optional[str] = Field(None, description="状态")
    source: Optional[str] = Field(None, description="来源")
    industry: Optional[str] = Field(None, description="所属行业")
    scale: Optional[str] = Field(None, description="企业规模")
    remark: Optional[str] = Field(None, description="备注")
    tag_ids: Optional[List[int]] = Field(None, description="标签ID列表")


class OwnerInfo(BaseModel):
    """负责人信息"""
    id: int = Field(..., description="用户ID")
    real_name: str = Field(..., description="真实姓名")


class CustomerResponse(CustomerBase):
    """客户响应"""
    id: int = Field(..., description="客户ID")
    customer_no: str = Field(..., description="客户编号")
    owner: Optional[OwnerInfo] = Field(None, description="负责人")
    tags: List[CustomerTagResponse] = Field(default=[], description="标签列表")
    is_in_pool: int = Field(default=0, description="是否在公海池")
    last_follow_at: Optional[datetime] = Field(None, description="最后跟进时间")
    next_follow_at: Optional[datetime] = Field(None, description="下次跟进时间")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class CustomerListResponse(BaseModel):
    """客户列表响应"""
    items: List[CustomerResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class TransferCustomerRequest(BaseModel):
    """转移客户请求"""
    new_owner_id: int = Field(..., description="新负责人ID")


class FollowRecordBase(BaseModel):
    """跟进记录基础"""
    follow_type: str = Field(..., description="跟进类型：phone-电话，visit-拜访，email-邮件，wechat-微信，other-其他")
    follow_content: str = Field(..., description="跟进内容")
    follow_result: Optional[str] = Field(None, description="跟进结果")
    next_follow_at: Optional[datetime] = Field(None, description="下次跟进时间")
    next_follow_content: Optional[str] = Field(None, description="下次跟进计划")


class FollowRecordCreate(FollowRecordBase):
    """创建跟进记录"""
    pass


class FollowRecordResponse(FollowRecordBase):
    """跟进记录响应"""
    id: int = Field(..., description="记录ID")
    customer_id: int = Field(..., description="客户ID")
    created_by: Optional[int] = Field(None, description="创建人ID")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class CustomerFilterParams(BaseModel):
    """客户筛选参数"""
    keyword: Optional[str] = Field(None, description="关键词搜索")
    type: Optional[str] = Field(None, description="客户类型")
    level: Optional[str] = Field(None, description="客户等级")
    status: Optional[str] = Field(None, description="客户状态")
    source: Optional[str] = Field(None, description="客户来源")
    owner_id: Optional[int] = Field(None, description="负责人ID")
    is_in_pool: Optional[int] = Field(None, description="是否在公海池")
    tag_id: Optional[int] = Field(None, description="标签ID")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")


class FollowRecordBase(BaseModel):
    """跟进记录基础"""
    follow_type: str = Field(..., description="跟进类型：phone-电话，visit-拜访，email-邮件，wechat-微信，other-其他")
    follow_content: str = Field(..., description="跟进内容")
    follow_result: Optional[str] = Field(None, description="跟进结果")
    next_follow_at: Optional[datetime] = Field(None, description="下次跟进时间")
    next_follow_content: Optional[str] = Field(None, description="下次跟进计划")


class FollowRecordCreate(FollowRecordBase):
    """创建跟进记录"""
    pass


class FollowRecordCreatorInfo(BaseModel):
    """跟进记录创建人信息"""
    id: int = Field(..., description="用户ID")
    real_name: str = Field(..., description="真实姓名")


class FollowRecordResponse(FollowRecordBase):
    """跟进记录响应"""
    id: int = Field(..., description="记录ID")
    customer_id: int = Field(..., description="客户ID")
    creator: Optional[FollowRecordCreatorInfo] = Field(None, description="创建人")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class FollowRecordListResponse(BaseModel):
    """跟进记录列表响应"""
    items: List[FollowRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
