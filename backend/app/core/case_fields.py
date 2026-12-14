"""案件字段字典：原在线表格列名 → 数据库字段的映射与字段定义种子。

归一规则：去掉列名里的「---xxx」「（xxx）」后缀/说明后取主名。
四张业务表（主表/待完结/完结表/律所三方）列名略有出入，统一归到同一套 35 个存储字段。
「已服务天数」为计算字段，不落库。
"""

# 原表归一名 -> 模型属性名
CASE_FIELD_ALIASES = {
    '签订日期': 'sign_date',
    '客户名称': 'customer_name',
    '合同类型': 'contract_type',
    '债务人名称': 'debtor_name',
    '欠款金额': 'debt_amount',
    '简要情况': 'brief',
    '累计回款金额': 'repaid_amount',
    '启动服务日期': 'service_start_date',
    '已服务天数': 'service_days',          # 计算字段，不存
    '累计催收次数': 'collection_count',
    '是否发律师函': 'lawyer_letter',
    '是否同意立案': 'agree_filing',
    '立案进度': 'filing_progress',
    '案件执行情况': 'execution_status',
    '立案法院': 'court',
    '法院联系电话': 'court_phone',
    '立案提交日期': 'filing_submit_date',
    '立案通过时间': 'filing_pass_date',
    '保全日': 'preservation_date',
    '保全裁定日': 'preservation_ruling_date',
    '材料邮寄时间': 'mail_date',
    '邮寄单号': 'tracking_no',
    '缴纳诉讼费时间': 'fee_pay_date',
    '案件号': 'case_no',
    '开庭时间': 'hearing_date',
    '判决日': 'judgment_date',
    '判决生效日': 'judgment_effective_date',
    '判决书生效时间': 'judgment_effective_date',
    '备注': 'remark',
    '服务结果': 'service_result',
    '法务专员': 'legal_specialist',
    '业务人员': 'sales_person',
    '管户经理': 'account_manager',
    '管护经理': 'account_manager',
    '服务机构': 'service_org',
    '审核意见': 'review_opinion',
    '代账情况': 'accounting_status',
}

# 字段定义种子（顺序即界面默认顺序）
# (code, label, field_type, is_computed, help_text)
CASE_FIELD_SEED = [
    ('sign_date', '签订日期', 'date', 0, ''),
    ('customer_name', '客户名称', 'text', 0, ''),
    ('contract_type', '合同类型', 'text', 0, ''),
    ('debtor_name', '债务人名称', 'text', 0, '材料状态现以「材料状态」字段记录'),
    ('debt_amount', '欠款金额', 'number', 0, ''),
    ('brief', '简要情况', 'textarea', 0, '原表：各业务经理负责'),
    ('repaid_amount', '累计回款金额', 'number', 0, ''),
    ('service_start_date', '启动服务日期', 'date', 0, ''),
    ('service_days', '已服务天数', 'number', 1, '计算字段：今天 − 启动服务日期，不存值'),
    ('collection_count', '累计催收次数', 'number', 0, ''),
    ('lawyer_letter', '是否发律师函', 'text', 0, ''),
    ('agree_filing', '是否同意立案', 'text', 0, ''),
    ('filing_progress', '立案进度', 'text', 0, '原表：各业务经理 / 童燕填写'),
    ('execution_status', '案件执行情况', 'text', 0, '原表：各业务经理负责'),
    ('court', '立案法院', 'text', 0, '原表：小尔同学 / 童燕'),
    ('court_phone', '法院联系电话', 'text', 0, ''),
    ('filing_submit_date', '立案提交日期', 'date', 0, '原表：小尔同学 / 童燕'),
    ('filing_pass_date', '立案通过时间', 'date', 0, '原表：小意 / 陶勇'),
    ('preservation_date', '保全日', 'date', 0, '原表：各业务经理填写'),
    ('preservation_ruling_date', '保全裁定日', 'date', 0, ''),
    ('mail_date', '材料邮寄时间', 'date', 0, '原表：小乐 / 陶勇'),
    ('tracking_no', '邮寄单号', 'text', 0, '原表：小乐 / 陶勇'),
    ('fee_pay_date', '缴纳诉讼费时间', 'date', 0, ''),
    ('case_no', '案件号', 'text', 0, ''),
    ('hearing_date', '开庭时间', 'date', 0, '原表：各业务经理负责'),
    ('judgment_date', '判决日', 'date', 0, ''),
    ('judgment_effective_date', '判决生效日', 'date', 0, '律所三方表列名为「判决书生效时间」'),
    ('remark', '备注（特别事项）', 'textarea', 0, ''),
    ('service_result', '服务结果', 'text', 0, ''),
    ('legal_specialist', '法务专员', 'text', 0, ''),
    ('sales_person', '业务人员', 'text', 0, '完结表无此列，律所三方表重复两次'),
    ('account_manager', '管户经理', 'text', 0, '待完结表写作「管护经理」'),
    ('service_org', '服务机构', 'text', 0, '三方或自营'),
    ('review_opinion', '审核意见', 'text', 0, ''),
    ('accounting_status', '代账情况', 'text', 0, ''),
    ('material_status', '材料状态', 'select', 0, '原表用债务人名称字体颜色表达：红=材料齐全、绿=材料签字、立案后取消颜色'),
    ('extra', '自定义字段', 'json', 0, '界面不可直接编辑，由自定义字段写入'),
]

# 数值字段与整数字段（导入时做类型转换）
NUMERIC_FIELDS = {'debt_amount', 'repaid_amount'}
INT_FIELDS = {'collection_count'}


def normalize_col(title: str) -> str:
    """去掉列名后缀说明：'立案法院---小尔同学' → '立案法院'；'备注（特别事项）' → '备注'。"""
    title = (title or '').strip()
    for sep in ('---', '——', '—', '（', '('):
        if sep in title:
            title = title.split(sep, 1)[0]
    return title.strip()
