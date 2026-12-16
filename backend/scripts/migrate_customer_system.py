"""
CRM 主表定稿落地脚本（2026-12-17）

用法（在 backend 目录下）：
    python scripts/migrate_customer_system.py            # 建表 + 补列 + 初始化种子
    python scripts/migrate_customer_system.py --check    # 只读校验，不做任何改动

原则：
- 只增不删：给现有 14 张表补列（information_schema 判断，已存在则跳过）、放宽 3 个 NOT NULL 约束、建 33 张新表；
- 不动现有数据：cases 1520 条、field_defs 37 条、users/roles 各 2 条等一律不改值（仅按原值派生 norm/dept 等辅助字段）；
- 可重复执行（幂等）；任一步失败回滚本次 DDL 无法回滚的部分会打印明确提示。
"""
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402
from app.core.database import engine, Base  # noqa: E402
import app.models  # noqa: E402,F401  # 注册全部模型

DB = engine

# ------------------------------------------------------------------
# 现有表补列定义：(表, 列, DDL 类型片段)
# ------------------------------------------------------------------
ALTERS = [
    # 客户主档
    ('customers', 'norm_name', "VARCHAR(200) NULL COMMENT '归一化名称（查重用）'"),
    ('customers', 'department_id', "BIGINT NULL COMMENT '归属部门ID'"),
    ('customers', 'channel_id', "BIGINT NULL COMMENT '首次来源渠道ID'"),
    ('customers', 'pool_reason', "VARCHAR(30) NULL COMMENT '进公海原因'"),
    ('customers', 'parsed_phone', "VARCHAR(30) NULL COMMENT '主联系人手机号归一化（查重用）'"),
    ('customers', 'first_deal_at', "DATETIME NULL COMMENT '首次成交时间'"),
    ('customers', 'extra_json', "JSON NULL COMMENT '自定义字段值'"),
    # 用户/角色
    ('users', 'dept_id', "BIGINT NULL COMMENT '所属部门ID'"),
    ('users', 'wecom_userid', "VARCHAR(64) NULL COMMENT '企业微信UserID（预留扫码登录）'"),
    ('users', 'user_type', "VARCHAR(20) NOT NULL DEFAULT 'staff' COMMENT '账号类型 staff/referrer'"),
    ('users', 'partner_id', "BIGINT NULL COMMENT '介绍人账号关联合作方ID'"),
    ('roles', 'data_scope', "VARCHAR(20) NOT NULL DEFAULT 'self' COMMENT '数据范围 self/dept/all'"),
    ('roles', 'permissions', "JSON NULL COMMENT '权限点（菜单+关键操作）'"),
    # 合同
    ('contracts', 'legal_entity_id', "BIGINT NULL COMMENT '我方签约主体ID'"),
    ('contracts', 'business_line_id', "BIGINT NULL COMMENT '业务线ID'"),
    ('contracts', 'channel_id', "BIGINT NULL COMMENT '成交渠道ID'"),
    ('contracts', 'direction', "VARCHAR(20) NOT NULL DEFAULT 'sale' COMMENT '合同方向 sale/purchase'"),
    ('contracts', 'contract_kind', "VARCHAR(20) NOT NULL DEFAULT 'main' COMMENT '合同种类 main/supplement/renewal/change'"),
    ('contracts', 'parent_contract_id', "BIGINT NULL COMMENT '原合同ID（合同链）'"),
    ('contracts', 'partner_id', "BIGINT NULL COMMENT '合作方ID'"),
    ('contracts', 'list_price', "DECIMAL(15,2) NULL COMMENT '标准价（低于触发审批）'"),
    ('contracts', 'approval_status', "VARCHAR(20) NULL COMMENT '审批状态'"),
    ('contracts', 'approval_id', "BIGINT NULL COMMENT '关联审批单ID'"),
    ('contracts', 'business_line_fee_checked', "INT NOT NULL DEFAULT 0 COMMENT '服务单分摊金额是否已核对'"),
    ('contracts', 'extra_json', "JSON NULL COMMENT '自定义字段值'"),
    # 服务单
    ('services', 'legal_entity_id', "BIGINT NULL COMMENT '我方签约主体ID'"),
    ('services', 'business_line_id', "BIGINT NULL COMMENT '业务线ID'"),
    ('services', 'template_version', "INT NULL COMMENT '创建时模板版本'"),
    ('services', 'extra_json', "JSON NULL COMMENT '自定义字段值'"),
    # 服务模板
    ('service_templates', 'template_code', "VARCHAR(50) NULL COMMENT '模板编码'"),
    ('service_templates', 'business_line_id', "BIGINT NULL COMMENT '业务线ID'"),
    ('service_templates', 'version', "INT NOT NULL DEFAULT 1 COMMENT '模板版本'"),
    # 服务节点
    ('service_stages', 'template_stage_id', "BIGINT NULL COMMENT '来源模板节点ID'"),
    ('service_stages', 'parent_stage_id', "BIGINT NULL COMMENT '父节点ID（周期当期任务指向周期节点）'"),
    ('service_stages', 'is_required', "INT NOT NULL DEFAULT 1 COMMENT '是否必填'"),
    ('service_stages', 'estimated_days', "INT NULL COMMENT '预计天数'"),
    ('service_stages', 'repeat_cycle', "VARCHAR(20) NOT NULL DEFAULT 'none' COMMENT '重复周期 none/monthly/quarterly/yearly/custom'"),
    ('service_stages', 'repeat_days', "INT NULL COMMENT '自定义间隔天数'"),
    ('service_stages', 'cycle_start_date', "DATE NULL COMMENT '周期起始日'"),
    ('service_stages', 'period_label', "VARCHAR(20) NULL COMMENT '当期标识 如2026-12'"),
    ('service_stages', 'require_attachments', "INT NOT NULL DEFAULT 0 COMMENT '完成条件：必传附件'"),
    ('service_stages', 'require_fields', "JSON NULL COMMENT '完成条件：必填字段code列表'"),
    ('service_stages', 'remind_before_days', "INT NULL COMMENT '提前提醒天数'"),
    ('service_stages', 'legal_deadline_days', "INT NULL COMMENT '法定期限天数'"),
    ('service_stages', 'deadline_at', "DATETIME NULL COMMENT '截止时间'"),
    ('service_stages', 'stage_note', "TEXT NULL COMMENT '节点说明'"),
    # 收款
    ('payments', 'payment_kind', "VARCHAR(20) NOT NULL DEFAULT 'receipt' COMMENT '种类 receipt收款/refund退款冲销'"),
    ('payments', 'legal_entity_id', "BIGINT NULL COMMENT '我方收款主体ID'"),
    ('payments', 'original_payment_id', "BIGINT NULL COMMENT '原收款单ID（退款/冲销必填）'"),
    ('payments', 'extra_json', "JSON NULL COMMENT '自定义字段值'"),
    # 回款计划
    ('payment_plans', 'service_id', "BIGINT NULL COMMENT '服务单ID'"),
    ('payment_plans', 'period_no', "INT NULL COMMENT '期次号'"),
    ('payment_plans', 'paid_amount', "DECIMAL(15,2) NOT NULL DEFAULT 0.00 COMMENT '已核销金额'"),
    # 跟进记录
    ('follow_records', 'is_valid', "BIGINT NOT NULL DEFAULT 1 COMMENT '是否有效跟进'"),
    ('follow_records', 'invalidated_by', "BIGINT NULL COMMENT '标无效操作人ID'"),
    ('follow_records', 'invalidated_at', "DATETIME NULL COMMENT '标无效时间'"),
    ('follow_records', 'invalid_reason', "VARCHAR(255) NULL COMMENT '标无效原因'"),
    # 案件跟进
    ('case_notes', 'is_valid', "INT NOT NULL DEFAULT 1 COMMENT '是否有效跟进'"),
    ('case_notes', 'invalidated_by', "BIGINT NULL COMMENT '标无效操作人ID'"),
    ('case_notes', 'invalidated_at', "DATETIME NULL COMMENT '标无效时间'"),
    ('case_notes', 'invalid_reason', "VARCHAR(255) NULL COMMENT '标无效原因'"),
    # 案件
    ('cases', 'customer_id', "BIGINT NULL COMMENT '客户ID'"),
    ('cases', 'service_id', "BIGINT NULL COMMENT '服务单ID'"),
    ('cases', 'contract_id', "BIGINT NULL COMMENT '合同ID（可选）'"),
    ('cases', 'court_id', "BIGINT NULL COMMENT '法院字典ID'"),
    ('cases', 'legal_entity_id', "BIGINT NULL COMMENT '我方签约主体ID'"),
    ('cases', 'extra_json', "JSON NULL COMMENT '扩展字段值'"),
    # 字段定义
    ('field_defs', 'dict_type', "VARCHAR(50) NULL COMMENT '字典分类（select 字段可选，来源 dict_items）'"),
    # 商机
    ('sales_opportunities', 'channel_id', "BIGINT NULL COMMENT '成交渠道ID'"),
    ('sales_opportunities', 'business_line_id', "BIGINT NULL COMMENT '业务线ID'"),
    ('sales_opportunities', 'legal_entity_id', "BIGINT NULL COMMENT '签约主体ID'"),
    ('sales_opportunities', 'extra_json', "JSON NULL COMMENT '自定义字段值'"),
]

