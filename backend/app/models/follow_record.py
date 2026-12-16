"""
跟进记录模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class FollowRecord(Base):
    """跟进记录表"""
    __tablename__ = 'follow_records'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    follow_type = Column(String(20), nullable=False, comment='跟进类型：phone-电话，visit-拜访，email-邮件，wechat-微信，other-其他')
    follow_content = Column(Text, nullable=False, comment='跟进内容')
    follow_result = Column(String(50), nullable=True, comment='跟进结果')
    next_follow_at = Column(DateTime, nullable=True, comment='下次跟进时间')
    next_follow_content = Column(Text, nullable=True, comment='下次跟进计划')
    created_by = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(BigInteger, nullable=False, default=0, comment='是否删除')
    # ---- 主表定稿新增：防“刷记录”，发布后只追加；主管可标无效跟进（不计入跟踪、不重置划转倒计时） ----
    is_valid = Column(BigInteger, nullable=False, default=1, comment='是否有效跟进 1有效 0主管已标无效')
    invalidated_by = Column(BigInteger, nullable=True, comment='标无效操作人ID')
    invalidated_at = Column(DateTime, nullable=True, comment='标无效时间')
    invalid_reason = Column(String(255), nullable=True, comment='标无效原因')
    
    # 关系
    customer = relationship('Customer', foreign_keys=[customer_id])
    creator = relationship('User', foreign_keys=[created_by])
