"""
交付扩展模型：服务单参与人 / 节点执行日志 / 案件当事人
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Date, Text, Numeric, JSON, ForeignKey, Index
from sqlalchemy.sql import func
from app.core.database import Base


class ServiceMember(Base):
    """服务单参与人（主办/协办/助理等）"""
    __tablename__ = 'service_members'
    __table_args__ = (
        Index('uq_service_member', 'service_id', 'user_id', unique=True),
        Index('ix_service_members_user', 'user_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=False, comment='服务单ID')
    user_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='参与人ID')
    member_role = Column(String(20), nullable=False, default='member', comment='角色：lead 主办 / co 协办 / assistant 助理 / member 其他')
    joined_at = Column(DateTime, nullable=False, server_default=func.now(), comment='加入时间')
    remark = Column(String(255), nullable=True, comment='备注')
    created_by = Column(BigInteger, nullable=True, comment='添加人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class ServiceStageLog(Base):
    """服务节点执行日志（生成当期任务、完成、重开、提醒等）"""
    __tablename__ = 'service_stage_logs'
    __table_args__ = (
        Index('ix_service_stage_logs_stage', 'stage_id'),
        Index('ix_service_stage_logs_service', 'service_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    stage_id = Column(BigInteger, ForeignKey('service_stages.id'), nullable=False, comment='节点ID')
    service_id = Column(BigInteger, ForeignKey('services.id'), nullable=False, comment='服务单ID')
    action = Column(String(20), nullable=False, comment='动作：created 生成 / completed 完成 / reopened 重开 / reminded 提醒 / skipped 跳过')
    operator_id = Column(BigInteger, nullable=True, comment='操作人ID')
    content = Column(Text, nullable=True, comment='说明/备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='时间')


class CaseParty(Base):
    """案件当事人（原告/被告/第三人/债务人，可多方）"""
    __tablename__ = 'case_parties'
    __table_args__ = (
        Index('ix_case_parties_case', 'case_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    case_id = Column(BigInteger, nullable=False, comment='案件ID')
    party_type = Column(String(20), nullable=False, default='debtor', comment='当事人类型：plaintiff 原告 / defendant 被告 / third 第三人 / debtor 债务人 / other 其他')
    name = Column(String(200), nullable=False, comment='姓名/名称')
    id_type = Column(String(20), nullable=True, comment='证件类型')
    id_no = Column(String(50), nullable=True, comment='证件号')
    phone = Column(String(30), nullable=True, comment='联系电话')
    address = Column(String(255), nullable=True, comment='地址')
    debt_amount = Column(Numeric(14, 2), nullable=True, comment='该当事人欠款金额')
    is_primary = Column(Integer, nullable=False, default=0, comment='是否主要当事人（原债务人字段迁为 1）')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')
