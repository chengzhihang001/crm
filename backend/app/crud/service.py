"""
服务CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.service import Service, ServiceTemplate, ServiceStage

service_crud = CRUDBase(Service)
service_template_crud = CRUDBase(ServiceTemplate)
service_stage_crud = CRUDBase(ServiceStage)
