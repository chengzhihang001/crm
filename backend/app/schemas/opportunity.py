"""
销售机会相关Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, date
from decimal import Decimal


class SalesOpportunityBase(BaseModel):
    """销售机会基础信息"""
    name: str = Field(..., description="机会名称", max_length=100)
    stage: str = Field(default="lead", description="阶段：lead-线索，qualified-资质审核，proposal-方案报价，negotiation-谈判，closed_won-成交，closed_lost-流失")
    source: Optional[str] = Field(None, description="来源")
    expected_amount: Optional[Decimal] = Field(None, description="预计金额")
    expected_close_date: Optional[date] = Field(None, description="预计成交日期")
    win_probability: Optional[int] = Field(None, description="赢单概率（0-100）")
    description: Optional[str] = Field(None, description="机会描述")


class SalesOpportunityCreate(SalesOpportunityBase):
    """创建销售机会"""
    customer_id: int = Field(..., description="客户ID")


class SalesOpportunityUpdate(BaseModel):
    """更新销售机会"""
    name: Optional[str] = Field(None, description="机会名称")
    stage: Optional[str] = Field(None, description="阶段")
    source: Optional[str] = Field(None, description="来源")
    expected_amount: Optional[Decimal] = Field(None, description="预计金额")
    expected_close_date: Optional[date] = Field(None, description="预计成交日期")
    actual_amount: Optional[Decimal] = Field(None, description="实际成交金额")
    actual_close_date: Optional[date] = Field(None, description="实际成交日期")
    win_probability: Optional[int] = Field(None, description="赢单概率")
    description: Optional[str] = Field(None, description="机会描述")
    lost_reason: Optional[str] = Field(None, description="流失原因")


class UpdateStageRequest(BaseModel):
    """更新阶段请求"""
    stage: str = Field(..., description="新阶段")
    lost_reason: Optional[str] = Field(None, description="流失原因（阶段为closed_lost时必填）")


class CustomerSimpleInfo(BaseModel):
    """客户简要信息"""
    id: int = Field(..., description="客户ID")
    name: str = Field(..., description="客户名称")


class OwnerSimpleInfo(BaseModel):
    """负责人简要信息"""
    id: int = Field(..., description="用户ID")
    real_name: str = Field(..., description="真实姓名")


class SalesOpportunityResponse(SalesOpportunityBase):
    """销售机会响应"""
    id: int = Field(..., description="机会ID")
    opportunity_no: str = Field(..., description="机会编号")
    customer_id: int = Field(..., description="客户ID")
    customer: CustomerSimpleInfo = Field(..., description="客户信息")
    actual_amount: Optional[Decimal] = Field(None, description="实际成交金额")
    actual_close_date: Optional[date] = Field(None, description="实际成交日期")
    lost_reason: Optional[str] = Field(None, description="流失原因")
    owner: Optional[OwnerSimpleInfo] = Field(None, description="负责人")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    
    class Config:
        from_attributes = True


class SalesOpportunityListResponse(BaseModel):
    """销售机会列表响应"""
    items: List[SalesOpportunityResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class FunnelStage(BaseModel):
    """漏斗阶段"""
    stage: str = Field(..., description="阶段代码")
    name: str = Field(..., description="阶段名称")
    count: int = Field(..., description="数量")
    amount: Decimal = Field(..., description="金额")


class ConversionRate(BaseModel):
    """转化率"""
    lead_to_qualified: str = Field(..., description="线索到资质审核转化率")
    qualified_to_proposal: str = Field(..., description="资质审核到方案报价转化率")
    proposal_to_negotiation: str = Field(..., description="方案报价到谈判转化率")
    negotiation_to_closed: str = Field(..., description="谈判到成交转化率")


class SalesFunnelResponse(BaseModel):
    """销售漏斗响应"""
    funnel: List[FunnelStage]
    conversion_rates: ConversionRate


class OpportunityFilterParams(BaseModel):
    """销售机会筛选参数"""
    keyword: Optional[str] = Field(None, description="关键词搜索")
    customer_id: Optional[int] = Field(None, description="客户ID")
    stage: Optional[str] = Field(None, description="阶段")
    owner_id: Optional[int] = Field(None, description="负责人ID")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")


class ContractBase(BaseModel):
    """合同基础信息"""
    name: str = Field(..., description="合同名称", max_length=100)
    type: str = Field(..., description="合同类型")
    amount: Decimal = Field(..., description="合同金额")
    start_date: date = Field(..., description="开始日期")
    end_date: date = Field(..., description="结束日期")
    description: Optional[str] = Field(None, description="合同描述")


class ContractCreate(BaseModel):
    """创建合同（支持精简参数，日期与金额由后端按规则补齐默认值）"""
    customer_id: int = Field(..., description="客户ID")
    opportunity_id: Optional[int] = Field(None, description="销售机会ID")
    name: Optional[str] = Field(None, description="合同名称")
    type: str = Field("服务合同", description="合同类型")
    amount: Decimal = Field(Decimal("0"), description="合同金额")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    description: Optional[str] = Field(None, description="合同描述")
    sign_date: Optional[date] = Field(None, description="签署日期")
    status: Optional[str] = Field(None, description="状态")
    approval_status: Optional[str] = Field(None, description="审批状态")


class ContractUpdate(BaseModel):
    """更新合同"""
    name: Optional[str] = Field(None, description="合同名称")
    type: Optional[str] = Field(None, description="合同类型")
    amount: Optional[Decimal] = Field(None, description="合同金额")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    status: Optional[str] = Field(None, description="状态")
    sign_date: Optional[date] = Field(None, description="签署日期")
    description: Optional[str] = Field(None, description="合同描述")
    approval_status: Optional[str] = Field(None, description="审批状态")


class ContractResponse(ContractBase):
    """合同响应"""
    id: int = Field(..., description="合同ID")
    contract_no: str = Field(..., description="合同编号")
    customer_id: int = Field(..., description="客户ID")
    customer: CustomerSimpleInfo = Field(..., description="客户信息")
    opportunity_id: Optional[int] = Field(None, description="销售机会ID")
    status: str = Field(default="draft", description="状态")
    sign_date: Optional[date] = Field(None, description="签署日期")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    
    class Config:
        from_attributes = True


class ContractListResponse(BaseModel):
    """合同列表响应"""
    items: List[ContractResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ContractFilterParams(BaseModel):
    """合同筛选参数"""
    keyword: Optional[str] = Field(None, description="关键词搜索")
    customer_id: Optional[int] = Field(None, description="客户ID")
    status: Optional[str] = Field(None, description="状态")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")
