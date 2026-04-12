"""
报表相关Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, date
from decimal import Decimal


class DashboardStatistics(BaseModel):
    """Dashboard统计数据"""
    total_customers: int = Field(..., description="客户总数")
    new_customers_today: int = Field(..., description="今日新增客户")
    new_customers_month: int = Field(..., description="本月新增客户")
    total_services: int = Field(..., description="服务总数")
    processing_services: int = Field(..., description="进行中服务")
    completed_services_month: int = Field(..., description="本月完成服务")
    total_opportunities: int = Field(..., description="销售机会总数")
    opportunities_amount: Decimal = Field(..., description="机会总金额")
    closed_amount_month: Decimal = Field(..., description="本月成交金额")
    satisfaction_score: Optional[float] = Field(None, description="满意度评分")


class TrendData(BaseModel):
    """趋势数据"""
    date: str = Field(..., description="日期")
    count: int = Field(..., description="数量")


class DistributionData(BaseModel):
    """分布数据"""
    name: str = Field(..., description="名称")
    count: int = Field(..., description="数量")


class DashboardTrends(BaseModel):
    """Dashboard趋势数据"""
    customer_trend: List[TrendData] = Field(default=[], description="客户趋势")
    service_trend: List[TrendData] = Field(default=[], description="服务趋势")


class DashboardDistribution(BaseModel):
    """Dashboard分布数据"""
    customer_level: List[DistributionData] = Field(default=[], description="客户等级分布")
    customer_status: List[DistributionData] = Field(default=[], description="客户状态分布")


class DashboardResponse(BaseModel):
    """Dashboard响应"""
    statistics: DashboardStatistics = Field(..., description="统计数据")
    trends: DashboardTrends = Field(..., description="趋势数据")
    distribution: DashboardDistribution = Field(..., description="分布数据")


class CustomerStatistics(BaseModel):
    """客户统计"""
    total_count: int = Field(..., description="客户总数")
    new_count_month: int = Field(..., description="本月新增")
    new_count_quarter: int = Field(..., description="本季度新增")
    new_count_year: int = Field(..., description="本年新增")
    by_level: List[DistributionData] = Field(default=[], description="按等级分布")
    by_status: List[DistributionData] = Field(default=[], description="按状态分布")
    by_source: List[DistributionData] = Field(default=[], description="按来源分布")
    trend: List[TrendData] = Field(default=[], description="趋势")


class ServiceStatistics(BaseModel):
    """服务统计"""
    total_count: int = Field(..., description="服务总数")
    processing_count: int = Field(..., description="进行中")
    completed_count: int = Field(..., description="已完成")
    cancelled_count: int = Field(..., description="已取消")
    total_amount: Decimal = Field(..., description="总金额")
    paid_amount: Decimal = Field(..., description="已支付金额")
    by_type: List[DistributionData] = Field(default=[], description="按类型分布")
    by_status: List[DistributionData] = Field(default=[], description="按状态分布")
    trend: List[TrendData] = Field(default=[], description="趋势")


class SalesStatistics(BaseModel):
    """销售统计"""
    total_opportunities: int = Field(..., description="机会总数")
    total_amount: Decimal = Field(..., description="机会总金额")
    won_count: int = Field(..., description="成交数")
    won_amount: Decimal = Field(..., description="成交金额")
    lost_count: int = Field(..., description="流失数")
    conversion_rate: str = Field(..., description="转化率")
    by_stage: List[DistributionData] = Field(default=[], description="按阶段分布")
    trend: List[TrendData] = Field(default=[], description="趋势")


class PaymentStatisticsReport(BaseModel):
    """收款统计报表"""
    total_amount: Decimal = Field(..., description="收款总额")
    confirmed_amount: Decimal = Field(..., description="已确认金额")
    pending_amount: Decimal = Field(..., description="待确认金额")
    by_type: List[DistributionData] = Field(default=[], description="按类型分布")
    by_month: List[TrendData] = Field(default=[], description="按月分布")


class ReportFilterParams(BaseModel):
    """报表筛选参数"""
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
