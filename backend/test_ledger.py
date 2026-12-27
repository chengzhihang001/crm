# -*- coding: utf-8 -*-
"""办案台账回归自测（运行需后端 8008 已启动、MySQL 3307 已运行）。

覆盖：
1. 列表 5 个视图（active/pending/completed/third_party/all）均可用，stats 含 5 个键，all ≥ active
2. keyword 按客户名 / 案号命中；date_field + start/end 闭区间过滤（含 2026.4.1 等混排格式）
3. PUT 白名单字段更新与读回、白名单外字段忽略、repaid_amount 传字符串数字
4. POST /ledger/from-customer：非成交客户 400、成交客户首次成功、第二次 409 且含 case_id
5. 客户成交钩子：intentional + legal 服务单 → 状态改为 deal 自动建案，重复保存不重复建案
6. GET /ledger/export 返回 xlsx
7. 台账行返回 court_phone，PUT 后可读回并同步列表
8. normalize_date_str 规范化单测（8 种混排格式）与写入侧规范化落库
9. DELETE /ledger/{case_id} 作废台账行：软删除 200、列表消失、再删 404、越权 403
10. 清洗脚本 --dry-run 可执行且输出统计（不执行 --apply）
"""
import io
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

import requests
from openpyxl import load_workbook
from sqlalchemy import text

from app.core.database import SessionLocal
from app.services.date_normalize import DATE_FIELDS as NORMALIZE_DATE_FIELDS
from app.services.date_normalize import normalize_date_str

BASE = "http://127.0.0.1:8008/api/v1"
BACKEND_DIR = Path(__file__).resolve().parent
TS = str(int(time.time()))
M = f"ZZLD{TS}"
results: list[tuple[str, bool]] = []
ids: dict[str, list[int]] = {"customers": [], "cases": [], "services": []}

VIEW_KEYS = {"active", "pending", "completed", "third_party", "all"}


def check(name: str, cond: bool, extra: Any = "") -> None:
    """记录并打印一条断言结果。

    Args:
        name: 用例名称。
        cond: 断言是否通过。
        extra: 失败时输出的附加信息。
    """
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), "-", name, ("" if cond else f"| {str(extra)[:300]}"))


def api(method: str, path: str, tok: Optional[str] = None, **kw: Any) -> requests.Response:
    """携带 Bearer 令牌调用业务接口。

    Args:
        method: HTTP 方法。
        path: 接口相对路径。
        tok: 访问令牌。
        **kw: 透传给 requests.request 的参数。

    Returns:
        requests.Response: HTTP 响应对象。
    """
    headers = kw.pop("headers", {})
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return requests.request(method, f"{BASE}{path}", headers=headers, timeout=30, **kw)


def j(resp: requests.Response) -> dict:
    """解析 JSON 响应体。"""
    return resp.json()


def case_count_of(customer_id: int) -> int:
    """统计某客户名下未删除的台账（案件）条数。

    Args:
        customer_id: 客户 ID。

    Returns:
        int: 未删除案件数量。
    """
    db = SessionLocal()
    try:
        return int(db.execute(text(
            "SELECT COUNT(*) FROM cases WHERE customer_id=:c AND is_deleted=0"
        ), {"c": customer_id}).scalar() or 0)
    finally:
        db.close()


def db_value(case_id: int, column: str) -> Any:
    """读取案件某一列的数据库实际值（用于校验不在台账返回结构内的字段）。

    Args:
        case_id: 案件 ID。
        column: 列名（仅允许内部固定值）。

    Returns:
        Any: 列值。
    """
    db = SessionLocal()
    try:
        return db.execute(text(f"SELECT {column} FROM cases WHERE id=:i"), {"i": case_id}).scalar()
    finally:
        db.close()


r_login = requests.post(f"{BASE}/auth/login",
                        data={"username": "admin", "password": "admin123"}, timeout=15)
tokA: str = r_login.json()["data"]["access_token"]

