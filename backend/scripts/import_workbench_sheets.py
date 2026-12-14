# -*- coding: utf-8 -*-
"""
把工作台在线表格（腾讯文档四张业务表 + 跟进记录）导入 CRM 数据库。

用法（在 backend 目录下）：
    python scripts/import_workbench_sheets.py            # 目标表为空时导入
    python scripts/import_workbench_sheets.py --recreate # 清空后重导
    python scripts/import_workbench_sheets.py --source D:/日志自动化系统/sheet_cache/sheets.json

清洗原则：
- 金额/次数等数值列解析失败的（如「9万」「337500.09元」「12427/10927」）不猜，数值留空，
  原文存入 cases.extra['_raw'][字段] 并在报告里列出来供人工核对。
- 同表重名列（律所三方「业务人员」两列）取第一个非空。
- 日期列原文保留（原表格式杂乱，如「2025年3月5日」「2026.09.02」「2026/10/27 0:00」）。
- 导入后做逐格校验并输出 reports/import_verify_report.json。
"""
import argparse
import datetime as dt
import io
import json
import os
import sys
from decimal import Decimal, InvalidOperation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core.case_fields import (CASE_FIELD_ALIASES, CASE_FIELD_OPTIONS,  # noqa: E402
                                  CASE_FIELD_SEED, INT_FIELDS, NUMERIC_FIELDS,
                                  normalize_col)
from app.core.database import SessionLocal  # noqa: E402
from app.models.case import Case, CaseNote, FieldDef  # noqa: E402

DEFAULT_SHEETS = 'D:/日志自动化系统/sheet_cache/sheets.json'
DEFAULT_NOTES = 'D:/日志自动化系统/notes_index.json'
SHEETS_ORDER = ['主表', '待完结', '完结表', '律所三方']


def parse_decimal(raw):
    s = (raw or '').replace(',', '').replace('，', '').strip()
    if s == '':
        return None, True
    try:
        return Decimal(s), True
    except InvalidOperation:
        return None, False


def parse_int(raw):
    d, ok = parse_decimal(raw)
    if not ok or d is None:
        return None, ok
    return int(d), True


def row_cells(cells):
    if isinstance(cells, list):
        return {chr(ord('A') + i): v for i, v in enumerate(cells)}
    return cells or {}


def attr_letters_of(info):
    """字段属性 -> 原表列字母列表（按表头顺序，处理重名列）。"""
    out = {}
    for h in info['headers']:
        attr = CASE_FIELD_ALIASES.get(normalize_col(h['title']))
        if attr and attr != 'service_days':
            out.setdefault(attr, []).append(h['letter'])
    return out


def pick_raw(cells, letters):
    """重名列取第一个非空。"""
    for L in letters:
        v = cells.get(L)
        v = '' if v is None else str(v).strip()
        if v != '':
            return v
    return ''


def seed_field_defs(db):
    """把案件字段字典写入 field_defs（按 code 幂等，不覆盖已有配置）。"""
    existing = {c for (c,) in db.query(FieldDef.code).filter(FieldDef.entity == 'case').all()}
    added = 0
    for order, (code, label, ftype, computed, help_text) in enumerate(CASE_FIELD_SEED):
        if code in existing:
            continue
        db.add(FieldDef(entity='case', code=code, label=label, field_type=ftype,
                        options=CASE_FIELD_OPTIONS.get(code), default_value=None,
                        is_system=1, is_computed=computed, sort_order=order,
                        help_text=help_text or None, status=1))
        added += 1
    db.flush()
    return added


