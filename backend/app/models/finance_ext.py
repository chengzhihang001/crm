"""
财务扩展模型：收款核销明细 / 对外付款单 / 费用（代垫、报销、成本）
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Date, Text, Numeric, JSON, ForeignKey, Index
from sqlalchemy.sql import func
from app.core.database import Base


class PaymentAllocation(Base):
    """收款核销明细：一笔收款可拆分到多个合同/服务单/案件/回款计划；分不完记预收款"""
    __tablename__ = 'payment_allocations'
    __table_args__ = (
        Index('ix_payment_alloc_payment', 'payment_id'),
        Index('ix_payment_alloc_biz', 'biz_type', 'biz_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    payment_id = Column(BigInteger, ForeignKey('payments.id'), nullable=False, comment='收款单ID')
    biz_type = Column(String(20), nullable=False, comment='核销对象类型：contract 合同 / service 服务单 / case 案件 / plan 回款计划')
    biz_id = Column(BigInteger, nullable=False, comment='核销对象ID')
    plan_id = Column(BigInteger, ForeignKey('payment_plans.id'), nullable=True, comment='回款计划期次ID（可选）')
    amount = Column(Numeric(15, 2), nullable=False, comment='核销金额（退款时可为负）')
    remark = Column(String(255), nullable=True, comment='备注')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Payout(Base):
    """对外付款单（采购/合作合同付款给合作方、供应商）"""
    __tablename__ = 'payouts'
    __table_args__ = (
        Index('ix_payouts_partner', 'partner_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    payout_no = Column(String(30), nullable=False, unique=True, comment='付款单号')
    legal_entity_id = Column(BigInteger, ForeignKey('legal_entities.id'), nullable=True, comment='我方付款主体ID')
    partner_id = Column(BigInteger, ForeignKey('partners.id'), nullable=True, comment='收款合作方ID')
    contract_id = Column(BigInteger, ForeignKey('contracts.id'), nullable=True, comment='采购/合作合同ID')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=True, comment='关联服务单ID')
    case_id = Column(BigInteger, nullable=True, comment='关联案件ID')
    amount = Column(Numeric(15, 2), nullable=False, comment='付款金额')
    payout_date = Column(Date, nullable=True, comment='付款日期')
    payment_method = Column(String(20), nullable=True, comment='付款方式')
    bank_account = Column(String(100), nullable=True, comment='付款账户')
    receiver_account = Column(String(100), nullable=True, comment='收款账户')
    voucher_no = Column(String(100), nullable=True, comment='凭证号/流水号')
    reason = Column(String(255), nullable=True, comment='付款事由')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending 待审批 / approved 已审批 / paid 已付款 / cancelled 已作废')
    remark = Column(Text, nullable=True, comment='备注')
    extra_json = Column(JSON, nullable=True, comment='扩展字段值')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Expense(Base):
    """费用：代垫诉讼费/保全费/公告费/差旅、内部成本等，挂客户/服务单/案件，服务单毛利=收款-对外付款-费用"""
    __tablename__ = 'expenses'
    __table_args__ = (
        Index('ix_expenses_service', 'service_id'),
        Index('ix_expenses_case', 'case_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    expense_no = Column(String(30), nullable=True, index=True, comment='费用单号')
    expense_type = Column(String(20), nullable=False, default='advance', comment='类型：advance 代垫 / reimburse 报销 / cost 内部成本 / other 其他')
    title = Column(String(200), nullable=False, comment='费用名称')
    amount = Column(Numeric(15, 2), nullable=False, comment='金额')
    expense_date = Column(Date, nullable=True, comment='发生日期')
    legal_entity_id = Column(BigInteger, ForeignKey('legal_entities.id'), nullable=True, comment='我方主体ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=True, comment='客户ID')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=True, comment='服务单ID')
    case_id = Column(BigInteger, nullable=True, comment='案件ID')
    payable_to_partner_id = Column(BigInteger, ForeignKey('partners.id'), nullable=True, comment='收款方（可选）')
    is_billable = Column(Integer, nullable=False, default=0, comment='是否可向客户收回（代垫）')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending 待审批 / approved 已审批 / settled 已结算 / cancelled 已作废')
    remark = Column(Text, nullable=True, comment='备注')
    extra_json = Column(JSON, nullable=True, comment='扩展字段值')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')
