"""
销售机会CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.opportunity import SalesOpportunity, Contract

opportunity_crud = CRUDBase(SalesOpportunity)
contract_crud = CRUDBase(Contract)
