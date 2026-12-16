"""
介绍人积分与提成模型
介绍关系 / 积分等级 / 积分规则 / 积分流水 / 提成规则 / 提成流水
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Date, Text, Numeric, JSON, ForeignKey, Index
from sqlalchemy.sql import func
from app.core.database import Base


class Referral(Base):
    """介绍关系：谁介绍了哪个客户（一个客户可多个介绍人，各有分成比例，合计不超过 100%）"""
    __tablename__ = 'referrals'
    __table_args__ = (
        Index('ix_referrals_customer', 'customer_id'),
        Index('ix_referrals_referrer', 'referrer_type', 'referrer_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    referrer_type = Column(String(20), nullable=False, default='partner', comment='介绍人类型：partner 合作方/介绍人 / customer 客户 / contact 联系人')
    referrer_id = Column(BigInteger, nullable=False, comment='介绍人ID')
    share_ratio = Column(Numeric(5, 2), nullable=False, default=100.00, comment='分成比例（%，同一客户多个介绍人合计不超过 100）')
    is_primary = Column(Integer, nullable=False, default=1, comment='是否首个登记的介绍人')
    refer_start_at = Column(DateTime, nullable=True, comment='介绍关系开始时间')
    valid_until = Column(Date, nullable=True, comment='有效期截止日（空=长期有效）')
    status = Column(Integer, nullable=False, default=1, comment='状态 1有效 0失效')
    remark = Column(String(255), nullable=True, comment='备注')
    created_by = Column(BigInteger, nullable=True, comment='登记人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='登记时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class ReferralLevel(Base):
    """介绍人积分等级（门槛分可配，等级对应提成比例）"""
    __tablename__ = 'referral_levels'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    level_code = Column(String(30), nullable=False, unique=True, comment='等级编码（bronze/silver/gold 等）')
    name = Column(String(50), nullable=False, comment='等级名称')
    min_points = Column(Numeric(12, 2), nullable=False, default=0, comment='达到该等级的最低积分')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序（升级顺序）')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')


class PointRule(Base):
    """积分规则：哪类动作给多少积分（后台可配）"""
    __tablename__ = 'point_rules'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    point_type = Column(String(40), nullable=False, comment='动作类型：lead_registered 介绍线索登记 / lead_converted 介绍客户成交 / contract_signed 签约 / received_per_10000 每满1万元回款 / active 活跃奖励')
    name = Column(String(100), nullable=False, comment='规则名称')
    points = Column(Numeric(12, 2), nullable=False, default=0, comment='积分值（按固定值）')
    per_amount = Column(Numeric(15, 2), nullable=True, comment='按金额阶梯时的每单位金额（如 10000 元得 points 分）')
    condition_json = Column(JSON, nullable=True, comment='附加条件（可选）')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')


class PointLog(Base):
    """积分流水"""
    __tablename__ = 'point_logs'
    __table_args__ = (
        Index('ix_point_logs_referrer', 'referrer_type', 'referrer_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    referrer_type = Column(String(20), nullable=False, comment='介绍人类型')
    referrer_id = Column(BigInteger, nullable=False, comment='介绍人ID')
    referral_id = Column(BigInteger, nullable=True, comment='介绍关系ID')
    customer_id = Column(BigInteger, nullable=True, comment='客户ID')
    point_type = Column(String(40), nullable=False, comment='积分动作类型')
    points = Column(Numeric(12, 2), nullable=False, comment='积分变动值（负数为冲回）')
    biz_type = Column(String(30), nullable=True, comment='关联业务类型')
    biz_id = Column(BigInteger, nullable=True, comment='关联业务ID')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')


class CommissionRule(Base):
    """提成比例规则：优先级 介绍人单独约定 > 积分等级 > 渠道/业务线默认；带生效日期"""
    __tablename__ = 'commission_rules'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    name = Column(String(100), nullable=False, comment='规则名称')
    referrer_type = Column(String(20), nullable=True, comment='限定介绍人类型（空=不限）')
    referrer_id = Column(BigInteger, nullable=True, comment='限定介绍人ID（空=不限）')
    level_code = Column(String(30), nullable=True, comment='限定积分等级编码（空=不限）')
    channel_id = Column(BigInteger, nullable=True, comment='限定渠道ID（空=不限）')
    business_line_id = Column(BigInteger, nullable=True, comment='限定业务线ID（空=不限）')
    legal_entity_id = Column(BigInteger, nullable=True, comment='限定我方主体ID（空=不限）')
    ratio = Column(Numeric(5, 2), nullable=False, comment='提成比例（%）')
    effective_from = Column(Date, nullable=True, comment='生效开始日期')
    effective_to = Column(Date, nullable=True, comment='生效截止日期（空=长期）')
    priority = Column(Integer, nullable=False, default=0, comment='优先级（越大越优先；同优先级按配置）')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class CommissionLog(Base):
    """提成流水：按实际到账收款×比例生成；退款生成负数流水冲回；状态 待确认→已确认→已结算"""
    __tablename__ = 'commission_logs'
    __table_args__ = (
        Index('ix_commission_logs_referrer', 'referrer_type', 'referrer_id'),
        Index('ix_commission_logs_payment', 'payment_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    referrer_type = Column(String(20), nullable=False, comment='介绍人类型')
    referrer_id = Column(BigInteger, nullable=False, comment='介绍人ID')
    referral_id = Column(BigInteger, nullable=True, comment='介绍关系ID')
    customer_id = Column(BigInteger, nullable=True, comment='客户ID')
    contract_id = Column(BigInteger, nullable=True, comment='合同ID')
    payment_id = Column(BigInteger, nullable=True, comment='收款单ID')
    allocation_id = Column(BigInteger, nullable=True, comment='核销明细ID')
    base_amount = Column(Numeric(15, 2), nullable=False, default=0, comment='计算基数（到账金额，退款为负）')
    ratio = Column(Numeric(5, 2), nullable=False, default=0, comment='适用提成比例（%）')
    amount = Column(Numeric(15, 2), nullable=False, default=0, comment='提成金额（负数=冲回）')
    log_kind = Column(String(20), nullable=False, default='earn', comment='类型：earn 计提 / reversal 冲回')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending 待确认 / confirmed 已确认 / settled 已结算 / void 已作废')
    confirmed_by = Column(BigInteger, nullable=True, comment='确认人ID')
    confirmed_at = Column(DateTime, nullable=True, comment='确认时间')
    settled_at = Column(DateTime, nullable=True, comment='结算（打款）时间')
    settle_voucher = Column(String(100), nullable=True, comment='结算凭证号')
    void_reason = Column(String(255), nullable=True, comment='作废原因')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='生成时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
