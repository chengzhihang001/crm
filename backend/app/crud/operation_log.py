"""
操作日志CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.operation_log import OperationLog

operation_log_crud = CRUDBase(OperationLog)
