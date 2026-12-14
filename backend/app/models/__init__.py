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