def import_cases(db, sheets_doc, issues):
    summary = {}
    for name in SHEETS_ORDER:
        info = sheets_doc['sheets'].get(name)
        if not info:
            issues.append({'type': 'missing_sheet', 'sheet': name})
            continue
        attr_letters = attr_letters_of(info)
        known = set()
        for h in info['headers']:
            if normalize_col(h['title']) in CASE_FIELD_ALIASES:
                known.add(h['letter'])
        unknown_cols = [h['title'] for h in info['headers'] if h['letter'] not in known]
        dup_cols = [attr for attr, letters in attr_letters.items() if len(letters) > 1]

        imported = skipped_blank = 0
        for row_key, cells in info['rows'].items():
            cells = row_cells(cells)
            vals, raw_bad = {}, {}
            for attr, letters in attr_letters.items():
                raw = pick_raw(cells, letters)
                if attr in NUMERIC_FIELDS:
                    v, ok = parse_decimal(raw)
                elif attr in INT_FIELDS:
                    v, ok = parse_int(raw)
                else:
                    v, ok = raw, True
                if not ok:
                    raw_bad[attr] = raw
                    v = None
                vals[attr] = v
            if not any(v not in (None, '') for v in vals.values()) and not raw_bad:
                skipped_blank += 1
                continue
            for attr, raw in raw_bad.items():
                issues.append({'type': 'bad_value', 'sheet': name, 'row': int(row_key),
                               'field': attr, 'raw': raw[:200]})
            vals['source_sheet'] = name
            vals['source_row'] = int(row_key)
            if raw_bad:
                vals['extra'] = {'_raw': raw_bad}
            db.add(Case(**vals))
            imported += 1
        summary[name] = {'source_rows': len(info['rows']), 'imported': imported,
                         'skipped_blank': skipped_blank,
                         'unknown_columns': unknown_cols, 'duplicate_columns': dup_cols}
    db.flush()
    return summary


def import_notes(db, notes_doc, issues):
    entries = notes_doc.get('entries') or []
    idx = {}
    for cid, sheet, row in db.query(Case.id, Case.source_sheet, Case.source_row).all():
        idx[(sheet, row)] = cid
    imported = 0
    for e in entries:
        content = (e.get('content') or '').strip()
        if not content:
            continue
        sheet = (e.get('sheet') or '').strip()
        try:
            src_row = int(str(e.get('src_row') or '').strip() or 0) or None
        except ValueError:
            src_row = None
        db.add(CaseNote(
            case_id=idx.get((sheet, src_row)),
            note_date=(e.get('date') or '').strip() or None,
            author=(e.get('author') or '').strip() or None,
            client=(e.get('client') or '').strip() or None,
            debtor=(e.get('debtor') or '').strip() or None,
            case_no=(e.get('case_no') or '').strip() or None,
            content=content,
            source_sheet=sheet or None,
            source_row=src_row,
            source_note_row=e.get('row'),
        ))
        imported += 1
    db.flush()
    return {'entries': len(entries), 'imported': imported}


