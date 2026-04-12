"""
服务模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, Numeric, ForeignKey, Date
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class Service(Base):
    """服务表"""
    __tablename__ = 'services'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    service_no = Column(String(20), nullable=False, unique=True, comment='服务编号')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    name = Column(String(100), nullable=False, comment='服务名称')
    type = Column(String(50), nullable=False, comment='服务类型')
    template_id = Column(BigInteger, ForeignKey('service_templates.id'), nullable=True, comment='服务模板ID')
    contract_id = Column(BigInteger, ForeignKey('contracts.id'), nullable=True, comment='合同ID')
    status = Column(String(20), nullable=False, default='pending', comment='状态')
    cost = Column(Numeric(15, 2), nullable=True, comment='服务费用')
    paid_amount = Column(Numeric(15, 2), nullable=False, default=0.00, comment='已支付金额')
    start_date = Column(Date, nullable=True, comment='开始日期')
    end_date = Column(Date, nullable=True, comment='结束日期')
    progress = Column(BigInteger, nullable=False, default=0, comment='进度百分比')
    description = Column(Text, nullable=True, comment='服务描述')
    owner_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='负责人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    customer = relationship('Customer', foreign_keys=[customer_id])
    owner = relationship('User', foreign_keys=[owner_id])
    stages = relationship('ServiceStage', back_populates='service', cascade='all, delete-orphan')


class ServiceTemplate(Base):
    """服务模板表"""
    __tablename__ = 'service_templates'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    name = Column(String(100), nullable=False, unique=True, comment='模板名称')
    type = Column(String(50), nullable=False, comment='服务类型')
    description = Column(Text, nullable=True, comment='模板描述')
    stages_config = Column(Text, nullable=False, comment='节点配置（JSON）')
    status = Column(BigInteger, nullable=False, default=1, comment='状态')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')


class ServiceStage(Base):
    """服务节点表"""
    __tablename__ = 'service_stages'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=False, comment='服务ID')
    name = Column(String(100), nullable=False, comment='节点名称')
    sort_order = Column(BigInteger, nullable=False, default=0, comment='排序顺序')
    status = Column(String(20), nullable=False, default='pending', comment='状态')
    start_date = Column(Date, nullable=True, comment='开始日期')
    end_date = Column(Date, nullable=True, comment='结束日期')
    description = Column(Text, nullable=True, comment='节点描述')
    completed_by = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='完成人ID')
    completed_at = Column(DateTime, nullable=True, comment='完成时间')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    
    # 关系
    service = relationship('Service', back_populates='stages')
    completed_user = relationship('User', foreign_keys=[completed_by])