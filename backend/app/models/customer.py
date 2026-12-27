"""
客户模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, JSON, ForeignKey, Table
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


# 客户标签关联表
customer_tag_relations = Table(
    'customer_tag_relations',
    Base.metadata,
    Column('customer_id', BigInteger, ForeignKey('customers.id', ondelete='CASCADE'), primary_key=True),
    Column('tag_id', BigInteger, ForeignKey('customer_tags.id', ondelete='CASCADE'), primary_key=True)
)


class Customer(Base):
    """客户表"""
    __tablename__ = 'customers'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_no = Column(String(20), nullable=False, unique=True, comment='客户编号')
    name = Column(String(100), nullable=False, comment='客户名称')
    contact_name = Column(String(50), nullable=True, comment='联系人姓名')
    contact_phone = Column(String(20), nullable=True, comment='联系人手机')
    contact_email = Column(String(100), nullable=True, comment='联系人邮箱')
    address = Column(String(255), nullable=True, comment='地址')
    type = Column(String(20), nullable=False, comment='类型：enterprise-企业，individual-个人')
    level = Column(String(10), nullable=False, default='C', comment='等级：A/B/C')
    status = Column(String(20), nullable=False, default='lead', comment='状态：lead线索/intentional意向/negotiating洽谈/deal成交/lost流失')
    source = Column(String(50), nullable=True, comment='来源')
    industry = Column(String(50), nullable=True, comment='所属行业')
    scale = Column(String(20), nullable=True, comment='企业规模')
    owner_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='负责人ID')
    is_in_pool = Column(BigInteger, nullable=False, default=0, comment='是否在公海池')
    pool_entered_at = Column(DateTime, nullable=True, comment='进入公海池时间')
    last_follow_at = Column(DateTime, nullable=True, comment='最后跟进时间')
    next_follow_at = Column(DateTime, nullable=True, comment='下次跟进时间')
    remark = Column(Text, nullable=True, comment='备注')
    # ---- 主表定稿新增（客户管理） ----
    norm_name = Column(String(200), nullable=True, index=True, comment='归一化名称（去空格/全半角/大小写，查重用）')
    department_id = Column(BigInteger, ForeignKey('departments.id'), nullable=True, comment='归属部门ID（数据范围“本部门”）')
    channel_id = Column(BigInteger, ForeignKey('channels.id'), nullable=True, comment='首次来源渠道ID')
    pool_reason = Column(String(30), nullable=True, comment='进公海原因：no_follow 未跟进 / manual 手动 / limit 超上限')
    parsed_phone = Column(String(30), nullable=True, index=True, comment='主联系人手机号归一化（查重用）')
    first_deal_at = Column(DateTime, nullable=True, comment='首次成交时间')
    extra_json = Column(JSON, nullable=True, comment='自定义字段值（按 field_defs.code 存取）')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    owner = relationship('User', foreign_keys=[owner_id])
    tags = relationship('CustomerTag', secondary=customer_tag_relations, back_populates='customers')


class CustomerTag(Base):
    """客户标签表"""
    __tablename__ = 'customer_tags'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    name = Column(String(50), nullable=False, unique=True, comment='标签名称')
    color = Column(String(10), nullable=False, default='#1890ff', comment='标签颜色')
    description = Column(String(255), nullable=True, comment='标签描述')
    sort_order = Column(BigInteger, nullable=False, default=0, comment='排序顺序')
    status = Column(BigInteger, nullable=False, default=1, comment='状态')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    
    # 关系
    customers = relationship('Customer', secondary=customer_tag_relations, back_populates='tags')