try:
    # ==================== 0. 日期规范化工具单测 + 清洗脚本 dry-run ====================
    check("DATE_FIELDS 覆盖 9 个日期字段（含保全相关字段）",
          len(NORMALIZE_DATE_FIELDS) == 9 and "preservation_date" in NORMALIZE_DATE_FIELDS
          and "preservation_ruling_date" in NORMALIZE_DATE_FIELDS, NORMALIZE_DATE_FIELDS)
    normalize_cases = [
        ("2026.09.02", "2026-09-02"),
        ("2026.4.1", "2026-04-01"),
        ("2026-04-01", "2026-04-01"),
        ("2026/4/20 9:30", "2026-04-20"),
        ("2026年12月31日", "2026-12-31"),
        ("2026.09", "2026-09"),
        ("", ""),
        ("abc", "abc"),
    ]
    for raw, expect in normalize_cases:
        got = normalize_date_str(raw)
        check(f"normalize_date_str({raw!r}) → {expect!r}", got == expect, got)

    proc = subprocess.run(
        [sys.executable, str(BACKEND_DIR / "scripts" / "normalize_case_dates.py")],
        cwd=str(BACKEND_DIR), capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONPATH": ".", "PYTHONIOENCODING": "utf-8"},
    )
    check("清洗脚本 --dry-run 退出码为 0", proc.returncode == 0,
          (proc.stderr or "")[-300:])
    check("清洗脚本 --dry-run 输出含「扫描」字样", "扫描" in (proc.stdout or ""),
          (proc.stdout or "")[-300:])

    # ==================== 1. 准备：测试客户 + 法律类服务单 ====================
    r = api("POST", "/customers", tokA, json={
        "name": f"{M}台账客户", "type": "enterprise", "status": "intentional",
        "contact_phone": "13900001234", "remark": f"{M}台账准备",
    })
    check("创建测试客户成功", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    cust1 = j(r)["data"]["id"]
    ids["customers"].append(cust1)

    r = api("POST", "/services", tokA, json={
        "name": f"{M}法律服务", "type": "legal", "customer_id": cust1, "cost": 1000,
    })
    check("创建法律类服务单成功", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    svc1 = j(r)["data"]["id"]
    ids["services"].append(svc1)

    # ==================== 2. 成交钩子：intentional → deal 自动建案 ====================
    r = api("PUT", f"/customers/{cust1}", tokA, json={"status": "deal"})
    check("客户状态改为成交成功（200）", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    check("成交后自动生成 1 条台账记录", case_count_of(cust1) == 1, case_count_of(cust1))

    db = SessionLocal()
    try:
        case1 = db.execute(text(
            "SELECT id FROM cases WHERE customer_id=:c AND is_deleted=0 ORDER BY id"
        ), {"c": cust1}).scalar()
    finally:
        db.close()
    case1 = int(case1) if case1 else 0
    check("自动建案拿到案件 ID", case1 > 0, case1)
    if case1:
        ids["cases"].append(case1)

    # 重复保存（含再次保存 status=deal）不重复建案
    api("PUT", f"/customers/{cust1}", tokA, json={"remark": f"{M}再次保存"})
    r = api("PUT", f"/customers/{cust1}", tokA, json={"status": "deal"})
    check("重复保存客户不重复建案（仍 1 条）", r.status_code == 200 and case_count_of(cust1) == 1,
          f"{r.status_code} count={case_count_of(cust1)}")

    # ==================== 3. 列表 5 个视图 + stats ====================
    totals: dict[str, int] = {}
    for view in ("active", "pending", "completed", "third_party", "all"):
        r = api("GET", "/ledger", tokA, params={"view": view, "page_size": 5})
        ok_view = r.status_code == 200
        data = j(r)["data"] if ok_view else {}
        check(f"台账列表 view={view} 返回 200", ok_view, f"{r.status_code} {r.text[:150]}")
        check(f"台账列表 view={view} stats 含 5 个键", set(data.get("stats") or {}) == VIEW_KEYS,
              data.get("stats"))
        totals[view] = int(data.get("total") or 0)
    check("all 的 total ≥ active 的 total", totals["all"] >= totals["active"],
          f"all={totals['all']} active={totals['active']}")

    # ==================== 4. PUT 白名单字段 + 混排日期格式 ====================
    payload = {
        "case_no": f"{M}CASE001", "court": f"{M}人民法院", "court_phone": "0551-1234567",
        "filing_submit_date": "2026.3.15", "hearing_date": "2026/4/20 9:30",
        "repaid_amount": "1234.5", "sales_person": f"{M}业务员",
        "id": 999999, "source_sheet": "律所三方", "is_deleted": 1,
    }
    r = api("PUT", f"/ledger/{case1}", tokA, json=payload)
    check("台账 PUT 更新成功（200）", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    updated = j(r)["data"] if r.status_code == 200 else {}
    check("白名单字段写入成功", updated.get("case_no") == f"{M}CASE001"
          and updated.get("court") == f"{M}人民法院",
          f"{updated.get('case_no')} / {updated.get('court')}")
    check("法院电话已落库", db_value(case1, 'court_phone') == "0551-1234567",
          db_value(case1, 'court_phone'))
    check("PUT 返回体含 court_phone 且为非空", updated.get("court_phone") == "0551-1234567",
          updated.get("court_phone"))
    check("PUT 提交 filing_submit_date=2026.3.15 落库为 2026-03-15",
          db_value(case1, 'filing_submit_date') == "2026-03-15", db_value(case1, 'filing_submit_date'))
    check("PUT 提交 hearing_date=2026/4/20 9:30 落库为 2026-04-20（丢弃时间）",
          db_value(case1, 'hearing_date') == "2026-04-20", db_value(case1, 'hearing_date'))
    check("repaid_amount 字符串数字保存为数值 1234.5", updated.get("repaid_amount") == 1234.5,
          updated.get("repaid_amount"))
    check("白名单外字段 id 不生效", updated.get("id") == case1, updated.get("id"))
    check("白名单外字段 source_sheet 不被改写", updated.get("source_sheet") == "主表",
          updated.get("source_sheet"))

    r = api("GET", "/ledger", tokA, params={"view": "all", "keyword": f"{M}CASE001"})
    items = j(r)["data"]["items"] if r.status_code == 200 else []
    check("按案号 keyword 能命中台账行", len(items) == 1 and items[0]["id"] == case1,
          [x.get("id") for x in items])
    check("PUT 后能读回字段值（日期已规范化为 YYYY-MM-DD）",
          bool(items) and items[0].get("filing_submit_date") == "2026-03-15"
          and items[0].get("hearing_date") == "2026-04-20", items[0] if items else None)
    check("台账行返回结构含 court_phone 键", bool(items) and "court_phone" in items[0],
          list(items[0].keys()) if items else None)
    check("列表返回同步更新 court_phone",
          bool(items) and items[0].get("court_phone") == "0551-1234567",
          items[0].get("court_phone") if items else None)

    r = api("GET", "/ledger", tokA, params={"view": "all", "keyword": f"{M}台账客户"})
    items_name = j(r)["data"]["items"] if r.status_code == 200 else []
    check("按客户名 keyword 能命中台账行", case1 in [x["id"] for x in items_name],
          [x.get("customer_name") for x in items_name][:5])
    check("台账行返回联表的客户名称",
          bool(items_name) and items_name[0].get("customer_name") == f"{M}台账客户",
          items_name[0].get("customer_name") if items_name else None)

    # ==================== 5. 日期过滤（闭区间 + 格式兼容） ====================
    r = api("GET", "/ledger", tokA, params={
        "view": "all", "keyword": f"{M}CASE001", "date_field": "filing_submit_date",
        "start_date": "2026-03-01", "end_date": "2026-03-31",
    })
    check("date_field=filing_submit_date 命中 2026-03-15（标准格式快速路径）",
          r.status_code == 200 and j(r)["data"]["total"] == 1,
          f"{r.status_code} {r.text[:150]}")
    r = api("GET", "/ledger", tokA, params={
        "view": "all", "keyword": f"{M}CASE001", "date_field": "filing_submit_date",
        "start_date": "2026-04-01", "end_date": "2026-04-30",
    })
    check("start/end 闭区间过滤能排除区间外案件",
          r.status_code == 200 and j(r)["data"]["total"] == 0, j(r).get("data", {}).get("total"))
    r = api("GET", "/ledger", tokA, params={
        "view": "all", "keyword": f"{M}CASE001", "date_field": "hearing_date",
        "start_date": "2026-04-01", "end_date": "2026-04-30",
    })
    check("hearing_date 2026-04-20 能被闭区间命中",
          r.status_code == 200 and j(r)["data"]["total"] == 1,
          f"{r.status_code} {r.text[:150]}")

    # 兼容未清洗的历史脏数据：直接写入 2026.7.5，日期筛选仍应命中（保留正则二次过滤路径）
    db = SessionLocal()
    try:
        db.execute(text("UPDATE cases SET filing_submit_date='2026.7.5' WHERE id=:i"), {"i": case1})
        db.commit()
    finally:
        db.close()
    r = api("GET", "/ledger", tokA, params={
        "view": "all", "keyword": f"{M}CASE001", "date_field": "filing_submit_date",
        "start_date": "2026-07-01", "end_date": "2026-07-31",
    })
    check("未清洗的 2026.7.5 仍能被日期筛选命中（兼容逻辑保留）",
          r.status_code == 200 and j(r)["data"]["total"] == 1,
          f"{r.status_code} {r.text[:150]}")
    r = api("PUT", f"/ledger/{case1}", tokA, json={"filing_submit_date": "2026-03-15"})
    check("脏数据经 PUT 回写后恢复标准格式",
          r.status_code == 200 and db_value(case1, 'filing_submit_date') == "2026-03-15",
          db_value(case1, 'filing_submit_date'))

    # ==================== 6. POST from-customer ====================
    r = api("POST", "/customers", tokA, json={
        "name": f"{M}非成交客户", "type": "personal", "status": "intentional",
    })
    cust2 = j(r)["data"]["id"]
    ids["customers"].append(cust2)
    r = api("POST", f"/ledger/from-customer/{cust2}", tokA, json={})
    check("非成交客户生成台账返回 400 且提示仅成交客户",
          r.status_code == 400 and "仅成交客户可生成台账" in r.text,
          f"{r.status_code} {r.text[:150]}")

    api("PUT", f"/customers/{cust2}", tokA, json={"status": "deal"})
    check("无法律类服务单时成交钩子不建案", case_count_of(cust2) == 0, case_count_of(cust2))
    r = api("POST", f"/ledger/from-customer/{cust2}", tokA, json={})
    check("成交客户首次手动生成台账成功（200）", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    case2 = j(r)["data"]["id"] if r.status_code == 200 else 0
    if case2:
        ids["cases"].append(case2)
    check("手动生成后该客户有 1 条台账", case_count_of(cust2) == 1, case_count_of(cust2))
    r = api("POST", f"/ledger/from-customer/{cust2}", tokA, json={})
    check("重复生成台账返回 409 且 detail 含已有 case_id",
          r.status_code == 409 and f"case_id={case2}" in r.text,
          f"{r.status_code} {r.text[:200]}")

    # ==================== 7. DELETE 作废台账行（软删除） ====================
    r = api("POST", "/customers", tokA, json={
        "name": f"{M}作废客户", "type": "enterprise", "status": "intentional",
    })
    cust3 = j(r)["data"]["id"]
    ids["customers"].append(cust3)
    api("PUT", f"/customers/{cust3}", tokA, json={"status": "deal"})
    r = api("POST", f"/ledger/from-customer/{cust3}", tokA, json={})
    case3 = j(r)["data"]["id"] if r.status_code == 200 else 0
    if case3:
        ids["cases"].append(case3)
    check("作废用例准备：生成待作废台账行", r.status_code == 200 and case3 > 0,
          f"{r.status_code} {r.text[:200]}")

    # 越权：销售账号（持有 case:*，但 data_scope=self）不可作废他人案件
    tok_sales = ""
    try:
        r_sales = requests.post(f"{BASE}/auth/login",
                                data={"username": "sales", "password": "sales123"}, timeout=15)
        if r_sales.status_code == 200:
            tok_sales = r_sales.json()["data"]["access_token"]
    except requests.RequestException as exc:
        print("[提示] 受限账号登录失败，跳过越权用例：", exc.__class__.__name__)
    if tok_sales and case3:
        r = api("DELETE", f"/ledger/{case3}", tok_sales)
        check("受限账号越权作废返回 403", r.status_code == 403, f"{r.status_code} {r.text[:150]}")
        check("越权请求未改动数据（is_deleted 仍为 0）", db_value(case3, 'is_deleted') == 0,
              db_value(case3, 'is_deleted'))
    else:
        print("[跳过] 无可用受限角色账号，越权用例未执行")

    r = api("DELETE", f"/ledger/{case3}", tokA)
    check("作废台账行返回 200 且提示已作废",
          r.status_code == 200 and j(r).get("message") == "已作废",
          f"{r.status_code} {r.text[:150]}")
    check("软删除：is_deleted=1 且记录 updated_by",
          db_value(case3, 'is_deleted') == 1 and db_value(case3, 'updated_by') is not None,
          f"{db_value(case3, 'is_deleted')} / {db_value(case3, 'updated_by')}")
    r = api("GET", "/ledger", tokA, params={"view": "all", "keyword": f"{M}作废客户"})
    ids_after = [x["id"] for x in j(r)["data"]["items"]] if r.status_code == 200 else []
    check("作废后台账列表不再出现该行", case3 not in ids_after, ids_after)
    r = api("DELETE", f"/ledger/{case3}", tokA)
    check("重复作废返回 404 且提示案件不存在或已作废",
          r.status_code == 404 and "案件不存在或已作废" in r.text, f"{r.status_code} {r.text[:150]}")

    db = SessionLocal()
    try:
        logged = db.execute(text(
            "SELECT COUNT(*) FROM operation_logs WHERE module='cases' AND operation_type='DELETE' "
            "AND description LIKE :d"), {"d": f"%作废办案台账记录%案件ID {case3}%"}).scalar()
    finally:
        db.close()
    check("作废写入审计日志（DELETE，描述含案件ID）", int(logged or 0) >= 1, logged)

    # ==================== 8. 导出 ====================
    r = api("GET", "/ledger/export", tokA, params={"view": "all"})
    content_type = r.headers.get("content-type", "")
    disposition = r.headers.get("content-disposition", "")
    check("导出台账返回 xlsx", r.status_code == 200 and "spreadsheetml" in content_type,
          f"{r.status_code} {content_type}")
    check("导出文件名为办案台账_YYYYMMDD.xlsx 且中文编码",
          "filename*=UTF-8''" in disposition and ".xlsx" in disposition
          and "%E5%8A%9E%E6%A1%88%E5%8F%B0%E8%B4%A6" in disposition, disposition)
    workbook = load_workbook(io.BytesIO(r.content))
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    header = list(rows[0]) if rows else []
    check("导出表头列顺序正确",
          header[:3] == ["客户名称", "案号", "立案法院"] and header[-2:] == ["累计回款", "备注"]
          and len(header) == 20, header)
finally:
    # ==================== 数据自清理（先删审计日志，再按外键顺序删业务数据） ====================
    db = SessionLocal()
    try:
        custs_sql = f"SELECT id FROM customers WHERE name LIKE '{M}%'"
        db.execute(text("DELETE FROM operation_logs WHERE description LIKE :m"), {"m": f"%{M}%"})
        db.execute(text(f"DELETE FROM case_notes WHERE case_id IN "
                        f"(SELECT id FROM cases WHERE customer_id IN ({custs_sql}))"))
        db.execute(text(f"DELETE FROM cases WHERE customer_id IN ({custs_sql})"))
        db.execute(text(f"DELETE FROM service_stages WHERE service_id IN "
                        f"(SELECT id FROM services WHERE customer_id IN ({custs_sql}))"))
        db.execute(text(f"DELETE FROM services WHERE customer_id IN ({custs_sql})"))
        db.execute(text(f"DELETE FROM customers WHERE name LIKE '{M}%'"))
        db.commit()
    except Exception as exc:  # noqa: BLE001 - 清理异常只提示，不影响结果统计
        print("[清理警告]", exc)
        db.rollback()
    finally:
        db.close()

passed = sum(1 for _, ok in results if ok)
print(f"\n===== 办案台账自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