def verify(db, sheets_doc):
    """逐表、逐字段核对：有效行数、非空数（含原样保留在 extra._raw 的脏值）、金额合计。"""
    report = {'tables': {}, 'issues': []}
    for name in SHEETS_ORDER:
        info = sheets_doc['sheets'].get(name)
        if not info:
            continue
        attr_letters = attr_letters_of(info)

        src_nonempty, src_sum, src_rows = {}, {}, 0
        for cells in info['rows'].values():
            cells = row_cells(cells)
            has = False
            for attr, letters in attr_letters.items():
                raw = pick_raw(cells, letters)
                if raw == '':
                    continue
                has = True
                src_nonempty[attr] = src_nonempty.get(attr, 0) + 1
                if attr in NUMERIC_FIELDS:
                    d, ok = parse_decimal(raw)
                    if ok and d is not None:
                        src_sum[attr] = src_sum.get(attr, Decimal(0)) + d
            if has:
                src_rows += 1

        db_rows = db.query(Case).filter(Case.source_sheet == name).all()
        db_nonempty, db_sum = {}, {}
        for r in db_rows:
            extra = r.extra or {}
            raw_bad = extra.get('_raw') or {}
            for attr in attr_letters:
                v = getattr(r, attr)
                if v is not None and str(v).strip() != '':
                    db_nonempty[attr] = db_nonempty.get(attr, 0) + 1
                elif attr in raw_bad and str(raw_bad[attr]).strip() != '':
                    db_nonempty[attr] = db_nonempty.get(attr, 0) + 1
                if attr in NUMERIC_FIELDS and v is not None:
                    db_sum[attr] = db_sum.get(attr, Decimal(0)) + v

        field_diff = {}
        for attr in sorted(attr_letters):
            if src_nonempty.get(attr, 0) != db_nonempty.get(attr, 0):
                field_diff[attr] = {'src': src_nonempty.get(attr, 0), 'db': db_nonempty.get(attr, 0)}
        sum_diff = {}
        for attr in NUMERIC_FIELDS:
            s = src_sum.get(attr, Decimal(0))
            d = db_sum.get(attr, Decimal(0))
            if s != d:
                diff = abs(s - d)
                sum_diff[attr] = {'src': str(s), 'db': str(d), 'abs_diff': str(diff),
                                  'rounding_only': diff <= Decimal('0.01')}

        hard_sum_diff = {k: v for k, v in sum_diff.items() if not v.get('rounding_only')}
        ok = (src_rows == len(db_rows)) and not field_diff and not hard_sum_diff
        report['tables'][name] = {
            'source_rows': src_rows, 'db_rows': len(db_rows),
            'field_nonempty_diff': field_diff, 'amount_sum_diff': sum_diff,
            'amount_sums': {a: str(db_sum.get(a, Decimal(0))) for a in NUMERIC_FIELDS},
            'ok': ok,
        }
        if not ok:
            report['issues'].append({'sheet': name, 'field_diff': field_diff, 'sum_diff': hard_sum_diff})
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', default=DEFAULT_SHEETS)
    ap.add_argument('--notes', default=DEFAULT_NOTES)
    ap.add_argument('--recreate', action='store_true')
    args = ap.parse_args()

    sheets_doc = json.load(io.open(args.source, encoding='utf-8'))
    notes_doc = json.load(io.open(args.notes, encoding='utf-8')) if os.path.exists(args.notes) else {}

    db = SessionLocal()
    issues = []
    try:
        existing = db.query(Case).count()
        if existing and not args.recreate:
            print('cases 已有 %d 行，未指定 --recreate 中止。' % existing)
            return 1
        added_fields = seed_field_defs(db)
        if args.recreate:
            db.query(CaseNote).delete()
            db.query(Case).delete()
            db.flush()
        sheet_summary = import_cases(db, sheets_doc, issues)
        notes_summary = import_notes(db, notes_doc, issues)
        db.commit()

        db.expire_all()
        report = verify(db, sheets_doc)
        report['sheets'] = sheet_summary
        report['notes'] = notes_summary
        report['bad_values'] = [i for i in issues if i.get('type') == 'bad_value']
        report['other_issues'] = [i for i in issues if i.get('type') != 'bad_value']
        report['generated_at'] = dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        report['source_file'] = args.source

        out_dir = os.path.join(ROOT, 'reports')
        os.makedirs(out_dir, exist_ok=True)
        out_file = os.path.join(out_dir, 'import_verify_report.json')
        io.open(out_file, 'w', encoding='utf-8').write(json.dumps(report, ensure_ascii=False, indent=2))

        print('== 导入完成 ==  字段定义新增 %d 条' % added_fields)
        for n, s in sheet_summary.items():
            print('  %s: 源 %d 行 → 入库 %d 行；校验 %s；重名列 %s；未识别列 %s' % (
                n, s['source_rows'], s['imported'],
                'OK' if report['tables'][n]['ok'] else '不一致',
                s['duplicate_columns'] or '无', s['unknown_columns'] or '无'))
        print('  跟进记录: %d 条 → 入库 %d 条' % (notes_summary['entries'], notes_summary['imported']))
        print('  数值解析失败（原文已存 extra._raw，待在界面核对）: %d 条' % len(report['bad_values']))
        for b in report['bad_values']:
            print('    - %s 第%s行 %s = %r' % (b['sheet'], b['row'], b['field'], b['raw'][:40]))
        print('  其他问题: %d 条' % len(report['other_issues']))
        print('  报告: %s' % out_file)
        for n, t in report['tables'].items():
            print('  金额合计 %s: %s  差异: %s' % (n, t['amount_sums'],
                                              t['amount_sum_diff'] or '无'))
        return 0
    finally:
        db.close()


if __name__ == '__main__':
    sys.exit(main())
