"""
客户扩展与公共能力模型（主表定稿新增）
联系人 / 客户别名 / 跨部门协作人 / 导入批次与原始数据 / 统一附件 / 跟进评论与反馈要求 /
统一提醒 / 站内通知 / 通用审批规则与审批单
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Text, Numeric, JSON, ForeignKey, Index
from sqlalchemy.sql import func
from app.core.database import Base


class Contact(Base):
    """客户联系人子表（一客多联系人）"""
    __tablename__ = 'contacts'
    __table_args__ = (
        Index('ix_contacts_customer', 'customer_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    name = Column(String(50), nullable=False, comment='姓名')
    position = Column(String(50), nullable=True, comment='职务')
    phone = Column(String(30), nullable=True, comment='手机号')
    wechat = Column(String(60), nullable=True, comment='微信号')
    email = Column(String(100), nullable=True, comment='邮箱')
    is_primary = Column(Integer, nullable=False, default=0, comment='是否主联系人')
    remark = Column(String(255), nullable=True, comment='备注')
    extra_json = Column(JSON, nullable=True, comment='扩展字段值')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class CustomerAlias(Base):
    """客户别名（简称、曾用名、案件里的不同写法），用于查重、搜索、归并"""
    __tablename__ = 'customer_aliases'
    __table_args__ = (
        Index('ix_customer_aliases_customer', 'customer_id'),
        Index('ix_customer_aliases_norm', 'norm_alias'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    alias = Column(String(200), nullable=False, comment='别名原文')
    norm_alias = Column(String(200), nullable=False, comment='归一化别名（去空格/全半角/大小写，查重用）')
    source = Column(String(20), nullable=False, default='manual', comment='来源：manual 手工 / import 导入 / case_migrate 案件迁移')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class CustomerCollaborator(Base):
    """客户跨部门协作人：可看可写客户及名下业务跟进，不设权限档位"""
    __tablename__ = 'customer_collaborators'
    __table_args__ = (
        Index('ix_customer_collab_customer', 'customer_id'),
        Index('ix_customer_collab_user', 'user_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    customer_id = Column(BigInteger, ForeignKey('customers.id'), nullable=False, comment='客户ID')
    user_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='协作人ID')
    dept_id = Column(BigInteger, nullable=True, comment='协作人所属部门ID（冗余，便于按部门看协作）')
    added_by = Column(BigInteger, nullable=True, comment='添加人ID')
    status = Column(Integer, nullable=False, default=1, comment='状态 1有效 0已移除')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='添加时间')
    removed_at = Column(DateTime, nullable=True, comment='移除时间')


class ImportBatch(Base):
    """导入批次（简道云/旧案件等）"""
    __tablename__ = 'import_batches'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    batch_no = Column(String(30), nullable=False, unique=True, comment='批次号')
    source = Column(String(30), nullable=False, comment='来源：jiandaoyun 简道云 / cases 案件 / other')
    file_name = Column(String(255), nullable=True, comment='源文件名')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending 待处理 / running 处理中 / done 已完成 / failed 失败')
    total_rows = Column(Integer, nullable=False, default=0, comment='总行数')
    success_rows = Column(Integer, nullable=False, default=0, comment='成功行数')
    fail_rows = Column(Integer, nullable=False, default=0, comment='失败行数')
    report_path = Column(String(500), nullable=True, comment='异常清单/报告路径')
    remark = Column(Text, nullable=True, comment='备注')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    started_at = Column(DateTime, nullable=True, comment='开始时间')
    finished_at = Column(DateTime, nullable=True, comment='结束时间')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')


class ImportRaw(Base):
    """导入原始数据暂存（整条原样保存，映射失败可追溯重跑）"""
    __tablename__ = 'import_raw'
    __table_args__ = (
        Index('ix_import_raw_batch', 'batch_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    batch_id = Column(BigInteger, ForeignKey('import_batches.id'), nullable=False, comment='批次ID')
    entity = Column(String(30), nullable=False, default='customer', comment='目标实体：customer/contact/follow_record/attachment')
    raw_json = Column(JSON, nullable=True, comment='原始记录（整条原样）')
    mapped_json = Column(JSON, nullable=True, comment='映射后数据')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending/success/failed/skipped')
    error = Column(Text, nullable=True, comment='失败原因')
    target_table = Column(String(50), nullable=True, comment='落库目标表')
    target_id = Column(BigInteger, nullable=True, comment='落库目标ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')


class Attachment(Base):
    """统一附件（按业务类型+业务ID 挂到客户/联系人/合同/服务单/案件/收款等）"""
    __tablename__ = 'attachments'
    __table_args__ = (
        Index('ix_attachments_biz', 'entity_type', 'entity_id'),
        # 签名下载每次需按路径做等值校验（附件作废后链接立即失效），故为 file_path 建索引
        Index('ix_attachments_file_path', 'file_path'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    entity_type = Column(String(30), nullable=False, comment='业务类型：customer/contact/contract/service/case/payment/expense/payout/approval')
    entity_id = Column(BigInteger, nullable=False, comment='业务ID')
    file_name = Column(String(255), nullable=False, comment='文件名')
    file_path = Column(String(500), nullable=True, comment='本地路径/对象存储 key')
    file_url = Column(String(500), nullable=True, comment='访问 URL')
    file_size = Column(BigInteger, nullable=True, comment='文件大小（字节）')
    mime_type = Column(String(100), nullable=True, comment='文件类型')
    remark = Column(String(255), nullable=True, comment='备注')
    uploaded_by = Column(BigInteger, nullable=True, comment='上传人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='上传时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class RecordComment(Base):
    """通用评论表：客户跟进/案件跟进下的管理人员评论，可要求反馈指定回应人与截止时间"""
    __tablename__ = 'record_comments'
    __table_args__ = (
        Index('ix_record_comments_target', 'target_type', 'target_id'),
        Index('ix_record_comments_feedback_user', 'feedback_user_id', 'feedback_status'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    target_type = Column(String(20), nullable=False, comment='记录类型：follow_record 客户跟进 / case_note 案件跟进')
    target_id = Column(BigInteger, nullable=False, comment='记录ID')
    commenter_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='评论人ID')
    content = Column(Text, nullable=False, comment='评论内容')
    requires_feedback = Column(Integer, nullable=False, default=0, comment='是否要求反馈')
    feedback_user_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='被要求回应人ID')
    due_at = Column(DateTime, nullable=True, comment='反馈截止时间')
    feedback_status = Column(String(20), nullable=True, comment='回应状态：pending 待回应 / replied 已回应 / overdue 已逾期 / closed 已关闭')
    replied_at = Column(DateTime, nullable=True, comment='回应时间')
    reply_content = Column(Text, nullable=True, comment='回应内容')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='评论时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Reminder(Base):
    """统一提醒/待办（首页汇总）"""
    __tablename__ = 'reminders'
    __table_args__ = (
        Index('ix_reminders_owner_status', 'owner_id', 'status'),
        Index('ix_reminders_biz', 'biz_type', 'biz_id'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    reminder_type = Column(String(30), nullable=False, comment='类型：customer_follow/contract_expire/contract_renew/service_stage/payment_plan/feedback/approval/pool_transfer/case_deadline')
    biz_type = Column(String(30), nullable=True, comment='关联业务类型')
    biz_id = Column(BigInteger, nullable=True, comment='关联业务ID')
    customer_id = Column(BigInteger, nullable=True, comment='客户ID（可选）')
    title = Column(String(200), nullable=False, comment='标题')
    content = Column(Text, nullable=True, comment='内容')
    remind_at = Column(DateTime, nullable=False, comment='提醒时间')
    owner_id = Column(BigInteger, nullable=True, comment='负责人/处理人ID')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending 待处理 / done 已完成 / cancelled 已取消')
    done_at = Column(DateTime, nullable=True, comment='完成时间')
    done_by = Column(BigInteger, nullable=True, comment='完成人ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Notification(Base):
    """站内通知（按接收人记录已读、企微推送状态）"""
    __tablename__ = 'notifications'
    __table_args__ = (
        Index('ix_notifications_user_read', 'user_id', 'is_read'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    user_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='接收人ID')
    notif_type = Column(String(30), nullable=False, comment='通知类型：feedback_request/feedback_reply/feedback_overdue/approval/transfer/reminder/system')
    title = Column(String(200), nullable=False, comment='标题')
    content = Column(Text, nullable=True, comment='内容')
    biz_type = Column(String(30), nullable=True, comment='关联业务类型')
    biz_id = Column(BigInteger, nullable=True, comment='关联业务ID')
    is_read = Column(Integer, nullable=False, default=0, comment='是否已读')
    read_at = Column(DateTime, nullable=True, comment='已读时间')
    wecom_push_status = Column(String(20), nullable=False, default='pending', comment='企微推送：pending 待推 / sent 已推 / failed 失败 / skipped 未推')
    wecom_pushed_at = Column(DateTime, nullable=True, comment='企微推送时间')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')


class ApprovalRule(Base):
    """通用审批规则（哪类审批、什么条件触发、谁批、超时多久转上级）"""
    __tablename__ = 'approval_rules'

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    name = Column(String(100), nullable=False, comment='规则名称')
    approval_type = Column(String(30), nullable=False, comment='审批类型：customer_create 新建客户/contract 合同/transfer 划转/payout 对外付款/expense 费用')
    condition_json = Column(JSON, nullable=True, comment='触发条件（如 {"amount_gt": 50000, "below_standard": true}）')
    approver_type = Column(String(20), nullable=False, default='direct_manager', comment='审批人类型：specific 指定人 / role 指定角色 / direct_manager 部门主管 / boss 老板')
    approver_id = Column(BigInteger, nullable=True, comment='指定审批人ID')
    approver_role_id = Column(BigInteger, nullable=True, comment='指定审批角色ID')
    timeout_hours = Column(Integer, nullable=True, default=24, comment='超时小时数，超时转上级')
    escalate_to_id = Column(BigInteger, nullable=True, comment='超时转给谁（上级/管理员）')
    sort_order = Column(Integer, nullable=False, default=0, comment='优先级（越小越先匹配）')
    status = Column(Integer, nullable=False, default=1, comment='状态')
    remark = Column(String(255), nullable=True, comment='备注')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')


class Approval(Base):
    """通用审批单（新建客户、合同、划转、付款、费用共用）"""
    __tablename__ = 'approvals'
    __table_args__ = (
        Index('ix_approvals_biz', 'biz_type', 'biz_id'),
        Index('ix_approvals_status', 'status'),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    approval_no = Column(String(30), nullable=False, unique=True, comment='审批单号')
    approval_type = Column(String(30), nullable=False, comment='审批类型')
    biz_type = Column(String(30), nullable=False, comment='业务对象类型')
    biz_id = Column(BigInteger, nullable=True, comment='业务对象ID')
    title = Column(String(200), nullable=False, comment='审批标题')
    applicant_id = Column(BigInteger, ForeignKey('users.id'), nullable=False, comment='申请人ID')
    amount = Column(Numeric(15, 2), nullable=True, comment='涉及金额（可选）')
    content_json = Column(JSON, nullable=True, comment='审批内容快照（如新建客户名称、合同金额、划转理由）')
    rule_id = Column(BigInteger, nullable=True, comment='匹配到的规则ID')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending 待审批 / approved 已通过 / rejected 已驳回 / escalated 超时已转上级 / cancelled 已撤销')
    handler_id = Column(BigInteger, nullable=True, comment='当前审批人ID')
    handled_at = Column(DateTime, nullable=True, comment='审批时间')
    opinion = Column(String(500), nullable=True, comment='审批意见')
    due_at = Column(DateTime, nullable=True, comment='审批截止时间')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='申请时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')