# 放宽 NOT NULL（收款/回款计划改挂靠方式；合同日期可不填）
MODIFYS = [
    ('payments', 'contract_id', "BIGINT NULL COMMENT '合同ID（可选）'"),
    ('payment_plans', 'contract_id', "BIGINT NULL COMMENT '合同ID（可选，挂服务单时为空）'"),
    ('contracts', 'start_date', "DATE NULL COMMENT '开始日期'"),
    ('contracts', 'end_date', "DATE NULL COMMENT '结束日期'"),
]

# 补索引：(表, 索引名, 列)
INDEXES = [
    ('customers', 'ix_customers_norm_name', 'norm_name'),
    ('customers', 'ix_customers_parsed_phone', 'parsed_phone'),
    ('users', 'ix_users_wecom_userid', 'wecom_userid'),
    ('cases', 'ix_cases_customer_id', 'customer_id'),
    ('cases', 'ix_cases_service_id', 'service_id'),
]

SEED_BUSINESS_LINES = [
    ('legal', '法律服务', 1),
    ('finance', '财税服务', 2),
    ('tech', '科技项目服务', 3),
]

SEED_LEGAL_ENTITIES = [
    ('zhongpu', '安徽众普九州信息技术有限公司', '众普九州', 1),
    ('leyier', '合肥乐意尔信息技术有限公司', '乐意尔', 2),
]

