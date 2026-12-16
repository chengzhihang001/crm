"""
旧案件（cases 表 1531 条，来源于原在线表格）迁移脚本（2026-12-17）

做四件事（幂等，可重复执行）：
1) 按案件「客户名称」归一化去重，创建客户主档 customers，回填 cases.customer_id；
   不同写法（空格/全半角/别名）并入同一客户并写 customer_aliases（source=case_migrate）；
2) 每个案件生成一张法律服务单 services（诉讼案件模板快照节点 service_stages），回填 cases.service_id；
3) 案件法院写入法院字典 courts 并回填 cases.court_id；默认我方主体回填 cases.legal_entity_id；
4) 原「债务人」字段生成案件当事人 case_parties（is_primary=1），异常原值保留并输出清单。

用法（backend 目录）：
    python scripts/migrate_old_cases.py            # 执行迁移并生成报告
    python scripts/migrate_old_cases.py --check    # 只统计不改数据
"""
import sys
import os
import json
import argparse
import re
from datetime import datetime, date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.utils.textnorm import norm_text  # noqa: E402
from app.api.common import next_no  # noqa: E402
from app.models.customer import Customer  # noqa: E402
from app.models.customer_ext import CustomerAlias  # noqa: E402
from app.models.case import Case  # noqa: E402
from app.models.service import Service, ServiceTemplate, ServiceStage  # noqa: E402
from app.models.basedata import Court, LegalEntity, BusinessLine, PoolRule  # noqa: E402
from app.models.delivery import CaseParty  # noqa: E402
from app.models.referral import ReferralLevel  # noqa: E402
from app.models.user import User  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(BACKEND_DIR, '_runtime', 'backups')

CASE_TEMPLATE_CODE = 'legal_case'
CASE_TEMPLATE_STAGES = [
    {"name": "接案审查", "description": "接案登记、材料收集、委托手续"},
    {"name": "立案申请", "description": "准备起诉状与证据材料，提交法院立案", "estimated_days": 7},
    {"name": "保全申请", "description": "申请财产保全（按需）", "estimated_days": 7},
    {"name": "开庭准备", "description": "举证质证、开庭材料准备"},
    {"name": "开庭审理", "description": "出庭应诉/代理"},
    {"name": "判决/调解", "description": "领取判决书或调解书", "estimated_days": 30},
    {"name": "结案归档", "description": "回款跟进、结案归档"},
]


def parse_loose_date(s):
    """从混乱的历史文本里尽量解析出日期（用于服务单开始日期，解析失败保留空）"""
    if not s:
        return None
    m = re.search(r'(20\d{2})[年\-/\.](\d{1,2})[月\-/\.](\d{1,2})', str(s))
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def ensure_template(db, legal_line):
    tpl = db.query(ServiceTemplate).filter(ServiceTemplate.template_code == CASE_TEMPLATE_CODE).first()
    if tpl:
        return tpl, False
    tpl = ServiceTemplate(
        name='诉讼案件办理', type='legal', description='旧案件迁移自动生成的诉讼案件服务模板（节点快照）',
        stages_config=json.dumps(CASE_TEMPLATE_STAGES, ensure_ascii=False), status=1,
        template_code=CASE_TEMPLATE_CODE, business_line_id=legal_line.id if legal_line else None, version=1,
    )
    db.add(tpl)
    db.flush()
    return tpl, True


def make_stages(db, service, template):
    stages_cfg = json.loads(template.stages_config or '[]')
    for idx, cfg in enumerate(stages_cfg):
        db.add(ServiceStage(
            service_id=service.id, name=cfg.get('name') or f'阶段{idx + 1}', sort_order=idx,
            status='pending', description=cfg.get('description'), is_required=1,
            estimated_days=cfg.get('estimated_days'), repeat_cycle='none',
        ))


