"""
API V1路由模块
"""
from fastapi import APIRouter, Depends
from app.api.common import perm_guard

from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.api.v1.roles import router as roles_router
from app.api.v1.customers import router as customers_router
from app.api.v1.services import router as services_router
from app.api.v1.opportunities import router as opportunities_router
from app.api.v1.reports import router as reports_router
from app.api.v1.follow_records import router as follow_records_router
from app.api.v1.follow_tasks import router as follow_tasks_router
from app.api.v1.payments import router as payments_router
from app.api.v1.sales_targets import router as sales_targets_router
from app.api.v1.operation_logs import router as operation_logs_router
from app.api.v1.backups import router as backups_router
from app.api.v1.cases import router as cases_router
from app.api.v1.field_defs import router as field_defs_router
# ---- 主表定稿新增模块 ----
from app.api.v1.basedata import router as basedata_router
from app.api.v1.customers_ext import router as customers_ext_router, pool_router
from app.api.v1.cases_ext import cases_router as cases_ext_router, follow_router as follow_ext_router
from app.api.v1.services_ext import router as services_ext_router
from app.api.v1.payments_ext import router as payments_ext_router
from app.api.v1.finance import router as finance_router
from app.api.v1.approvals import router as approvals_router
from app.api.v1.notifications import (
    notif_router, reminder_router, comment_router,
)
from app.api.v1.referrals import router as referrals_router
from app.api.v1.imports import router as imports_router
from app.api.v1.attachments import router as attachments_router
from app.api.v1.ledger import router as ledger_router

api_router = APIRouter()

# 认证相关
api_router.include_router(auth_router, prefix="/auth", tags=["认证管理"])

# 用户管理
api_router.include_router(users_router, prefix="/users", tags=["用户管理"], dependencies=[Depends(perm_guard("system_user"))])

# 角色管理
api_router.include_router(roles_router, prefix="/roles", tags=["角色管理"], dependencies=[Depends(perm_guard("system_role"))])

# 客户管理（先挂扩展子路径，再挂基础路径，避免 /{customer_id} 抢先匹配）
api_router.include_router(customers_ext_router, prefix="/customers", tags=["客户扩展"], dependencies=[Depends(perm_guard("customer"))])
api_router.include_router(customers_router, prefix="/customers", tags=["客户管理"], dependencies=[Depends(perm_guard("customer"))])
api_router.include_router(pool_router, prefix="/pool", tags=["客户公海与划转"], dependencies=[Depends(perm_guard("customer"))])

# 服务管理
api_router.include_router(services_ext_router, prefix="/services", tags=["服务单扩展"], dependencies=[Depends(perm_guard("service"))])
api_router.include_router(services_router, prefix="/services", tags=["服务管理"], dependencies=[Depends(perm_guard("service"))])

# 销售机会管理
api_router.include_router(opportunities_router, prefix="/opportunities", tags=["销售机会"], dependencies=[Depends(perm_guard("opportunity"))])

# 报表统计
api_router.include_router(reports_router, prefix="/reports", tags=["报表统计"], dependencies=[Depends(perm_guard("report", allow_paths=("/reports/dashboard", "/reports/sales-cockpit")))])

# 跟进记录
api_router.include_router(follow_ext_router, prefix="/follow-records", tags=["跟进扩展"], dependencies=[Depends(perm_guard("customer"))])
api_router.include_router(follow_records_router, prefix="/follow-records", tags=["跟进记录"], dependencies=[Depends(perm_guard("customer"))])
api_router.include_router(follow_tasks_router, prefix="/follow-tasks", tags=["跟进任务与日历"], dependencies=[Depends(perm_guard("customer"))])

# 收款管理
api_router.include_router(payments_ext_router, prefix="/payments", tags=["收款扩展"], dependencies=[Depends(perm_guard("payment"))])
api_router.include_router(payments_router, prefix="/payments", tags=["收款管理"], dependencies=[Depends(perm_guard("payment"))])

# 销售目标与业绩统计
api_router.include_router(sales_targets_router, prefix="/sales-targets", tags=["销售目标"], dependencies=[Depends(perm_guard("report"))])

# 操作日志
api_router.include_router(operation_logs_router, prefix="/operation-logs", tags=["操作日志"], dependencies=[Depends(perm_guard("system_log"))])

# 数据备份
api_router.include_router(backups_router, prefix="/backups", tags=["数据备份"], dependencies=[Depends(perm_guard("system_backup"))])

# 案件进度（原在线表格迁入库）
api_router.include_router(cases_ext_router, prefix="/cases", tags=["案件扩展"], dependencies=[Depends(perm_guard("case"))])
api_router.include_router(cases_router, prefix="/cases", tags=["案件进度"], dependencies=[Depends(perm_guard("case"))])

# 办案台账（工作台四张业务表的在线台账视图）
api_router.include_router(ledger_router, prefix="/ledger", tags=["办案台账"], dependencies=[Depends(perm_guard("case"))])

# 字段管理
api_router.include_router(field_defs_router, prefix="/field-defs", tags=["字段管理"], dependencies=[Depends(perm_guard("system_field", check_get=False))])

# ---- 主表定稿新增模块 ----
api_router.include_router(basedata_router, prefix="/basedata", tags=["基础数据"], dependencies=[Depends(perm_guard("basedata", check_get=False))])
api_router.include_router(finance_router, prefix="/finance", tags=["财务管理"], dependencies=[Depends(perm_guard("finance"))])
api_router.include_router(approvals_router, prefix="/approvals", tags=["审批管理"], dependencies=[Depends(perm_guard("approval"))])
api_router.include_router(notif_router, prefix="/notifications", tags=["站内通知"], dependencies=[Depends(perm_guard("notification"))])
api_router.include_router(reminder_router, prefix="/reminders", tags=["提醒待办"], dependencies=[Depends(perm_guard("notification"))])
api_router.include_router(comment_router, prefix="/comments", tags=["评论反馈"], dependencies=[Depends(perm_guard("notification"))])
api_router.include_router(referrals_router, prefix="/referrals", tags=["介绍人积分提成"], dependencies=[Depends(perm_guard("referral"))])
api_router.include_router(imports_router, prefix="/imports", tags=["导入中心"], dependencies=[Depends(perm_guard("import"))])
api_router.include_router(attachments_router, prefix="/attachments", tags=["统一附件"])
