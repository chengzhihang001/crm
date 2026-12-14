"""
用户模型
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, ForeignKey, Table
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


# 用户角色关联表
user_roles = Table(
    'user_roles',
    Base.metadata,
    Column('user_id', BigInteger, ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
    Column('role_id', BigInteger, ForeignKey('roles.id', ondelete='CASCADE'), primary_key=True)
)


class User(Base):
    """用户表"""
    __tablename__ = 'users'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    username = Column(String(50), nullable=False, unique=True)
    email = Column(String(100), nullable=False, unique=True)
    phone = Column(String(20), nullable=True)
    password_hash = Column(String(255), nullable=False)
    real_name = Column(String(50), nullable=True)
    avatar = Column(String(255), nullable=True)
    department = Column(String(50), nullable=True)
    position = Column(String(50), nullable=True)
    status = Column(Integer, nullable=False, default=1)
    is_superuser = Column(Integer, nullable=False, default=0)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    created_by = Column(Integer, nullable=True)
    updated_by = Column(Integer, nullable=True)
    is_deleted = Column(Integer, nullable=False, default=0)
    
    # 关系
    roles = relationship('Role', secondary=user_roles, back_populates='users')


class Role(Base):
    """角色表"""
    __tablename__ = 'roles'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(50), nullable=False, unique=True)
    code = Column(String(50), nullable=False, unique=True)
    description = Column(String(255), nullable=True)
    status = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    is_deleted = Column(Integer, nullable=False, default=0)
    
    # 关系
    users = relationship('User', secondary=user_roles, back_populates='roles')