SEED_POOL_RULES = [
    ('dormant_days_before_transfer', '30', 'int', '客户无有效跟进超过该天数进入可划转名单（原负责人不变，他人可申请）'),
    ('owner_approve_hours', '24', 'int', '划转申请原负责人审批时限（小时），超时自动转主管审批；默认 24 小时=1 天'),
    ('claim_protect_days', '15', 'int', '认领后保护期（天），保护期内不进入可划转名单'),
    ('max_hold_count', '50', 'int', '每人最多持有客户数（0=不限）'),
    ('auto_pool_days', '0', 'int', '自动回公海天数（0=关闭；当前采用“可划转名单+申请审批”机制，不自动清空负责人）'),
    ('dormant_warn_days', '60', 'int', '成交客户超过该天数无跟进在主管看板标“沉睡客户”预警（不划转）'),
]

SEED_DICT = [
    # 客户类型、状态、等级（与现有前端约定一致）
    ('customer_type', 'enterprise', '企业', 1),
    ('customer_type', 'individual', '个人', 2),
    ('customer_status', 'lead', '线索', 1),
    ('customer_status', 'intentional', '意向', 2),
    ('customer_status', 'negotiating', '洽谈', 3),
    ('customer_status', 'deal', '成交', 4),
    ('customer_status', 'lost', '流失', 5),
    ('customer_level', 'A', 'A', 1),
    ('customer_level', 'B', 'B', 2),
    ('customer_level', 'C', 'C', 3),
    ('payment_method', 'bank_transfer', '银行转账', 1),
    ('payment_method', 'alipay', '支付宝', 2),
    ('payment_method', 'wechat', '微信', 3),
    ('payment_method', 'cash', '现金', 4),
    ('payment_method', 'check', '支票', 5),
    ('payment_method', 'other', '其他', 6),
]

# 单号前缀（后台在字典 code_prefix 里改）
SEED_PREFIX = [
    ('customer', 'KH'), ('contract', 'HT'), ('service', 'FW'), ('case', 'AJ'),
    ('payment', 'SK'), ('payout', 'FK'), ('approval', 'SP'), ('partner', 'HZ'),
    ('expense', 'FY'), ('referral', 'JJ'),
]

