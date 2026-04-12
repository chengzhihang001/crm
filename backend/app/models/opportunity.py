"""
销售机会模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, Numeric, ForeignKey, Date
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class SalesOpportunity(Base):
    """销售机会表"""
    __tablename__ = 'sales_opportunities'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    opportunity_no = Column(String(20), nullable=False, unique=True, comment='机会编号')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    name = Column(String(100), nullable=False, comment='机会名称')
    stage = Column(String(20), nullable=False, default='lead', comment='阶段')
    source = Column(String(50), nullable=True, comment='来源')
    expected_amount = Column(Numeric(15, 2), nullable=True, comment='预计金额')
    expected_close_date = Column(Date, nullable=True, comment='预计成交日期')
    actual_amount = Column(Numeric(15, 2), nullable=True, comment='实际成交金额')
    actual_close_date = Column(Date, nullable=True, comment='实际成交日期')
    win_probability = Column(BigInteger, nullable=True, comment='赢单概率')
    description = Column(Text, nullable=True, comment='机会描述')
    lost_reason = Column(String(255), nullable=True, comment='流失原因')
    owner_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='负责人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    customer = relationship('Customer', foreign_keys=[customer_id])
    owner = relationship('User', foreign_keys=[owner_id])


class Contract(Base):
    """合同表"""
    __tablename__ = 'contracts'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    contract_no = Column(String(20), nullable=False, unique=True, comment='合同编号')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    opportunity_id = Column(BigInteger, ForeignKey('sales_opportunities.id'), nullable=True, comment='销售机会ID')
    name = Column(String(100), nullable=False, comment='合同名称')
    type = Column(String(50), nullable=False, comment='合同类型')
    amount = Column(Numeric(15, 2), nullable=False, default=0.00, comment='合同金额')
    start_date = Column(Date, nullable=False, comment='开始日期')
    end_date = Column(Date, nullable=False, comment='结束日期')
    status = Column(String(20), nullable=False, default='draft', comment='状态')
    sign_date = Column(Date, nullable=True, comment='签署日期')
    file_path = Column(String(500), nullable=True, comment='合同文件路径')
    reminder_days = Column(BigInteger, nullable=True, default=30, comment='到期提醒天数')
    description = Column(Text, nullable=True, comment='合同描述')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    customer = relationship('Customer', foreign_keys=[customer_id])
    opportunity = relationship('SalesOpportunity', foreign_keys=[opportunity_id])