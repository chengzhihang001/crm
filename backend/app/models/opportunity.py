"""
销售机会模型
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Text, Numeric, JSON, ForeignKey, Date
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
    # ---- 主表定稿新增 ----
    channel_id = Column(BigInteger, ForeignKey('channels.id'), nullable=True, comment='成交渠道ID')
    business_line_id = Column(BigInteger, ForeignKey('business_lines.id'), nullable=True, comment='业务线ID')
    legal_entity_id = Column(BigInteger, ForeignKey('legal_entities.id'), nullable=True, comment='签约主体ID')
    extra_json = Column(JSON, nullable=True, comment='自定义字段值')
    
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
    amount = Column(Numeric(15, 2), nullable=False, default=0.00, comment='合同金额（总额）')
    start_date = Column(Date, nullable=True, comment='开始日期')
    end_date = Column(Date, nullable=True, comment='结束日期')
    status = Column(String(20), nullable=False, default='draft', comment='状态：draft 草稿 / pending 待审批 / active 执行中 / completed 已完成 / terminated 已终止')
    sign_date = Column(Date, nullable=True, comment='签署日期')
    file_path = Column(String(500), nullable=True, comment='合同文件路径')
    reminder_days = Column(BigInteger, nullable=True, default=30, comment='到期提醒天数')
    description = Column(Text, nullable=True, comment='合同描述')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    # ---- 主表定稿新增：主体、业务线、成交渠道、方向、合同链、审批 ----
    legal_entity_id = Column(BigInteger, ForeignKey('legal_entities.id'), nullable=True, comment='我方签约主体ID')
    business_line_id = Column(BigInteger, ForeignKey('business_lines.id'), nullable=True, comment='业务线ID（强制归属，新业务先建业务线）')
    channel_id = Column(BigInteger, ForeignKey('channels.id'), nullable=True, comment='成交渠道ID')
    direction = Column(String(20), nullable=False, default='sale', comment='合同方向：sale 销售合同（客户付款给我们） / purchase 采购或合作合同（我们付款给合作方）')
    contract_kind = Column(String(20), nullable=False, default='main', comment='合同种类：main 主合同 / supplement 补充协议 / renewal 续签合同 / change 变更合同')
    parent_contract_id = Column(BigInteger, ForeignKey('contracts.id'), nullable=True, comment='原合同ID（合同链：补充协议/续签/变更指向原合同）')
    partner_id = Column(BigInteger, ForeignKey('partners.id'), nullable=True, comment='合作方ID（采购/合作合同的对方）')
    list_price = Column(Numeric(15, 2), nullable=True, comment='标准价（低于标准价触发审批）')
    approval_status = Column(String(20), nullable=True, comment='审批状态：none 无需审批 / pending 待审批 / approved 已通过 / rejected 已驳回')
    approval_id = Column(BigInteger, nullable=True, comment='关联审批单ID（approvals.id）')
    business_line_fee_checked = Column(Integer, nullable=False, default=0, comment='服务单分摊金额是否已核对')
    extra_json = Column(JSON, nullable=True, comment='自定义字段值')
    
    # 关系
    customer = relationship('Customer', foreign_keys=[customer_id])
    opportunity = relationship('SalesOpportunity', foreign_keys=[opportunity_id])