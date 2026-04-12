"""
销售目标与业绩统计模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Numeric, Integer, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class SalesTarget(Base):
    """销售目标表"""
    __tablename__ = 'sales_targets'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    user_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='用户ID')
    target_year = Column(Integer, nullable=False, comment='目标年份')
    target_month = Column(Integer, nullable=True, comment='目标月份')
    target_quarter = Column(Integer, nullable=True, comment='目标季度')
    target_type = Column(String(20), nullable=False, comment='目标类型：monthly-月度, quarterly-季度, yearly-年度')
    target_amount = Column(Numeric(15, 2), nullable=False, comment='目标金额')
    actual_amount = Column(Numeric(15, 2), nullable=False, default=0, comment='实际完成金额')
    target_count = Column(Integer, nullable=True, comment='目标数量')
    actual_count = Column(Integer, nullable=False, default=0, comment='实际完成数量')
    status = Column(String(20), nullable=False, default='active', comment='状态：active-进行中, completed-已完成, cancelled-已取消')
    remark = Column(String(500), nullable=True, comment='备注')
    created_by = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    user = relationship('User', foreign_keys=[user_id])
    creator = relationship('User', foreign_keys=[created_by])


class SalesPerformance(Base):
    """销售业绩表（按月统计）"""
    __tablename__ = 'sales_performances'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    user_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='用户ID')
    stat_year = Column(Integer, nullable=False, comment='统计年份')
    stat_month = Column(Integer, nullable=False, comment='统计月份')
    new_customers = Column(Integer, nullable=False, default=0, comment='新增客户数')
    new_opportunities = Column(Integer, nullable=False, default=0, comment='新增机会数')
    won_opportunities = Column(Integer, nullable=False, default=0, comment='成交机会数')
    lost_opportunities = Column(Integer, nullable=False, default=0, comment='流失机会数')
    opportunity_amount = Column(Numeric(15, 2), nullable=False, default=0, comment='机会总金额')
    won_amount = Column(Numeric(15, 2), nullable=False, default=0, comment='成交金额')
    contract_count = Column(Integer, nullable=False, default=0, comment='合同数量')
    contract_amount = Column(Numeric(15, 2), nullable=False, default=0, comment='合同金额')
    payment_amount = Column(Numeric(15, 2), nullable=False, default=0, comment='收款金额')
    conversion_rate = Column(Numeric(5, 2), nullable=True, comment='转化率')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    
    # 关系
    user = relationship('User', foreign_keys=[user_id])
