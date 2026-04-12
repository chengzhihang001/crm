"""
跟进记录CRUD操作
"""
from app.crud.base import CRUDBase
from app.models.follow_record import FollowRecord

follow_record_crud = CRUDBase(FollowRecord)
