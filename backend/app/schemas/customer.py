"""
客户相关Schema
"""
from pydantic import BaseModel, Field, field_validator
from typing import Any, Dict, Optional, List
from datetime import datetime

# 客户标准状态（5 值）及中文名称
CUSTOMER_STATUSES: tuple[str, ...] = ("lead", "intentional", "negotiating", "deal", "lost")
CUSTOMER_STATUS_LABELS: dict[str, str] = {
    "lead": "线索",
    "intentional": "意向",
    "negotiating": "洽谈",
    "deal": "成交",
    "lost": "流失",
}
# 历史兼容别名 → 标准状态映射
CUSTOMER_STATUS_ALIASES: dict[str, str] = {
    "potential": "lead",
    "following": "intentional",
    "cooperating": "deal",
}


def normalize_customer_status(value: Optional[str]) -> Optional[str]:
    """归一化客户状态值。

    标准 5 值（lead/intentional/negotiating/deal/lost）原样返回；
    历史别名 potential→lead、following→intentional、cooperating→deal 映射为标准值；
    None 或纯空白字符串返回 None（表示未指定状态）。

    Args:
        value: 待归一化的客户状态字符串。

    Returns:
        Optional[str]: 标准状态编码，未指定时返回 None。

    Raises:
        ValueError: 遇到未知的非空状态值。
    """
    if value is None:
        return None
    key = str(value).strip().lower()
    if not key:
        return None
    if key in CUSTOMER_STATUSES:
        return key
    if key in CUSTOMER_STATUS_ALIASES:
        return CUSTOMER_STATUS_ALIASES[key]
    allowed = "/".join(CUSTOMER_STATUSES)
    raise ValueError(f"不支持的客户状态：{value}（标准值：{allowed}）")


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
    status: str = Field(default="lead", description="状态：lead-线索，intentional-意向，negotiating-洽谈，deal-成交，lost-流失（兼容 potential/following/cooperating）")
    source: Optional[str] = Field(None, description="来源")
    industry: Optional[str] = Field(None, description="所属行业")
    scale: Optional[str] = Field(None, description="企业规模")
    remark: Optional[str] = Field(None, description="备注")

    @field_validator("status")
    @classmethod
    def _normalize_status(cls, value: Optional[str]) -> Optional[str]:
        """创建时归一化客户状态；空值回退为默认 lead。"""
        return normalize_customer_status(value) or "lead"


class CustomerCreate(CustomerBase):
    """创建客户"""
    tag_ids: Optional[List[int]] = Field(None, description="标签ID列表")
    extra_json: Optional[Dict[str, Any]] = Field(None, description="扩展字段")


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
    extra_json: Optional[Dict[str, Any]] = Field(None, description="扩展字段")

    @field_validator("status")
    @classmethod
    def _normalize_status(cls, value: Optional[str]) -> Optional[str]:
        """更新时归一化客户状态；None 或空字符串不修改状态。"""
        return normalize_customer_status(value)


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
