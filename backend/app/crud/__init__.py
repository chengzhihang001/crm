"""
CRUD模块
"""
from app.crud.base import CRUDBase
from app.crud.user import user_crud
from app.crud.customer import customer_crud, customer_tag_crud
from app.crud.service import service_crud, service_template_crud, service_stage_crud
from app.crud.opportunity import opportunity_crud, contract_crud
from app.crud.follow_record import follow_record_crud
from app.crud.payment import payment_crud, payment_plan_crud, payment_reminder_crud
from app.crud.sales_target import sales_target_crud, sales_performance_crud
from app.crud.operation_log import operation_log_crud

__all__ = [
    'CRUDBase',
    'user_crud',
    'customer_crud',
    'customer_tag_crud',
    'service_crud',
    'service_template_crud',
    'service_stage_crud',
    'opportunity_crud',
    'contract_crud',
    'follow_record_crud',
    'payment_crud',
    'payment_plan_crud',
    'payment_reminder_crud',
    'sales_target_crud',
    'sales_performance_crud',
    'operation_log_crud'
]
