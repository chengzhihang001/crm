"""
CRUD基础类
"""
from typing import TypeVar, Generic, Type, Optional, List, Any
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime

ModelType = TypeVar("ModelType")


class CRUDBase(Generic[ModelType]):
    """CRUD基础类"""
    
    def __init__(self, model: Type[ModelType]):
        """
        初始化
        :param model: SQLAlchemy模型类
        """
        self.model = model
    
    def get(self, db: Session, id: int) -> Optional[ModelType]:
        """
        根据ID获取对象
        :param db: 数据库会话
        :param id: 对象ID
        :return: 模型对象
        """
        return db.query(self.model).filter(self.model.id == id).first()
    
    def get_multi(
        self,
        db: Session,
        *,
        skip: int = 0,
        limit: int = 100,
        filters: dict = None
    ) -> List[ModelType]:
        """
        获取多个对象
        :param db: 数据库会话
        :param skip: 跳过数量
        :param limit: 限制数量
        :param filters: 过滤条件
        :return: 模型对象列表
        """
        query = db.query(self.model)
        if filters:
            for key, value in filters.items():
                if hasattr(self.model, key) and value is not None:
                    query = query.filter(getattr(self.model, key) == value)
        return query.offset(skip).limit(limit).all()
    
    def create(self, db: Session, *, obj_in: Any) -> ModelType:
        """
        创建对象
        :param db: 数据库会话
        :param obj_in: 创建数据
        :return: 创建的模型对象
        """
        obj_in_data = obj_in if isinstance(obj_in, dict) else obj_in.model_dump()
        db_obj = self.model(**obj_in_data)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj
    
    def update(
        self,
        db: Session,
        *,
        db_obj: ModelType,
        obj_in: Any
    ) -> ModelType:
        """
        更新对象
        :param db: 数据库会话
        :param db_obj: 数据库对象
        :param obj_in: 更新数据
        :return: 更新后的模型对象
        """
        obj_data = obj_in if isinstance(obj_in, dict) else obj_in.model_dump(exclude_unset=True)
        for field, value in obj_data.items():
            if hasattr(db_obj, field) and value is not None:
                setattr(db_obj, field, value)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj
    
    def delete(self, db: Session, *, id: int) -> Optional[ModelType]:
        """
        删除对象（软删除）
        :param db: 数据库会话
        :param id: 对象ID
        :return: 删除的模型对象
        """
        obj = db.query(self.model).get(id)
        if obj:
            if hasattr(obj, 'is_deleted'):
                obj.is_deleted = 1
                obj.updated_at = datetime.now()
                db.add(obj)
            else:
                db.delete(obj)
            db.commit()
        return obj
    
    def hard_delete(self, db: Session, *, id: int) -> Optional[ModelType]:
        """
        硬删除对象
        :param db: 数据库会话
        :param id: 对象ID
        :return: 删除的模型对象
        """
        obj = db.query(self.model).get(id)
        if obj:
            db.delete(obj)
            db.commit()
        return obj
    
    def count(self, db: Session, filters: dict = None) -> int:
        """
        统计数量
        :param db: 数据库会话
        :param filters: 过滤条件
        :return: 数量
        """
        query = db.query(func.count(self.model.id))
        if filters:
            for key, value in filters.items():
                if hasattr(self.model, key) and value is not None:
                    query = query.filter(getattr(self.model, key) == value)
        return query.scalar()
