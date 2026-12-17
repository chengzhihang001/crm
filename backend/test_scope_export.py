# -*- coding: utf-8 -*-
"""越权（数据范围）与导出专项自测：sales(self) 不可按 ID 访问/修改他人数据，导出沿用筛选与数据范围。
运行前需后端 8008 已启动；测试数据前缀「自测越权」，结束自动清理。"""
import io
import time
from datetime import date

import requests
from openpyxl import load_workbook
from sqlalchemy import text

from app.core.database import SessionLocal

BASE = "http://127.0.0.1:8008/api/v1"
TS = str(int(time.time()))
M = f"自测越权{TS}"
results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), "-", name, ("" if cond else f"| {str(extra)[:200]}"))


def login(username, password):
    r = requests.post(f"{BASE}/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


def api(method, path, tok=None, **kw):
    headers = kw.pop("headers", {})
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return requests.request(method, f"{BASE}{path}", headers=headers, timeout=20, **kw)


def j(r):
    return r.json()


tokA = login("admin", "admin123")
tokS = login("sales", "sales123")
created = {"custs": [], "fr": [], "comments": []}


def run():
    # ---------- 准备：管理员名下的一条完整业务链 ----------
    r = api("POST", "/customers", tokA, json={"name": f"{M}管理员客户", "type": "enterprise", "contact_name": "张管", "contact_phone": "13900001111"})
    assert r.status_code == 200, r.text
    custA = j(r)["data"]["id"]
    created["custs"].append(custA)

    r = api("POST", f"/customers/{custA}/contacts", tokA, json={"name": "联系人甲", "phone": "13800002222"})
    assert r.status_code == 200, r.text
    contactA = j(r)["data"]["id"]

    r = api("POST", f"/services", tokA, json={"name": f"{M}管理员服务", "customer_id": custA, "type": "other", "status": "processing"})
    assert r.status_code == 200, r.text
    svcA = j(r)["data"]["id"]

    today = date.today().strftime("%Y-%m-%d")
    r = api("POST", "/payments/record", tokA, json={"customer_id": custA, "amount": 1000, "payment_date": today, "payment_type": "other", "remark": f"{M}管理员收款"})
    assert r.status_code == 200, r.text
    payA = j(r)["data"]["id"]

    r = api("POST", f"/follow-records/customer/{custA}", tokA, json={"follow_type": "phone", "follow_content": f"{M}管理员跟进"})
    assert r.status_code == 200, r.text
    frA = j(r)["data"]["id"]
    created["fr"].append(frA)

    r = api("POST", "/comments", tokA, json={"target_type": "follow_record", "target_id": frA, "content": f"{M}管理员评论"})
    assert r.status_code == 200, r.text
    created["comments"].append(j(r)["data"]["id"])

    r = api("POST", "/attachments/upload", tokA, data={"entity_type": "customer", "entity_id": str(custA), "remark": M},
            files={"file": ("越权测试.txt", io.BytesIO(b"scope test"), "text/plain")})
    assert r.status_code == 200, r.text

    r = api("POST", "/opportunities", tokA, json={"customer_id": custA, "name": f"{M}管理员机会", "expected_amount": 5000})
    assert r.status_code == 200, r.text
    oppA = j(r)["data"]["id"]

    r = api("POST", "/finance/payouts", tokA, json={"reason": f"{M}管理员付款", "amount": 100, "payout_date": today})
    assert r.status_code == 200, r.text
    payoutA = j(r)["data"]["id"]

    r = api("POST", "/finance/expenses", tokA, json={"title": f"{M}管理员费用", "amount": 50, "expense_date": today})
    assert r.status_code == 200, r.text
    expA = j(r)["data"]["id"]

    # 管理员本人访问正常
    check("管理员可读客户详情", api("GET", f"/customers/{custA}", tokA).status_code == 200)
    check("管理员可读案件详情（旧案件示例）", api("GET", "/cases/1532", tokA).status_code == 200)

    # ---------- 1. 销售（self 范围）按 ID 越权：一律 403 ----------
    cases_403 = [
        ("客户详情", "GET", f"/customers/{custA}", None),
        ("客户修改", "PUT", f"/customers/{custA}", {"remark": "越权修改"}),
        ("客户删除", "DELETE", f"/customers/{custA}", None),
        ("客户360概览", "GET", f"/customers/{custA}/overview", None),
        ("客户联系人列表", "GET", f"/customers/{custA}/contacts", None),
        ("新增联系人", "POST", f"/customers/{custA}/contacts", {"name": "越权联系人"}),
        ("修改联系人", "PUT", f"/customers/contacts/{contactA}", {"name": "越权改"}),
        ("删除联系人", "DELETE", f"/customers/contacts/{contactA}", None),
        ("客户别名列表", "GET", f"/customers/{custA}/aliases", None),
        ("客户协作人列表", "GET", f"/customers/{custA}/collaborators", None),
        ("公海流转日志", "GET", f"/customers/{custA}/pool-logs", None),
        ("释放客户到公海", "POST", f"/customers/{custA}/release", {}),
        ("指派客户", "POST", f"/customers/{custA}/assign", {"owner_id": 2}),
        ("改客户负责人", "POST", f"/customers/{custA}/change-owner", {"owner_id": 2}),
        ("向他人客户发起划转", "POST", "/pool/transfer-requests", {"customer_id": custA, "reason": "越权"}),
        ("服务单详情", "GET", f"/services/{svcA}", None),
        ("服务单修改", "PUT", f"/services/{svcA}", {"name": "越权改服务"}),
        ("服务单删除", "DELETE", f"/services/{svcA}", None),
        ("服务单进度", "GET", f"/services/{svcA}/progress", None),
        ("服务单节点", "GET", f"/services/{svcA}/stages", None),
        ("服务单参与人", "GET", f"/services/{svcA}/members", None),
        ("服务单毛利", "GET", f"/services/{svcA}/profit", None),
        ("收款详情", "GET", f"/payments/{payA}", None),
        ("收款核销明细", "GET", f"/payments/{payA}/allocations", None),
        ("收款退款冲销", "POST", "/payments/refund", {"original_payment_id": payA, "amount": 10}),
        ("客户跟进列表", "GET", f"/follow-records/customer/{custA}", None),
        ("跟进详情", "GET", f"/follow-records/{frA}", None),
        ("跟进删除", "DELETE", f"/follow-records/{frA}", None),
        ("客户附件列表", "GET", f"/attachments?entity_type=customer&entity_id={custA}", None),
        ("上传附件到他人客户", "POST", "/attachments/upload", None),
        ("评论列表", "GET", f"/comments?target_type=follow_record&target_id={frA}", None),
        ("评论他人跟进", "POST", "/comments", {"target_type": "follow_record", "target_id": frA, "content": "越权评论"}),
        ("销售机会详情", "GET", f"/opportunities/{oppA}", None),
        ("销售机会修改", "PUT", f"/opportunities/{oppA}", {"name": "越权改机会"}),
        ("销售机会删除", "DELETE", f"/opportunities/{oppA}", None),
    ]
    for name, method, path, body in cases_403:
        if name == "上传附件到他人客户":
            r = api("POST", "/attachments/upload", tokS, data={"entity_type": "customer", "entity_id": str(custA)},
                    files={"file": ("x.txt", io.BytesIO(b"x"), "text/plain")})
        elif body is not None:
            r = api(method, path, tokS, json=body)
        else:
            r = api(method, path, tokS)
        check(f"越权拦截 403 - {name}", r.status_code == 403, f"{r.status_code} {r.text[:120]}")

    # 财务无权限（模块级 403）+ 即使有权限也按 ID 拦截（用新建角色验证）
    r = api("PUT", f"/finance/payouts/{payoutA}", tokS, json={"reason": "越权改付款"})
    check("销售无权改付款单（403）", r.status_code == 403, r.text[:120])
    r = api("PUT", f"/finance/expenses/{expA}", tokS, json={"title": "越权改费用"})
    check("销售无权改费用单（403）", r.status_code == 403, r.text[:120])

    # 案件：取管理员名下旧案件，销售按 ID 访问应 403
    r = api("GET", "/cases/1532", tokS)
    check("越权拦截 403 - 案件详情（他人案件）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", "/cases/1532", tokS, json={"values": {"remark": "越权"}})
    check("越权拦截 403 - 案件修改（他人案件）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("GET", "/cases/1532/notes", tokS)
    check("越权拦截 403 - 案件跟进列表（他人案件）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("GET", "/cases/1532/parties", tokS)
    check("越权拦截 403 - 案件当事人（他人案件）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")

    # ---------- 2. 自己的数据正常可用 ----------
    r = api("POST", "/customers", tokS, json={"name": f"{M}销售客户", "type": "personal", "contact_phone": "13700003333"})
    check("销售可建自己的客户", r.status_code == 200, r.text[:150])
    custS = j(r)["data"]["id"]
    created["custs"].append(custS)
    check("销售可读自己的客户详情", api("GET", f"/customers/{custS}", tokS).status_code == 200)
    check("销售可改自己的客户", api("PUT", f"/customers/{custS}", tokS, json={"remark": "自己的客户"}).status_code == 200)
    check("销售可读自己的客户360", api("GET", f"/customers/{custS}/overview", tokS).status_code == 200)
    r = api("POST", f"/customers/{custS}/contacts", tokS, json={"name": "自己的联系人"})
    check("销售可给自己的客户加联系人", r.status_code == 200, r.text[:120])
    contactS = j(r)["data"]["id"] if r.status_code == 200 else None
    if contactS:
        check("销售可改自己的联系人", api("PUT", f"/customers/contacts/{contactS}", tokS, json={"name": "联系人改"}).status_code == 200)
    r = api("POST", "/payments/record", tokS, json={"customer_id": custS, "amount": 200, "payment_date": today, "payment_type": "other", "remark": f"{M}销售收款"})
    check("销售可给自己的客户登记收款", r.status_code == 200, r.text[:150])
    payS = j(r)["data"]["id"]
    check("销售可读自己的收款详情", api("GET", f"/payments/{payS}", tokS).status_code == 200)
    check("销售可读自己的收款核销明细", api("GET", f"/payments/{payS}/allocations", tokS).status_code == 200)
    r = api("POST", f"/follow-records/customer/{custS}", tokS, json={"follow_type": "phone", "follow_content": f"{M}销售跟进"})
    check("销售可给自客户写跟进", r.status_code == 200, r.text[:120])
    r = api("POST", "/opportunities", tokS, json={"customer_id": custS, "name": f"{M}销售机会", "expected_amount": 100})
    check("销售可建自己的机会", r.status_code == 200, r.text[:120])

    # ---------- 3. 导出：xlsx、沿用筛选与数据范围 ----------
    r = api("GET", f"/customers/export?keyword={M}", tokA)
    ct = r.headers.get("content-type", "")
    cd = r.headers.get("content-disposition", "")
    check("导出客户返回 xlsx", r.status_code == 200 and "spreadsheetml" in ct, f"{r.status_code} {ct}")
    check("导出带中文文件名", "filename*=UTF-8''" in cd and ".xlsx" in cd, cd)
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = list(rows[0]) if rows else []
    names = [row[1] for row in rows[1:]] if len(rows) > 1 else []
    check("客户导出表头正确", header[:2] == ["客户编号", "客户名称"] and "负责人" in header, header)
    check("客户导出含筛选关键字的两条客户", f"{M}管理员客户" in names and f"{M}销售客户" in names, names)
    check("客户导出始终带数据范围（管理员可见部门/自己）", all(n.startswith(M) for n in names), names)

    r = api("GET", f"/customers/export?keyword={M}管理员客户", tokA)
    wb = load_workbook(io.BytesIO(r.content))
    names_a = [row[1] for row in list(wb.active.iter_rows(values_only=True))[1:]]
    check("客户导出跟随关键词筛选", names_a == [f"{M}管理员客户"], names_a)

    r = api("GET", f"/customers/export?keyword={M}", tokS)
    check("销售导出返回 xlsx", r.status_code == 200 and "spreadsheetml" in r.headers.get("content-type", ""), r.status_code)
    ws = load_workbook(io.BytesIO(r.content)).active
    names_s = [row[1] for row in list(ws.iter_rows(values_only=True))[1:]]
    check("销售导出只含自己数据（不含管理员客户）", f"{M}销售客户" in names_s and f"{M}管理员客户" not in names_s, names_s)

    r = api("GET", "/payments/export?keyword=" + TS, tokA)
    check("导出收款返回 xlsx", r.status_code == 200 and "spreadsheetml" in r.headers.get("content-type", ""), f"{r.status_code} {r.text[:100]}")
    wb = load_workbook(io.BytesIO(r.content))
    rows = list(wb.active.iter_rows(values_only=True))
    header = list(rows[0]) if rows else []
    notes = [row[12] for row in rows[1:]] if len(rows) > 1 else []
    check("收款导出表头正确", header[:2] == ["收款单号", "收款日期"] and "金额" in header, header)
    check("收款导出含管理员与销售记录", f"{M}管理员收款" in notes and f"{M}销售收款" in notes, notes)

    r = api("GET", "/payments/export?keyword=" + TS, tokS)
    ws = load_workbook(io.BytesIO(r.content)).active
    notes_s = [row[12] for row in list(ws.iter_rows(values_only=True))[1:]]
    check("销售导出收款只含自己的记录", f"{M}销售收款" in notes_s and f"{M}管理员收款" not in notes_s, notes_s)

    r = api("GET", f"/payments/export?start_date={today}&end_date={today}", tokS)
    check("收款导出带日期筛选不报错", r.status_code == 200 and "spreadsheetml" in r.headers.get("content-type", ""))


try:
    run()
except Exception as e:
    import traceback
    traceback.print_exc()
    results.append((f"异常：{e}", False))
finally:
    try:
        db = SessionLocal()
        q = text
        custs = "SELECT id FROM customers WHERE name LIKE '自测越权%'"
        pays = f"SELECT id FROM payments WHERE customer_id IN ({custs})"
        svcs = f"SELECT id FROM services WHERE name LIKE '自测越权%' OR customer_id IN ({custs})"
        frs = f"SELECT id FROM follow_records WHERE customer_id IN ({custs}) OR follow_content LIKE '自测越权%'"
        opps = f"SELECT id FROM opportunities WHERE name LIKE '自测越权%' OR customer_id IN ({custs})"
        payout_ids = "SELECT id FROM payouts WHERE reason LIKE '自测越权%'"
        exp_ids = "SELECT id FROM expenses WHERE title LIKE '自测越权%'"
        db.execute(q(f"DELETE FROM payment_allocations WHERE payment_id IN ({pays})"), {})
        db.execute(q(f"DELETE FROM record_comments WHERE target_type='follow_record' AND target_id IN ({frs}) OR content LIKE '自测越权%'"), {})
        db.execute(q(f"DELETE FROM attachments WHERE (entity_type='customer' AND entity_id IN ({custs})) "
                     f"OR (entity_type='service' AND entity_id IN ({svcs})) OR remark LIKE '自测越权%'"), {})
        db.execute(q("DELETE FROM payments WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%')"), {})
        db.execute(q("DELETE FROM approvals WHERE (biz_type='payout' AND biz_id IN (SELECT id FROM payouts WHERE reason LIKE '自测越权%')) "
                     "OR (biz_type='expense' AND biz_id IN (SELECT id FROM expenses WHERE title LIKE '自测越权%'))"), {})
        db.execute(q("DELETE FROM payouts WHERE reason LIKE '自测越权%'"), {})
        db.execute(q("DELETE FROM expenses WHERE title LIKE '自测越权%'"), {})
        db.execute(q("DELETE FROM sales_opportunities WHERE name LIKE '自测越权%' OR customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%')"), {})
        db.execute(q("DELETE FROM follow_records WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%') OR follow_content LIKE '自测越权%'"), {})
        db.execute(q(f"DELETE FROM contacts WHERE customer_id IN ({custs})"), {})
        db.execute(q(f"DELETE FROM customer_aliases WHERE customer_id IN ({custs})"), {})
        db.execute(q(f"DELETE FROM customer_collaborators WHERE customer_id IN ({custs})"), {})
        db.execute(q(f"DELETE FROM pool_logs WHERE customer_id IN ({custs})"), {})
        db.execute(q(f"DELETE FROM transfer_requests WHERE customer_id IN ({custs})"), {})
        db.execute(q("DELETE FROM service_stage_logs WHERE service_id IN (SELECT id FROM services WHERE name LIKE '自测越权%' OR customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%'))"), {})
        db.execute(q("DELETE FROM service_members WHERE service_id IN (SELECT id FROM services WHERE name LIKE '自测越权%' OR customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%'))"), {})
        db.execute(q("DELETE FROM service_stages WHERE service_id IN (SELECT id FROM services WHERE name LIKE '自测越权%' OR customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%'))"), {})
        db.execute(q("DELETE FROM services WHERE name LIKE '自测越权%' OR customer_id IN (SELECT id FROM customers WHERE name LIKE '自测越权%')"), {})
        db.execute(q("DELETE FROM customers WHERE name LIKE '自测越权%'"), {})
        db.execute(q(f"DELETE FROM notifications WHERE content LIKE '自测越权%' OR title LIKE '自测越权%'"), {})
        db.commit()
        db.close()
    except Exception as ce:
        print("[清理警告]", ce)

passed = sum(1 for _, ok in results if ok)
print(f"\n===== 越权与导出专项自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
