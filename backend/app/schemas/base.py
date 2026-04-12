"""
基础Schema定义
"""
from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import Optional, List, Generic, TypeVar

T = TypeVar('T')


class ResponseBase(BaseModel):
    """基础响应模型"""
    code: int = 200
    message: str = "操作成功"
    timestamp: int = int(datetime.now().timestamp())


class ResponseData(ResponseBase, Generic[T]):
    """带数据的响应模型"""
    data: Optional[T] = None


class PaginationParams(BaseModel):
    """分页参数"""
    page: int = 1
    page_size: int = 20


class PaginationData(BaseModel, Generic[T]):
    """分页数据"""
    items: List[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginationResponse(ResponseBase, Generic[T]):
    """分页响应"""
    data: PaginationData[T]


class BaseSchema(BaseModel):
    """基础Schema"""
    model_config = ConfigDict(from_attributes=True)
    
    id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