def ensure_court(db, name, court_cache):
    name = (name or '').strip()
    if not name:
        return None, False
    if name in court_cache:
        return court_cache[name], False
    c = db.query(Court).filter(Court.name == name, Court.is_deleted == 0).first()
    created = False
    if not c:
        c = Court(name=name, remark='旧案件迁移自动创建（可补充地址/电话/层级）')
        db.add(c)
        db.flush()
        created = True
    court_cache[name] = c.id
    return c.id, created


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='只统计，不写库')
    args = ap.parse_args()

    db = SessionLocal()
    try:
        cases = db.query(Case).filter(Case.is_deleted == 0).order_by(Case.id).all()
        todo_customers = sum(1 for c in cases if not c.customer_id)
        todo_services = sum(1 for c in cases if not c.service_id)
        print(f'[案件迁移] 案件总数 {len(cases)}，待补客户 {todo_customers}，待补服务单 {todo_services}')
        if args.check:
            names = {norm_text(c.customer_name) for c in cases if (c.customer_name or '').strip()}
            print(f'[检查] 去重后客户数约 {len(names)}，法院去重约 '
                  f'{len({(c.court or "").strip() for c in cases if (c.court or "").strip()})}')
            return

        admin = db.query(User).filter(User.is_superuser == 1, User.is_deleted == 0).order_by(User.id).first()
        admin_id = admin.id if admin else None
        legal_line = db.query(BusinessLine).filter(BusinessLine.code == 'legal').first()
        entity = db.query(LegalEntity).filter(LegalEntity.is_default == 1, LegalEntity.is_deleted == 0).first() \
            or db.query(LegalEntity).filter(LegalEntity.is_deleted == 0).order_by(LegalEntity.id).first()
        template, tpl_created = ensure_template(db, legal_line)
        # 确保介绍人等级等基础种子存在（不影响业务，只为门户可用）
        if not db.query(ReferralLevel).first():
            for code, name, pts, sort in [('bronze', '普通', 0, 1), ('silver', '银级', 100, 2), ('gold', '金级', 500, 3)]:
                db.add(ReferralLevel(level_code=code, name=name, min_points=pts, sort_order=sort, status=1))

        # 用户按姓名映射负责人（销售/法务专员），匹配不到用管理员
        users_by_name = {}
        for u in db.query(User).filter(User.is_deleted == 0).all():
            if u.real_name:
                users_by_name[norm_text(u.real_name)] = u.id
        users_by_name['系统管理员'] = admin_id
        users_by_name['admin'] = admin_id

        # 载入已有客户（归一化名 → id）
        cust_by_norm = {}
        for c in db.query(Customer).filter(Customer.is_deleted == 0).all():
            cust_by_norm[norm_text(c.name)] = c.id
        alias_norm_to_cust = {}
        for a in db.query(CustomerAlias).filter(CustomerAlias.is_deleted == 0).all():
            alias_norm_to_cust[a.norm_alias] = a.customer_id
        court_cache = {c.name: c.id for c in db.query(Court).filter(Court.is_deleted == 0).all()}

        stats = {
            'cases_total': len(cases), 'customers_created': 0, 'aliases_created': 0,
            'services_created': 0, 'stages_created': 0, 'courts_created': 0,
            'parties_created': 0, 'cases_linked_customer': 0, 'cases_linked_service': 0,
            'cases_linked_court': 0, 'skipped_no_customer_name': 0, 'template_created': tpl_created,
        }
        anomalies = {
            'no_customer_name': [], 'no_debtor_name': [], 'debtor_with_phone_or_digit': [],
            'amount_missing_or_zero': [], 'no_court': [], 'customer_name_looks_merged': [],
            'date_unparseable': [],
        }
        set_created = set()

        for case in cases:
            changed = False
            raw_name = (case.customer_name or '').strip()
            norm = norm_text(raw_name)

            # ---------- 1. 客户 ----------
            if not raw_name:
                stats['skipped_no_customer_name'] += 1
                anomalies['no_customer_name'].append({'case_id': case.id, 'source_sheet': case.source_sheet,
                                                      'source_row': case.source_row})
                cust_id = None
            else:
                cust_id = case.customer_id or cust_by_norm.get(norm) or alias_norm_to_cust.get(norm)
                if cust_id is None:
                    owner_id = admin_id
                    for maybe in (case.sales_person, case.legal_specialist):
                        if maybe and norm_text(maybe) in users_by_name:
                            owner_id = users_by_name[norm_text(maybe)]
                            break
                    repaid = case.repaid_amount or 0
                    cust = Customer(
                        customer_no=next_no(db, 'customer'), name=raw_name, norm_name=norm,
                        type='enterprise', level='C',
                        status='deal' if (repaid and float(repaid) > 0) else 'negotiating',
                        source='旧案件迁移', remark=f"由旧案件迁移自动创建（首次案件 #{case.id}）",
                        owner_id=owner_id, created_by=admin_id, updated_by=admin_id,
                    )
                    db.add(cust)
                    db.flush()
                    cust_id = cust.id
                    cust_by_norm[norm] = cust.id
                    stats['customers_created'] += 1
                    if '-' in raw_name or '公司' in raw_name and len(raw_name) > 12:
                        anomalies['customer_name_looks_merged'].append(
                            {'case_id': case.id, 'customer_name': raw_name, 'customer_id': cust.id})
                else:
                    existing = db.query(Customer).filter(Customer.id == cust_id).first()
                    if existing and norm_text(existing.name) != norm:
                        if not db.query(CustomerAlias).filter(
                            CustomerAlias.customer_id == cust_id, CustomerAlias.norm_alias == norm,
                            CustomerAlias.is_deleted == 0).first():
                            db.add(CustomerAlias(customer_id=cust_id, alias=raw_name, norm_alias=norm,
                                                 source='case_migrate', created_by=admin_id))
                            alias_norm_to_cust[norm] = cust_id
                            stats['aliases_created'] += 1
                if case.customer_id != cust_id:
                    case.customer_id = cust_id
                    stats['cases_linked_customer'] += 1
                    changed = True

            # ---------- 2. 法院字典 ----------
            if case.court and not case.court_id:
                cid, c_created = ensure_court(db, case.court, court_cache)
                if cid:
                    case.court_id = cid
                    if c_created:
                        stats['courts_created'] += 1
                    stats['cases_linked_court'] += 1
                    changed = True
            if not (case.court or '').strip():
                anomalies['no_court'].append({'case_id': case.id, 'customer_name': case.customer_name,
                                              'debtor_name': case.debtor_name})

            # ---------- 3. 默认我方主体 ----------
            if entity and not case.legal_entity_id:
                case.legal_entity_id = entity.id
                changed = True

            # ---------- 4. 服务单（每案一张） ----------
            if not case.service_id and cust_id:
                start = parse_loose_date(case.service_start_date) or parse_loose_date(case.sign_date)
                if not start and (case.service_start_date or case.sign_date):
                    anomalies['date_unparseable'].append(
                        {'case_id': case.id, 'service_start_date': case.service_start_date,
                         'sign_date': case.sign_date})
                result_txt = (case.service_result or '') + (case.execution_status or '')
                finished = any(k in result_txt for k in ('已结案', '结案', '回款完成', '满意', '已完成', '执行完毕'))
                svc = Service(
                    service_no=next_no(db, 'service'), customer_id=cust_id,
                    name=f"{raw_name or '客户'} 诉讼案件服务",
                    type='legal', template_id=template.id, template_version=template.version or 1,
                    business_line_id=legal_line.id if legal_line else None,
                    legal_entity_id=entity.id if entity else None,
                    status='completed' if finished else 'processing',
                    cost=0, paid_amount=0,
                    start_date=start, description=case.brief,
                    owner_id=admin_id,
                    created_by=admin_id, updated_by=admin_id,
                    extra_json={'case_id': case.id, 'source': 'case_migrate',
                                'debt_amount': float(case.debt_amount) if case.debt_amount is not None else None},
                )
                svc.owner_id = admin_id
                db.add(svc)
                db.flush()
                make_stages(db, svc, template)
                stats['stages_created'] += len(CASE_TEMPLATE_STAGES)
                stats['services_created'] += 1
                case.service_id = svc.id
                stats['cases_linked_service'] += 1
                changed = True

            # ---------- 5. 案件当事人（债务人） ----------
            has_party = db.query(CaseParty.id).filter(
                CaseParty.case_id == case.id, CaseParty.is_deleted == 0).first()
            if not has_party and case.id not in set_created:
                debtor = (case.debtor_name or '').strip()
                set_created.add(case.id)
                if debtor:
                    db.add(CaseParty(
                        case_id=case.id, party_type='debtor', name=debtor,
                        debt_amount=case.debt_amount, is_primary=1,
                        remark='由旧案件债务人字段迁移（原值保留）',
                    ))
                    stats['parties_created'] += 1
                    if re.search(r'\d{7,}', debtor):
                        anomalies['debtor_with_phone_or_digit'].append(
                            {'case_id': case.id, 'debtor_name': debtor})
                else:
                    anomalies['no_debtor_name'].append({'case_id': case.id, 'customer_name': case.customer_name})

            # ---------- 6. 异常原值登记（不改原值） ----------
            if case.debt_amount is None or float(case.debt_amount) <= 0:
                anomalies['amount_missing_or_zero'].append(
                    {'case_id': case.id, 'customer_name': case.customer_name,
                     'debtor_name': case.debtor_name,
                     'debt_amount': None if case.debt_amount is None else float(case.debt_amount)})

            if changed:
                case.updated_at = datetime.now()

        db.commit()
        print('[迁移完成]', json.dumps(stats, ensure_ascii=False))
        for k, v in anomalies.items():
            print(f'  异常-{k}: {len(v)}')

        os.makedirs(REPORT_DIR, exist_ok=True)
        report_name = f"migrate_old_cases_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        report_path = os.path.join(REPORT_DIR, report_name)
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump({
                'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'stats': stats,
                'anomalies_count': {k: len(v) for k, v in anomalies.items()},
                'anomalies': {k: v[:200] for k, v in anomalies.items()},
                'note': '异常行仅登记不改原值；anomalies 每类最多保留前 200 条明细，完整数量见 anomalies_count',
            }, f, ensure_ascii=False, indent=2)
        print('[报告]', report_path)
    finally:
        db.close()


if __name__ == '__main__':
    main()
