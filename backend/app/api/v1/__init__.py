"""
API V1路由模块
"""
from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.api.v1.roles import router as roles_router
from app.api.v1.customers import router as customers_router
from app.api.v1.services import router as services_router
from app.api.v1.opportunities import router as opportunities_router
from app.api.v1.reports import router as reports_router
from app.api.v1.follow_records import router as follow_records_router
from app.api.v1.payments import router as payments_router
from app.api.v1.sales_targets import router as sales_targets_router
from app.api.v1.operation_logs import router as operation_logs_router
from app.api.v1.backups import router as backups_router
from app.api.v1.cases import router as cases_router
from app.api.v1.field_defs import router as field_defs_router

api_router = APIRouter()

# 认证相关
api_router.include_router(auth_router, prefix="/auth", tags=["认证管理"])

# 用户管理
api_router.include_router(users_router, prefix="/users", tags=["用户管理"])

# 角色管理
api_router.include_router(roles_router, prefix="/roles", tags=["角色管理"])

# 客户管理
api_router.include_router(customers_router, prefix="/customers", tags=["客户管理"])

# 服务管理
api_router.include_router(services_router, prefix="/services", tags=["服务管理"])

# 销售机会管理
api_router.include_router(opportunities_router, prefix="/opportunities", tags=["销售机会"])

# 报表统计
api_router.include_router(reports_router, prefix="/reports", tags=["报表统计"])

# 跟进记录
api_router.include_router(follow_records_router, prefix="/follow-records", tags=["跟进记录"])

# 收款管理
api_router.include_router(payments_router, prefix="/payments", tags=["收款管理"])

# 销售目标与业绩统计
api_router.include_router(sales_targets_router, prefix="/sales-targets", tags=["销售目标"])

# 操作日志
api_router.include_router(operation_logs_router, prefix="/operation-logs", tags=["操作日志"])

# 数据备份
api_router.include_router(backups_router, prefix="/backups", tags=["数据备份"])

# 案件进度（原在线表格迁入库）
api_router.include_router(cases_router, prefix="/cases", tags=["案件进度"])

# 字段管理
api_router.include_router(field_defs_router, prefix="/field-defs", tags=["字段管理"])
