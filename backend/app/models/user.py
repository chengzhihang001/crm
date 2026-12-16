"""
用户模型
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, JSON, ForeignKey, Table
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
    # ---- 主表定稿新增 ----
    dept_id = Column(BigInteger, ForeignKey('departments.id'), nullable=True, comment='所属部门ID（数据范围“本部门”）')
    wecom_userid = Column(String(64), nullable=True, index=True, comment='企业微信 UserID（预留扫码登录）')
    user_type = Column(String(20), nullable=False, default='staff', comment='账号类型：staff 员工 / referrer 介绍人（门户只读本人介绍数据）')
    partner_id = Column(BigInteger, ForeignKey('partners.id'), nullable=True, comment='介绍人账号关联的合作伙伴ID')
    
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
    # ---- 主表定稿新增：数据范围 本人/本部门/全部；菜单+关键操作权限点 ----
    data_scope = Column(String(20), nullable=False, default='self', comment='数据范围：self 本人 / dept 本部门 / all 全部')
    permissions = Column(JSON, nullable=True, comment='权限点列表（菜单权限 + 关键操作权限点）')
    
    # 关系
    users = relationship('User', secondary=user_roles, back_populates='roles')