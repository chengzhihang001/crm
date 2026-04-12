"""
客户CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.customer import Customer, CustomerTag

customer_crud = CRUDBase(Customer)
customer_tag_crud = CRUDBase(CustomerTag)
