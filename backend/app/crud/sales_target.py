"""
销售目标与业绩统计CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.sales_target import SalesTarget, SalesPerformance

sales_target_crud = CRUDBase(SalesTarget)
sales_performance_crud = CRUDBase(SalesPerformance)
