"""
案件进度与字段定义模型（融合工作台在线表格后的数据库模型）
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, Text, Numeric, JSON, Index
from sqlalchemy.sql import func

from app.core.database import Base

_PK = BigInteger().with_variant(Integer, "sqlite")


class Case(Base):
    """案件进度表：原在线文档四张业务表（主表/待完结/完结表/律所三方）合并为一张"""
    __tablename__ = 'cases'

    id = Column(_PK, primary_key=True, autoincrement=True, comment='主键ID')
    source_sheet = Column(String(20), nullable=False, default='主表', index=True,
                          comment='原始来源表：主表/待完结/完结表/律所三方')
    source_row = Column(Integer, nullable=True, comment='原在线表行号（迁移对账用）')

    # ---- 原 30+ 列归并后的业务字段 ----
    sign_date = Column(String(50), nullable=True, comment='签订日期')
    customer_name = Column(String(200), nullable=True, index=True, comment='客户名称')
    contract_type = Column(String(50), nullable=True, comment='合同类型')
    debtor_name = Column(String(200), nullable=True, index=True, comment='债务人名称')
    debt_amount = Column(Numeric(14, 2), nullable=True, comment='欠款金额')
    brief = Column(Text, nullable=True, comment='简要情况')
    repaid_amount = Column(Numeric(14, 2), nullable=True, comment='累计回款金额')
    service_start_date = Column(String(50), nullable=True, comment='启动服务日期')
    collection_count = Column(Integer, nullable=True, comment='累计催收次数')
    lawyer_letter = Column(String(20), nullable=True, comment='是否发律师函')
    agree_filing = Column(String(20), nullable=True, comment='是否同意立案')
    filing_progress = Column(String(200), nullable=True, comment='立案进度')
    execution_status = Column(String(300), nullable=True, comment='案件执行情况')
    court = Column(String(100), nullable=True, comment='立案法院')
    court_phone = Column(String(50), nullable=True, comment='法院联系电话')
    filing_submit_date = Column(String(100), nullable=True, comment='立案提交日期')
    filing_pass_date = Column(String(100), nullable=True, comment='立案通过时间')
    preservation_date = Column(String(100), nullable=True, comment='保全日')
    preservation_ruling_date = Column(String(100), nullable=True, comment='保全裁定日')
    mail_date = Column(String(100), nullable=True, comment='材料邮寄时间')
    tracking_no = Column(String(100), nullable=True, comment='邮寄单号')
    fee_pay_date = Column(Text, nullable=True, comment='缴纳诉讼费时间')
    case_no = Column(String(100), nullable=True, comment='案件号')
    hearing_date = Column(String(100), nullable=True, comment='开庭时间')
    judgment_date = Column(Text, nullable=True, comment='判决日')
    judgment_effective_date = Column(String(100), nullable=True, comment='判决生效日')
    remark = Column(Text, nullable=True, comment='备注（特别事项）')
    service_result = Column(String(100), nullable=True, comment='服务结果')
    legal_specialist = Column(String(50), nullable=True, comment='法务专员')
    sales_person = Column(String(50), nullable=True, comment='业务人员')
    account_manager = Column(String(50), nullable=True, comment='管户经理')
    service_org = Column(String(30), nullable=True, comment='服务机构（三方或自营）')
    review_opinion = Column(Text, nullable=True, comment='审核意见')
    accounting_status = Column(String(300), nullable=True, comment='代账情况')

    # ---- 新增的业务状态字段（原表格靠字体颜色表达） ----
    material_status = Column(String(20), nullable=True, default='', comment='材料状态（原债务人名称颜色语义）')
    row_color = Column(String(20), nullable=True, default='', comment='行标色 ARGB（原在线表格行背景色，工作台同步）')

    # ---- 自定义字段与系统字段 ----
    extra = Column(JSON, nullable=True, comment='自定义字段值（按 field_defs.code 存取）')
    # ---- 主表定稿新增：案件作为法律服务扩展表，挂服务单/客户/合同/法院/我方主体 ----
    customer_id = Column(BigInteger, nullable=True, index=True, comment='客户ID（必挂客户主档）')
    service_id = Column(BigInteger, nullable=True, index=True, comment='服务单ID（案件=法律模板服务单的扩展信息）')
    contract_id = Column(BigInteger, nullable=True, comment='合同ID（可选）')
    court_id = Column(BigInteger, nullable=True, comment='法院字典ID（courts.id）')
    legal_entity_id = Column(BigInteger, nullable=True, comment='我方签约主体ID')
    extra_json = Column(JSON, nullable=True, comment='扩展字段值（通用 field_defs 用）')

    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    updated_by = Column(BigInteger, nullable=True, comment='更新人ID')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')

    __table_args__ = (
        Index('ix_cases_sheet_row', 'source_sheet', 'source_row'),
    )


class CaseNote(Base):
    """跟进记录（案件跟踪/备注流水）：一行一条，不再是一格文字"""
    __tablename__ = 'case_notes'

    id = Column(_PK, primary_key=True, autoincrement=True, comment='主键ID')
    case_id = Column(BigInteger, nullable=True, index=True, comment='关联案件ID（可空，迁移时按来源表+行号回填）')
    note_date = Column(String(30), nullable=True, comment='跟进日期')
    author = Column(String(50), nullable=True, comment='记录人')
    client = Column(String(100), nullable=True, comment='客户名称')
    debtor = Column(String(100), nullable=True, comment='债务人')
    case_no = Column(String(100), nullable=True, comment='案件号')
    content = Column(Text, nullable=False, comment='跟进内容')
    source_sheet = Column(String(20), nullable=True, comment='来源表（主表/待完结/完结表/律所三方）')
    source_row = Column(Integer, nullable=True, comment='来源行业务表行号')
    source_note_row = Column(Integer, nullable=True, comment='来源跟进记录表行号（迁移对账用）')

    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment='更新时间')
    created_by = Column(BigInteger, nullable=True, comment='创建人ID')
    is_deleted = Column(Integer, nullable=False, default=0, comment='是否删除')
    # ---- 主表定稿新增：案件跟进也算客户跟踪；发布后只追加，可标无效 ----
    is_valid = Column(Integer, nullable=False, default=1, comment='是否有效跟进 1有效 0已标无效')
    invalidated_by = Column(BigInteger, nullable=True, comment='标无效操作人ID')
    invalidated_at = Column(DateTime, nullable=True, comment='标无效时间')
    invalid_reason = Column(String(255), nullable=True, comment='标无效原因')

    __table_args__ = (
        Index('ix_case_notes_sheet_row', 'source_sheet', 'source_row'),
    )


class FieldDef(Base):
    """字段定义表：字段管理模块的数据结构，支持系统字段与自定义字段"""
    __tablename__ = 'field_defs'

    id = Column(_PK, primary_key=True, autoincrement=True, comment='主键ID')
    entity = Column(String(30), nullable=False, default='case', index=True, comment='所属实体：customer/contact/contract/service/case/payment 等（通用化）')
    code = Column(String(50), nullable=False, comment='字段编码（不可改，唯一）')
    label = Column(String(50), nullable=False, comment='显示名')
    field_type = Column(String(20), nullable=False, default='text',
                        comment='类型：text/number/date/select/multiselect/textarea/user')
    options = Column(JSON, nullable=True, comment='下拉选项值列表')
    default_value = Column(String(200), nullable=True, comment='默认值')
    is_required = Column(Integer, nullable=False, default=0, comment='是否必填')
    is_system = Column(Integer, nullable=False, default=0, comment='是否系统字段（1=程序依赖，界面不可删改类型）')
    is_computed = Column(Integer, nullable=False, default=0, comment='是否计算字段（不存值，如已服务天数）')
    sort_order = Column(Integer, nullable=False, default=0, comment='排序')
    visible_roles = Column(String(200), nullable=True, comment='可见角色（逗号分隔，空=全部）')
    editable_roles = Column(String(200), nullable=True, comment='可编辑角色（逗号分隔，空=全部）')
    help_text = Column(String(200), nullable=True, comment='字段说明/填写归属提示')
    dict_type = Column(String(50), nullable=True, comment='字典分类（field_type=select 时可选，来源 dict_items.dict_type；为空则用 options）')
    status = Column(Integer, nullable=False, default=1, comment='状态：1启用 0停用（软删除，保留数据）')
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    created_by = Column(BigInteger, nullable=True)
    updated_by = Column(BigInteger, nullable=True)

    __table_args__ = (
        Index('ux_field_defs_entity_code', 'entity', 'code', unique=True),
    )
