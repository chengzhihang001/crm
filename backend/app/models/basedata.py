"""
CRM 基础数据模型（主表定稿新增）
部门 / 我方签约主体 / 外部合作方 / 法院 / 渠道 / 业务线 / 通用字典 / 自动编号 / 公海规则与流转 / 划转申请
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Date, Text, Numeric, JSON, ForeignKey, Index
from sqlalchemy.sql import func
from app.core.database import Base


class Department(Base):
    """部门表（数据范围“本部门”的依据）"""
    __tablename__ = 'departments'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    name = Column(String(100), nullable=False, comment='部门名称')
    code = Column(String(50), nullable=True, comment='部门编码')
    parent_id = Column(BigInteger, ForeignKey('departments.id'), nullable=True, comment='上级部门ID')
    leader_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='负责人ID')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    status = Column(Integer, nullable=False, default=1, comment='状态 1启用 0停用')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class LegalEntity(Base):
    """我方签约主体（众普九州、乐意尔等）"""
    __tablename__ = 'legal_entities'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    code = Column(String(50), nullable=False, unique=True, comment='主体编码')
    name = Column(String(200), nullable=False, comment='主体全称')
    short_name = Column(String(100), nullable=True, comment='简称')
    tax_no = Column(String(50), nullable=True, comment='纳税人识别号')
    legal_rep = Column(String(50), nullable=True, comment='法定代表人')
    bank_name = Column(String(100), nullable=True, comment='开户行')
    bank_account = Column(String(50), nullable=True, comment='银行账号')
    address = Column(String(255), nullable=True, comment='注册地址')
    phone = Column(String(50), nullable=True, comment='联系电话')
    is_default = Column(Integer, nullable=False, default=0, comment='是否默认主体')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Partner(Base):
    """外部往来单位：介绍人 / 合作方 / 供应商（可多类型）"""
    __tablename__ = 'partners'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    partner_no = Column(String(30), nullable=True, index=True, comment='合作方编号')
    name = Column(String(200), nullable=False, comment='名称')
    partner_types = Column(JSON, nullable=True, comment='类型（多选）：introducer 介绍人 / partner 合作方 / supplier 供应商')
    contact_name = Column(String(50), nullable=True, comment='联系人')
    phone = Column(String(30), nullable=True, comment='联系电话')
    email = Column(String(100), nullable=True, comment='邮箱')
    address = Column(String(255), nullable=True, comment='地址')
    remark = Column(Text, nullable=True, comment='备注')
    extra_json = Column(JSON, nullable=True, comment='扩展字段值')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Court(Base):
    """法院字典（法院名称、辖区、地址、电话、立案网址）"""
    __tablename__ = 'courts'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    name = Column(String(150), nullable=False, comment='法院名称')
    code = Column(String(50), nullable=True, comment='法院编码')
    province = Column(String(50), nullable=True, comment='省')
    city = Column(String(50), nullable=True, comment='市')
    district = Column(String(50), nullable=True, comment='区县')
    court_level = Column(String(20), nullable=True, comment='层级：基层/中级/高级/最高')
    address = Column(String(255), nullable=True, comment='地址')
    phone = Column(String(100), nullable=True, comment='电话')
    website = Column(String(255), nullable=True, comment='立案网址')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(Text, nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Channel(Base):
    """获客渠道字典（客户记首次来源渠道，合同/商机记成交渠道）"""
    __tablename__ = 'channels'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    code = Column(String(50), nullable=False, unique=True, comment='渠道编码')
    name = Column(String(100), nullable=False, comment='渠道名称')
    parent_id = Column(BigInteger, ForeignKey('channels.id'), nullable=True, comment='上级渠道ID')
    # 介绍人（介绍人可以是客户、联系人或外部合作方）
    referrer_kind = Column(String(20), nullable=True, comment='介绍人类型：partner/customer/contact')
    referrer_id = Column(BigInteger, nullable=True, comment='介绍人ID')
    default_owner_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='新线索默认接收人')
    default_dept_id = Column(BigInteger, ForeignKey('departments.id'), nullable=True, comment='新线索默认接收部门')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class BusinessLine(Base):
    """业务线字典：法律 / 财税 / 科技（可新增）"""
    __tablename__ = 'business_lines'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    code = Column(String(50), nullable=False, unique=True, comment='业务线编码')
    name = Column(String(100), nullable=False, comment='业务线名称')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class DictItem(Base):
    """通用字典项：合同类型、服务类型、付款方式、客户行业、等级等下拉统一维护"""
    __tablename__ = 'dict_items'
    __table_args__ = (
        Index('ix_dict_items_type_code', 'dict_type', 'code'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    dict_type = Column(String(50), nullable=False, comment='字典分类（customer_level/contract_type/payment_method/industry/case_type 等）')
    code = Column(String(50), nullable=False, comment='选项编码')
    label = Column(String(100), nullable=False, comment='显示文本')
    color = Column(String(20), nullable=True, comment='颜色（状态类选项可选）')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class CodeSequence(Base):
    """自动编号序列：规则=前缀+日期+序号（KH20261217-001）"""
    __tablename__ = 'code_sequences'
    __table_args__ = (
        Index('uq_code_seq_key_period', 'seq_key', 'period_key', unique=True),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    seq_key = Column(String(50), nullable=False, comment='业务键：customer/contract/service/case/payment/payout/approval/partner/case_no 等')
    prefix = Column(String(20), nullable=False, default='', comment='前缀（可在后台配置）')
    date_format = Column(String(20), nullable=False, default='%Y%m%d', comment='日期格式')
    period_key = Column(String(20), nullable=False, comment='当前周期键（如 20261217）')
    current_value = Column(BigInteger, nullable=False, default=0, comment='已用最大序号')
    pad_width = Column(Integer, nullable=False, default=3, comment='序号位数')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')


class PoolRule(Base):
    """公海与划转规则（键值配置，后台可改）"""
    __tablename__ = 'pool_rules'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    rule_key = Column(String(60), nullable=False, unique=True, comment='规则键')
    rule_value = Column(String(255), nullable=False, comment='规则值')
    value_type = Column(String(20), nullable=False, default='int', comment='值类型 int/bool/json/str')
    description = Column(String(255), nullable=True, comment='说明')
    updated_by = Column(BigInteger, nullable=True, comment='修改人ID')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')


class PoolLog(Base):
    """客户流转日志：入公海 / 认领 / 指派 / 划转 / 释放 / 唤醒"""
    __tablename__ = 'pool_logs'
    __table_args__ = (
        Index('ix_pool_logs_customer', 'customer_id', 'created_at'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    action = Column(String(30), nullable=False, comment='动作：enter_pool 进公海 / claim 认领 / assign 指派 / transfer 划转 / release 释放 / change_owner 改负责人')
    from_owner_id = Column(BigInteger, nullable=True, comment='原负责人ID')
    to_owner_id = Column(BigInteger, nullable=True, comment='新负责人ID')
    reason = Column(String(50), nullable=True, comment='原因：no_follow 未跟进 / manual 手动 / transfer 划转 / limit 超上限 / claim 认领 / assign 指派')
    operator_id = Column(BigInteger, nullable=True, comment='操作人ID')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')


class TransferRequest(Base):
    """客户划转申请（超过 N 天无跟进进入可划转名单，他人申请，原负责人或主管审批）"""
    __tablename__ = 'transfer_requests'
    __table_args__ = (
        Index('ix_transfer_requests_customer', 'customer_id', 'status'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    applicant_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='申请人ID')
    from_owner_id = Column(BigInteger, nullable=True, comment='原负责人ID')
    reason = Column(Text, nullable=True, comment='申请理由')
    status = Column(String(20), nullable=False, default='pending',
                     comment='状态：pending 待原负责人审批 / escalated 超时已转主管 / approved 已批准 / rejected 已驳回 / cancelled 已撤销')
    handler_id = Column(BigInteger, nullable=True, comment='当前审批人ID')
    handled_at = Column(DateTime, nullable=True, comment='审批时间')
    opinion = Column(String(500), nullable=True, comment='审批意见')
    escalated_at = Column(DateTime, nullable=True, comment='超时转主管时间')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='申请时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')