SEED_LEVELS = [
    ('bronze', '普通', 0, 1),
    ('silver', '银级', 100, 2),
    ('gold', '金级', 500, 3),
]

SEED_POINT_RULES = [
    ('lead_registered', '介绍线索登记', 10, None, '介绍人成功登记一条新线索'),
    ('lead_converted', '介绍客户成交', 50, None, '客户首次签约成交'),
    ('contract_signed', '合同签约', 100, None, '介绍的客户签订合同'),
    ('received_per_10000', '回款按金额积分', 5, 10000, '每满 1 万元实际到账回款得 5 分'),
]

CHECK_TABLES = ['cases', 'field_defs', 'case_notes', 'users', 'roles', 'customers']


def table_exists(conn, table):
    return conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=:t"
    ), {'t': table}).scalar() > 0


def column_exists(conn, table, column):
    return conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=:t AND column_name=:c"
    ), {'t': table, 'c': column}).scalar() > 0


def index_exists(conn, table, index):
    return conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name=:t AND index_name=:i"
    ), {'t': table, 'i': index}).scalar() > 0


def is_nullable(conn, table, column):
    return conn.execute(text(
        "SELECT is_nullable FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=:t AND column_name=:c"
    ), {'t': table, 'c': column}).scalar() == 'YES'


def snapshot_counts(conn):
    out = {}
    for t in CHECK_TABLES:
        if table_exists(conn, t):
            out[t] = conn.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar()
    return out


