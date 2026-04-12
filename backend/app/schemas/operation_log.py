"""
操作日志Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class OperationLogBase(BaseModel):
    """操作日志基础"""
    operation_type: str = Field(..., description="操作类型")
    module: str = Field(..., description="操作模块")
    description: str = Field(..., description="操作描述")
    request_method: Optional[str] = Field(None, description="请求方法")
    request_url: Optional[str] = Field(None, description="请求URL")
    request_params: Optional[str] = Field(None, description="请求参数")
    ip_address: Optional[str] = Field(None, description="IP地址")
    status: str = Field(default="success", description="状态")


class OperationLogCreate(OperationLogBase):
    """创建操作日志"""
    user_id: Optional[int] = Field(None, description="用户ID")
    username: Optional[str] = Field(None, description="用户名")


class OperationLogResponse(OperationLogBase):
    """操作日志响应"""
    id: int = Field(..., description="日志ID")
    user_id: Optional[int] = Field(None, description="用户ID")
    username: Optional[str] = Field(None, description="用户名")
    response_data: Optional[str] = Field(None, description="响应数据")
    user_agent: Optional[str] = Field(None, description="用户代理")
    execution_time: Optional[int] = Field(None, description="执行时间")
    error_message: Optional[str] = Field(None, description="错误信息")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class OperationLogListResponse(BaseModel):
    """操作日志列表响应"""
    items: List[OperationLogResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class OperationLogFilterParams(BaseModel):
    """操作日志筛选参数"""
    keyword: Optional[str] = Field(None, description="关键词搜索")
    user_id: Optional[int] = Field(None, description="用户ID")
    operation_type: Optional[str] = Field(None, description="操作类型")
    module: Optional[str] = Field(None, description="操作模块")
    status: Optional[str] = Field(None, description="状态")
    start_date: Optional[str] = Field(None, description="开始日期")
    end_date: Optional[str] = Field(None, description="结束日期")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")


class OperationStatistics(BaseModel):
    """操作统计"""
    total_operations: int = Field(..., description="总操作数")
    today_operations: int = Field(..., description="今日操作数")
    login_count: int = Field(..., description="登录次数")
    error_count: int = Field(..., description="错误次数")
