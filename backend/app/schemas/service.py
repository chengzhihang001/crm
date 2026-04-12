"""
服务相关Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, date
from decimal import Decimal


class OwnerInfo(BaseModel):
    """负责人信息"""
    id: int = Field(..., description="用户ID")
    real_name: str = Field(..., description="真实姓名")


class CustomerInfo(BaseModel):
    """客户信息"""
    id: int = Field(..., description="客户ID")
    name: str = Field(..., description="客户名称")
    contact_name: Optional[str] = Field(None, description="联系人姓名")
    contact_phone: Optional[str] = Field(None, description="联系人手机")
    level: Optional[str] = Field(None, description="客户等级")


class ContractInfo(BaseModel):
    """合同信息"""
    id: int = Field(..., description="合同ID")
    contract_no: str = Field(..., description="合同编号")
    amount: Decimal = Field(..., description="合同金额")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")


class ServiceStageBase(BaseModel):
    """服务节点基础"""
    name: str = Field(..., description="节点名称")
    sort_order: int = Field(default=0, description="排序顺序")
    description: Optional[str] = Field(None, description="节点描述")


class ServiceStageCreate(ServiceStageBase):
    """创建服务节点"""
    pass


class ServiceStageResponse(ServiceStageBase):
    """服务节点响应"""
    id: int = Field(..., description="节点ID")
    service_id: int = Field(..., description="服务ID")
    status: str = Field(default="pending", description="状态")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    completed_by: Optional[int] = Field(None, description="完成人ID")
    completed_at: Optional[datetime] = Field(None, description="完成时间")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class ServiceTemplateBase(BaseModel):
    """服务模板基础"""
    name: str = Field(..., description="模板名称")
    type: str = Field(..., description="服务类型")
    description: Optional[str] = Field(None, description="模板描述")
    stages_config: Optional[str] = Field(None, description="节点配置（JSON）")


class ServiceTemplateCreate(ServiceTemplateBase):
    """创建服务模板"""
    pass


class ServiceTemplateResponse(ServiceTemplateBase):
    """服务模板响应"""
    id: int = Field(..., description="模板ID")
    status: int = Field(default=1, description="状态")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    
    class Config:
        from_attributes = True


class ServiceBase(BaseModel):
    """服务基础信息"""
    name: str = Field(..., description="服务名称", max_length=100)
    type: str = Field(..., description="服务类型")
    template_id: Optional[int] = Field(None, description="服务模板ID")
    contract_id: Optional[int] = Field(None, description="合同ID")
    cost: Optional[Decimal] = Field(None, description="服务费用")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    description: Optional[str] = Field(None, description="服务描述")


class ServiceCreate(ServiceBase):
    """创建服务"""
    customer_id: int = Field(..., description="客户ID")


class ServiceUpdate(BaseModel):
    """更新服务"""
    name: Optional[str] = Field(None, description="服务名称")
    type: Optional[str] = Field(None, description="服务类型")
    cost: Optional[Decimal] = Field(None, description="服务费用")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    description: Optional[str] = Field(None, description="服务描述")
    status: Optional[str] = Field(None, description="状态")
    progress: Optional[int] = Field(None, description="进度百分比")


class ServiceResponse(ServiceBase):
    """服务响应"""
    id: int = Field(..., description="服务ID")
    service_no: str = Field(..., description="服务编号")
    customer_id: int = Field(..., description="客户ID")
    customer: Optional[CustomerInfo] = Field(None, description="客户信息")
    status: str = Field(default="pending", description="状态")
    paid_amount: Decimal = Field(default=0, description="已支付金额")
    progress: int = Field(default=0, description="进度百分比")
    owner: Optional[OwnerInfo] = Field(None, description="负责人")
    stages: List[ServiceStageResponse] = Field(default=[], description="节点列表")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    
    class Config:
        from_attributes = True


class ServiceListResponse(BaseModel):
    """服务列表响应"""
    items: List[ServiceResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ServiceProgressResponse(BaseModel):
    """服务进度响应"""
    service_id: int = Field(..., description="服务ID")
    service_no: str = Field(..., description="服务编号")
    service_name: str = Field(..., description="服务名称")
    status: str = Field(..., description="状态")
    overall_progress: int = Field(..., description="整体进度")
    cost: Optional[Decimal] = Field(None, description="服务费用")
    paid_amount: Decimal = Field(..., description="已支付金额")
    customer: CustomerInfo = Field(..., description="客户信息")
    contract: Optional[ContractInfo] = Field(None, description="合同信息")
    current_stage: Optional[ServiceStageResponse] = Field(None, description="当前节点")
    stages: List[ServiceStageResponse] = Field(default=[], description="节点列表")
    statistics: dict = Field(..., description="统计信息")
    owner: Optional[OwnerInfo] = Field(None, description="负责人")


class UpdateStageStatusRequest(BaseModel):
    """更新节点状态请求"""
    status: str = Field(..., description="状态：pending-待开始，processing-进行中，completed-已完成")


class ServiceFilterParams(BaseModel):
    """服务筛选参数"""
    keyword: Optional[str] = Field(None, description="关键词搜索")
    customer_id: Optional[int] = Field(None, description="客户ID")
    type: Optional[str] = Field(None, description="服务类型")
    status: Optional[str] = Field(None, description="状态")
    owner_id: Optional[int] = Field(None, description="负责人ID")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")