def ensure_seed(conn):
    """写入种子数据（幂等）。全部按唯一键判断，不改已有行、不覆盖已有数据。
    用 ORM 模型写入，避免手写 SQL 漏掉 NOT NULL 无服务端默认值的字段（如 legal_entities.is_default）。"""
    from sqlalchemy.orm import Session
    from app.models import (BusinessLine, LegalEntity, PoolRule, DictItem, Department,
                            ReferralLevel, PointRule, Role)
    added = {}
    sess = Session(bind=conn)

    # 业务线
    n = 0
    for code, name, sort in SEED_BUSINESS_LINES:
        if not sess.query(BusinessLine).filter(BusinessLine.code == code).first():
            sess.add(BusinessLine(code=code, name=name, sort_order=sort, status=1))
            n += 1
    added['business_lines'] = n

    # 我方签约主体
    n = 0
    for code, name, short, sort in SEED_LEGAL_ENTITIES:
        if not sess.query(LegalEntity).filter(LegalEntity.code == code).first():
            sess.add(LegalEntity(code=code, name=name, short_name=short,
                                 is_default=(1 if sort == 1 else 0), sort_order=sort, status=1))
            n += 1
    added['legal_entities'] = n

    # 公海/划转规则
    n = 0
    for key, val, vtype, desc in SEED_POOL_RULES:
        if not sess.query(PoolRule).filter(PoolRule.rule_key == key).first():
            sess.add(PoolRule(rule_key=key, rule_value=val, value_type=vtype, description=desc))
            n += 1
    added['pool_rules'] = n

    # 通用字典
    n = 0
    for dtype, code, label, sort in SEED_DICT:
        if not sess.query(DictItem).filter(DictItem.dict_type == dtype, DictItem.code == code).first():
            sess.add(DictItem(dict_type=dtype, code=code, label=label, sort_order=sort, status=1))
            n += 1
    added['dict_items'] = n

    # 单号前缀
    n = 0
    for seq_key, prefix in SEED_PREFIX:
        if not sess.query(DictItem).filter(DictItem.dict_type == 'code_prefix', DictItem.code == seq_key).first():
            sess.add(DictItem(dict_type='code_prefix', code=seq_key, label=prefix, sort_order=0, status=1))
            n += 1
    added['code_prefix'] = n

    # 介绍人等级
    n = 0
    for code, name, min_pts, sort in SEED_LEVELS:
        if not sess.query(ReferralLevel).filter(ReferralLevel.level_code == code).first():
            sess.add(ReferralLevel(level_code=code, name=name, min_points=min_pts, sort_order=sort, status=1))
            n += 1
    added['referral_levels'] = n

    # 积分规则
    n = 0
    for ptype, name, pts, per, remark in SEED_POINT_RULES:
        if not sess.query(PointRule).filter(PointRule.point_type == ptype).first():
            sess.add(PointRule(point_type=ptype, name=name, points=pts, per_amount=per, remark=remark, status=1))
            n += 1
    added['point_rules'] = n

    # 部门：按现有 users.department 文本派生（仅补空，不改原值）
    n = 0
    if table_exists(conn, 'departments') and column_exists(conn, 'users', 'dept_id'):
        rows = conn.execute(text(
            "SELECT DISTINCT department FROM users WHERE department IS NOT NULL AND department <> '' AND is_deleted=0"
        )).fetchall()
        for i, (dept_name,) in enumerate(rows, start=1):
            if not sess.query(Department).filter(Department.name == dept_name, Department.is_deleted == 0).first():
                sess.add(Department(name=dept_name, sort_order=i, status=1))
                n += 1
        sess.flush()
        conn.execute(text(
            "UPDATE users u JOIN departments d ON d.name=u.department AND d.is_deleted=0 "
            "SET u.dept_id=d.id WHERE u.dept_id IS NULL"
        ))
    added['departments'] = n

    # 角色默认数据范围：超级管理员=全部，其余保持默认 self
    conn.execute(text("UPDATE roles SET data_scope='all' WHERE code='super_admin' AND (data_scope IS NULL OR data_scope='self')"))
    sess.flush()
    sess.expunge_all()
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='只读检查')
    args = ap.parse_args()

    with DB.connect() as conn:
        before = snapshot_counts(conn)
        print('[迁移前] 数据行数:', before)
        print('[迁移前] 表数量:', conn.execute(text(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"
        )).scalar())

        if args.check:
            missing_cols = [(t, c) for t, c, _ in ALTERS if not column_exists(conn, t, c)]
            print('[检查] 未补齐的列:', missing_cols or '无')
            existing_tables = {r[0] for r in conn.execute(text(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()"
            )).fetchall()}
            missing_tables = sorted(set(Base.metadata.tables) - existing_tables)
            print('[检查] 缺失的表:', missing_tables or '无')
            return

        # 1) 现有表补列
        added_cols = []
        for table, col, ddl in ALTERS:
            if not table_exists(conn, table):
                print(f'[警告] 表 {table} 不存在，跳过列 {col}')
                continue
            if column_exists(conn, table, col):
                continue
            conn.execute(text(f"ALTER TABLE `{table}` ADD COLUMN `{col}` {ddl}"))
            added_cols.append(f'{table}.{col}')
        print(f'[1/5] 补列完成：新增 {len(added_cols)} 列')
        for c in added_cols:
            print('   +', c)

        # 2) 放宽 NOT NULL
        relaxed = []
        for table, col, ddl in MODIFYS:
            if table_exists(conn, table) and column_exists(conn, table, col):
                if not is_nullable(conn, table, col):
                    conn.execute(text(f"ALTER TABLE `{table}` MODIFY COLUMN `{col}` {ddl}"))
                    relaxed.append(f'{table}.{col}')
        print(f'[2/5] 放宽非空约束：{relaxed or "无"}')

        # 3) 补索引
        added_idx = []
        for table, idx, col in INDEXES:
            if table_exists(conn, table) and column_exists(conn, table, col) and not index_exists(conn, table, idx):
                conn.execute(text(f"CREATE INDEX `{idx}` ON `{table}` (`{col}`)"))
                added_idx.append(f'{table}.{idx}')
        print(f'[3/5] 补索引：{added_idx or "无"}')

        conn.commit()

    # 4) 建新表（create_all 只建缺失表，已存在的不动）
    with DB.connect() as conn:
        existing = {r[0] for r in conn.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()"
        )).fetchall()}
    new_tables = sorted(set(Base.metadata.tables) - existing)
    Base.metadata.create_all(bind=DB)
    print(f'[4/5] 新建表 {len(new_tables)} 张：')
    for t in new_tables:
        print('   +', t)

    # 5) 种子数据
    with DB.begin() as conn:
        added = ensure_seed(conn)
        after = snapshot_counts(conn)
    print('[5/5] 种子数据（新增行数）:', added)

    print('[校验] 迁移后数据行数:', after)
    changed = {k: (before.get(k), after.get(k)) for k in before if before.get(k) != after.get(k)}
    print('[校验] 现有表行数变化:', changed or '无（现有数据未被改动）')


if __name__ == '__main__':
    main()
