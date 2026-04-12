"""
销售目标与业绩统计Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from decimal import Decimal


class SalesTargetBase(BaseModel):
    """销售目标基础"""
    target_year: int = Field(..., description="目标年份")
    target_month: Optional[int] = Field(None, description="目标月份")
    target_quarter: Optional[int] = Field(None, description="目标季度")
    target_type: str = Field(..., description="目标类型：monthly-月度, quarterly-季度, yearly-年度")
    target_amount: Decimal = Field(..., description="目标金额")
    target_count: Optional[int] = Field(None, description="目标数量")
    remark: Optional[str] = Field(None, description="备注")


class SalesTargetCreate(SalesTargetBase):
    """创建销售目标"""
    user_id: int = Field(..., description="用户ID")


class SalesTargetUpdate(BaseModel):
    """更新销售目标"""
    target_amount: Optional[Decimal] = Field(None, description="目标金额")
    target_count: Optional[int] = Field(None, description="目标数量")
    status: Optional[str] = Field(None, description="状态")
    remark: Optional[str] = Field(None, description="备注")


class UserSimpleInfo(BaseModel):
    """用户简要信息"""
    id: int = Field(..., description="用户ID")
    real_name: str = Field(..., description="真实姓名")


class SalesTargetResponse(SalesTargetBase):
    """销售目标响应"""
    id: int = Field(..., description="目标ID")
    user_id: int = Field(..., description="用户ID")
    user: UserSimpleInfo = Field(..., description="用户信息")
    actual_amount: Decimal = Field(default=0, description="实际完成金额")
    actual_count: int = Field(default=0, description="实际完成数量")
    completion_rate: str = Field(..., description="完成率")
    status: str = Field(default="active", description="状态")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class SalesTargetListResponse(BaseModel):
    """销售目标列表响应"""
    items: List[SalesTargetResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SalesPerformanceBase(BaseModel):
    """销售业绩基础"""
    stat_year: int = Field(..., description="统计年份")
    stat_month: int = Field(..., description="统计月份")
    new_customers: int = Field(default=0, description="新增客户数")
    new_opportunities: int = Field(default=0, description="新增机会数")
    won_opportunities: int = Field(default=0, description="成交机会数")
    lost_opportunities: int = Field(default=0, description="流失机会数")
    opportunity_amount: Decimal = Field(default=0, description="机会总金额")
    won_amount: Decimal = Field(default=0, description="成交金额")
    contract_count: int = Field(default=0, description="合同数量")
    contract_amount: Decimal = Field(default=0, description="合同金额")
    payment_amount: Decimal = Field(default=0, description="收款金额")
    conversion_rate: Optional[Decimal] = Field(None, description="转化率")


class SalesPerformanceResponse(SalesPerformanceBase):
    """销售业绩响应"""
    id: int = Field(..., description="记录ID")
    user_id: int = Field(..., description="用户ID")
    user: UserSimpleInfo = Field(..., description="用户信息")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    
    class Config:
        from_attributes = True


class SalesPerformanceListResponse(BaseModel):
    """销售业绩列表响应"""
    items: List[SalesPerformanceResponse]
    total: int
    summary: dict = Field(..., description="汇总统计")


class PerformanceFilterParams(BaseModel):
    """业绩筛选参数"""
    user_id: Optional[int] = Field(None, description="用户ID")
    year: Optional[int] = Field(None, description="年份")
    month: Optional[int] = Field(None, description="月份")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")


class SalesRankingItem(BaseModel):
    """销售排名项"""
    user_id: int = Field(..., description="用户ID")
    user: UserSimpleInfo = Field(..., description="用户信息")
    won_amount: Decimal = Field(..., description="成交金额")
    won_count: int = Field(..., description="成交数量")
    conversion_rate: str = Field(..., description="转化率")
    rank: int = Field(..., description="排名")


class SalesRankingResponse(BaseModel):
    """销售排名响应"""
    items: List[SalesRankingItem]
    period: str = Field(..., description="统计周期")


class PerformanceTrendItem(BaseModel):
    """业绩趋势项"""
    period: str = Field(..., description="周期")
    won_amount: Decimal = Field(..., description="成交金额")
    won_count: int = Field(..., description="成交数量")


class PerformanceTrendResponse(BaseModel):
    """业绩趋势响应"""
    items: List[PerformanceTrendItem]
    user_id: Optional[int] = Field(None, description="用户ID")
