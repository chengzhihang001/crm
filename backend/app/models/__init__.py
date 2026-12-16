# Models模块
from app.models.user import User, Role
from app.models.customer import Customer, CustomerTag
from app.models.service import Service, ServiceTemplate, ServiceStage
from app.models.opportunity import SalesOpportunity, Contract
from app.models.follow_record import FollowRecord
from app.models.payment import Payment, PaymentPlan, PaymentReminder
from app.models.sales_target import SalesTarget, SalesPerformance
from app.models.operation_log import OperationLog
from app.models.backup import DatabaseBackup
from app.models.case import Case, CaseNote, FieldDef
# ---- 主表定稿新增（2026-12-17） ----
from app.models.basedata import (
    Department, LegalEntity, Partner, Court, Channel, BusinessLine,
    DictItem, CodeSequence, PoolRule, PoolLog, TransferRequest,
)
from app.models.customer_ext import (
    Contact, CustomerAlias, CustomerCollaborator, ImportBatch, ImportRaw,
    Attachment, RecordComment, Reminder, Notification, ApprovalRule, Approval,
)
from app.models.delivery import ServiceMember, ServiceStageLog, CaseParty
from app.models.finance_ext import PaymentAllocation, Payout, Expense
from app.models.referral import (
    Referral, ReferralLevel, PointRule, PointLog, CommissionRule, CommissionLog,
)
