"""
收款管理模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, ForeignKey, Numeric, Integer, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class Payment(Base):
    """收款记录表"""
    __tablename__ = 'payments'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    payment_no = Column(String(20), nullable=False, unique=True, comment='收款单号')
    contract_id = Column(BigInteger, ForeignKey('contracts.id'), nullable=True, comment='合同ID（可选：收款必挂客户，合同/服务单/案件通过核销明细关联）')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=True, comment='服务ID')
    payment_date = Column(DateTime, nullable=False, comment='收款日期')
    payment_type = Column(String(20), nullable=False, comment='收款类型：deposit-定金, advance-预付款, progress-进度款, final-尾款, completion-完成款, share-分成款, other-其他')
    amount = Column(Numeric(15, 2), nullable=False, comment='收款金额')
    currency = Column(String(10), nullable=False, default='CNY', comment='币种')
    payment_method = Column(String(20), nullable=True, comment='支付方式：bank_transfer-银行转账, alipay-支付宝, wechat-微信, cash-现金, check-支票')
    transaction_no = Column(String(100), nullable=True, comment='交易流水号')
    bank_account = Column(String(100), nullable=True, comment='收款账户')
    payer_name = Column(String(100), nullable=True, comment='付款方名称')
    payer_account = Column(String(100), nullable=True, comment='付款方账户')
    invoice_no = Column(String(50), nullable=True, comment='发票号码')
    invoice_date = Column(DateTime, nullable=True, comment='开票日期')
    reconciliation_status = Column(String(20), nullable=False, default='pending', comment='核对状态：pending-待核对, confirmed-已确认, rejected-已驳回')
    reconciled_at = Column(DateTime, nullable=True, comment='核对时间')
    reconciled_by = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='核对人ID')
    reconciliation_remark = Column(Text, nullable=True, comment='核对备注')
    remark = Column(Text, nullable=True, comment='备注')
    # ---- 主表定稿新增：收/退款种类、我方主体、原收款单（退款/冲销必挂且金额为负，原单不可物理删除） ----
    payment_kind = Column(String(20), nullable=False, default='receipt', comment='种类：receipt 收款 / refund 退款或冲销（金额为负，必挂原收款单）')
    legal_entity_id = Column(BigInteger, ForeignKey('legal_entities.id'), nullable=True, comment='我方收款主体ID')
    original_payment_id = Column(BigInteger, ForeignKey('payments.id'), nullable=True, comment='原收款单ID（退款/冲销时必填）')
    extra_json = Column(JSON, nullable=True, comment='自定义字段值')
    created_by = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    contract = relationship('Contract', foreign_keys=[contract_id])
    customer = relationship('Customer', foreign_keys=[customer_id])
    service = relationship('Service', foreign_keys=[service_id])
    reconciler = relationship('User', foreign_keys=[reconciled_by])
    creator = relationship('User', foreign_keys=[created_by])


class PaymentPlan(Base):
    """收款计划表"""
    __tablename__ = 'payment_plans'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    contract_id = Column(BigInteger, ForeignKey('contracts.id'), nullable=True, comment='合同ID（挂合同或挂服务单）')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=True, comment='服务单ID（可选，挂服务单时使用）')
    period_no = Column(Integer, nullable=True, comment='期次号')
    stage_name = Column(String(100), nullable=False, comment='阶段名称')
    stage_order = Column(Integer, nullable=False, default=0, comment='阶段顺序')
    payment_type = Column(String(20), nullable=False, comment='收款类型')
    trigger_condition = Column(String(255), nullable=True, comment='触发条件')
    planned_amount = Column(Numeric(15, 2), nullable=False, comment='计划收款金额')
    planned_date = Column(DateTime, nullable=True, comment='计划收款日期')
    share_ratio = Column(Numeric(5, 2), nullable=True, comment='分成比例')
    share_base_amount = Column(Numeric(15, 2), nullable=True, comment='分成基数')
    actual_payment_id = Column(BigInteger, ForeignKey('payments.id'), nullable=True, comment='实际收款记录ID')
    actual_amount = Column(Numeric(15, 2), nullable=True, comment='实际收款金额')
    paid_amount = Column(Numeric(15, 2), nullable=False, default=0.00, comment='已核销金额（由核销明细自动汇总）')
    actual_date = Column(DateTime, nullable=True, comment='实际收款日期')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending-待收款, received-已收款, overdue-已逾期')
    remark = Column(Text, nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    contract = relationship('Contract', foreign_keys=[contract_id])
    actual_payment = relationship('Payment', foreign_keys=[actual_payment_id])


class PaymentReminder(Base):
    """收款提醒表"""
    __tablename__ = 'payment_reminders'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    contract_id = Column(BigInteger, ForeignKey('contracts.id'), nullable=False, comment='合同ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    payment_plan_id = Column(BigInteger, ForeignKey('payment_plans.id'), nullable=True, comment='收款计划ID')
    reminder_type = Column(String(20), nullable=False, comment='提醒类型：before-到期前提醒, overdue-逾期提醒')
    planned_date = Column(DateTime, nullable=False, comment='计划收款日期')
    reminder_date = Column(DateTime, nullable=False, comment='提醒日期')
    amount = Column(Numeric(15, 2), nullable=False, comment='应收金额')
    days_overdue = Column(Integer, nullable=True, comment='逾期天数')
    notification_method = Column(String(50), nullable=True, comment='通知方式')
    notification_content = Column(Text, nullable=True, comment='通知内容')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending-待发送, sent-已发送, read-已读')
    sent_at = Column(DateTime, nullable=True, comment='发送时间')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    contract = relationship('Contract', foreign_keys=[contract_id])
    customer = relationship('Customer', foreign_keys=[customer_id])
    payment_plan = relationship('PaymentPlan', foreign_keys=[payment_plan_id])
