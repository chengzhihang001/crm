"""
收款管理CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.payment import Payment, PaymentPlan, PaymentReminder

payment_crud = CRUDBase(Payment)
payment_plan_crud = CRUDBase(PaymentPlan)
payment_reminder_crud = CRUDBase(PaymentReminder)
