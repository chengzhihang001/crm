# -*- coding: utf-8 -*-
"""设计优化整改回归自测（运行需后端 8008 已启动、MySQL 3307 已运行）。

覆盖：
1. 客户状态字典统一：旧别名 potential 入库归一为 lead，筛选兼容 potential/lead，更新与未知状态校验
2. 报表整改：/reports/customers 等日期区间过滤生效，/reports/dashboard 移除写死满意度 4.5
3. 审计日志：客户修改含“旧值 → 新值”diff、重置密码日志不落密码明文/哈希、角色权限修改有审计
4. /cases/push 防覆盖：支持 case_id 定位，过期 base_updated_at 返回 409 且不覆盖，原 sheet/row 调用兼容
5. 提成结算联动：settle 自动生成 pending 状态付款单（Payout），extra_json 记录 commission_id 且不占用 partner_id
"""
import json
import time
from datetime import date
from typing import Any, Optional

import requests
from sqlalchemy import text

from app.core.database import SessionLocal

BASE = "http://127.0.0.1:8008/api/v1"
TS = str(int(time.time()))[-8:]
M = f"ZZDF{TS}"
results: list[tuple[str, bool]] = []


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


def j(r: requests.Response) -> dict:
    """解析 JSON 响应体。"""
    return r.json()


r_login = requests.post(
    f"{BASE}/auth/login", data={"username": "admin", "password": "admin123"}, timeout=15
)
tokA: str = r_login.json()["data"]["access_token"]

# 测试过程产生的各类主键 ID，用于结束后精确自清理
cleanup_ids: dict[str, list[int]] = {
    "customers": [], "users": [], "roles": [], "partners": [],
    "rules": [], "referrals": [], "payouts": [], "approvals": [],
}
case_backup: Optional[dict[str, Any]] = None
start_log_id = 0
case_section_start_log_id = 0
expected_push_summary = ""
case_push_log_ids: list[int] = []


try:
    db = SessionLocal()
    try:
        start_log_id = int(db.execute(text("SELECT COALESCE(MAX(id),0) FROM operation_logs")).scalar())
    finally:
        db.close()

    # ==================== 1. 客户状态字典统一 ====================
    cust_name = f"{M}状态客户"
    r = api("POST", "/customers", tokA, json={
        "name": cust_name, "type": "enterprise", "level": "B", "status": "potential",
        "contact_phone": "13812340001", "remark": f"{M}初始备注",
    })
    check("用旧值 potential 创建客户成功（200）", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    cust_id = j(r)["data"]["id"]
    cleanup_ids["customers"].append(cust_id)

    detail = j(api("GET", f"/customers/{cust_id}", tokA))["data"]
    check("potential 入库归一化为 lead", detail.get("status") == "lead", detail.get("status"))

    q_pot = j(api("GET", "/customers", tokA, params={"status": "potential", "keyword": M, "page_size": 50}))["data"]
    q_lead = j(api("GET", "/customers", tokA, params={"status": "lead", "keyword": M, "page_size": 50}))["data"]
    check("?status=potential 能筛选到该客户", cust_id in [x["id"] for x in q_pot["items"]], q_pot)
    check("?status=lead 能筛选到该客户", cust_id in [x["id"] for x in q_lead["items"]], q_lead)

    r = api("PUT", f"/customers/{cust_id}", tokA, json={"status": "negotiating"})
    check("更新客户状态为 negotiating 成功", r.status_code == 200, r.text[:150])
    detail2 = j(api("GET", f"/customers/{cust_id}", tokA))["data"]
    q_neg = j(api("GET", "/customers", tokA, params={"status": "negotiating", "keyword": M, "page_size": 50}))["data"]
    q_lead2 = j(api("GET", "/customers", tokA, params={"status": "lead", "keyword": M, "page_size": 50}))["data"]
    check("更新后 negotiating 可筛到且 lead 不再包含该客户",
          detail2.get("status") == "negotiating"
          and cust_id in [x["id"] for x in q_neg["items"]]
          and cust_id not in [x["id"] for x in q_lead2["items"]], detail2.get("status"))

    # 其余别名与未知值校验
    r_f = api("POST", "/customers", tokA, json={"name": f"{M}别名following", "type": "personal", "status": "following"})
    cust_f_id = j(r_f)["data"]["id"]
    cleanup_ids["customers"].append(cust_f_id)
    r_c = api("POST", "/customers", tokA, json={"name": f"{M}别名cooperating", "type": "enterprise", "status": "cooperating"})
    cust_c_id = j(r_c)["data"]["id"]
    cleanup_ids["customers"].append(cust_c_id)
    st_f = j(api("GET", f"/customers/{cust_f_id}", tokA))["data"].get("status")
    st_c = j(api("GET", f"/customers/{cust_c_id}", tokA))["data"].get("status")
    check("别名 following→intentional、cooperating→deal 归一正确",
          st_f == "intentional" and st_c == "deal", f"{st_f}, {st_c}")

    r_bad1 = api("POST", "/customers", tokA, json={"name": f"{M}非法状态", "type": "enterprise", "status": "not_a_status"})
    r_bad2 = api("PUT", f"/customers/{cust_id}", tokA, json={"status": "not_a_status"})
    r_bad3 = api("GET", "/customers", tokA, params={"status": "not_a_status"})
    check("未知非空状态值在创建/更新/筛选时均返回 400 或 422",
          r_bad1.status_code in (400, 422) and r_bad2.status_code in (400, 422) and r_bad3.status_code in (400, 422),
          f"{r_bad1.status_code}, {r_bad2.status_code}, {r_bad3.status_code}")

    # ==================== 2. 报表日期过滤 & 去假指标 ====================
    r_rc = api("GET", "/reports/customers", tokA, params={"start_date": "2099-01-01", "end_date": "2099-12-31"})
    check("/reports/customers 传 2099 年区间时 total_count==0",
          r_rc.status_code == 200 and j(r_rc)["data"]["total_count"] == 0, r_rc.text[:200])
    r_rc_all = api("GET", "/reports/customers", tokA)
    check("/reports/customers 不传日期参数时正常返回全量统计",
          r_rc_all.status_code == 200 and j(r_rc_all)["data"]["total_count"] > 0, r_rc_all.text[:200])
    # 闭区间含当天验证：今日 00:00 起至今日 23:59 应包含刚创建的客户
    today_str = date.today().strftime("%Y-%m-%d")
    r_rc_today = j(api("GET", "/reports/customers", tokA,
                       params={"start_date": today_str, "end_date": today_str}))["data"]
    check("/reports/customers 按今日闭区间过滤含当天新建客户且分布非空",
          r_rc_today["total_count"] >= 1 and sum(x["count"] for x in r_rc_today["by_status"]) == r_rc_today["total_count"],
          r_rc_today)

    r_rs = api("GET", "/reports/services", tokA, params={"start_date": "2099-01-01", "end_date": "2099-12-31"})
    check("/reports/services 传 2099 年区间时 total_count==0",
          r_rs.status_code == 200 and j(r_rs)["data"]["total_count"] == 0, r_rs.text[:200])
    r_rsal = api("GET", "/reports/sales", tokA, params={"start_date": "2099-01-01", "end_date": "2099-12-31"})
    check("/reports/sales 传 2099 年区间时 total_opportunities==0",
          r_rsal.status_code == 200 and j(r_rsal)["data"]["total_opportunities"] == 0, r_rsal.text[:200])

    r_dash = api("GET", "/reports/dashboard", tokA)
    stats = j(r_dash)["data"]["statistics"]
    check("/reports/dashboard 不再返回写死 4.5 的满意度",
          r_dash.status_code == 200 and stats.get("satisfaction_score") is None
          and stats.get("satisfaction_score") != 4.5, stats.get("satisfaction_score"))

    # ==================== 3. 审计日志（含 diff 与密码安全） ====================
    r_upd = api("PUT", f"/customers/{cust_id}", tokA, json={"remark": f"{M}修改后的备注", "level": "A"})
    check("修改测试客户备注与等级成功", r_upd.status_code == 200, r_upd.text[:150])
    r_logs = api("GET", "/operation-logs", tokA,
                 params={"module": "customers", "keyword": cust_name, "page_size": 50})
    log_items = j(r_logs)["data"]["items"]
    upd_logs = [x for x in log_items if x["operation_type"] == "UPDATE" and "→" in (x["description"] or "")]
    check("客户修改产生带“→”变更明细的操作日志（可通过 /operation-logs 查询）",
          r_logs.status_code == 200 and any("备注" in x["description"] for x in upd_logs),
          [x["description"] for x in log_items])

    # 测试用户创建 + 重置密码
    uname = f"{M}u1".lower()
    pwd_init = f"Init{TS}aB"
    pwd_new = f"Reset{TS}x9Q"
    r_cu = api("POST", "/users", tokA, json={
        "username": uname, "password": pwd_init, "email": f"{uname}@example.com",
        "real_name": f"{M}测试员", "status": 1, "is_superuser": 0,
    })
    check("创建测试用户成功", r_cu.status_code == 200, r_cu.text[:200])
    test_uid = j(r_cu)["data"]["id"]
    cleanup_ids["users"].append(test_uid)

    api("PUT", f"/users/{test_uid}", tokA, json={"real_name": f"{M}测试员改", "phone": "13912345678"})
    r_rst = api("PUT", f"/users/{test_uid}/reset-password", tokA, json={"new_password": pwd_new})
    check("重置密码接口成功且响应不含新密码明文", r_rst.status_code == 200 and pwd_new not in r_rst.text, r_rst.text[:200])
    r_ulogs = api("GET", "/operation-logs", tokA, params={"module": "users", "keyword": uname, "page_size": 50})
    ulog_items = j(r_ulogs)["data"]["items"]
    reset_logs = [x for x in ulog_items if "重置" in (x["description"] or "") and "密码" in (x["description"] or "")]
    check("重置密码有审计日志，且日志描述不含密码明文/密码哈希字段",
          bool(reset_logs) and all(pwd_new not in x["description"] and pwd_init not in x["description"]
                                   and "password_hash" not in x["description"] for x in ulog_items),
          [x["description"] for x in ulog_items])
    u_upd_logs = [x for x in ulog_items if "更新用户" in (x["description"] or "") and "→" in (x["description"] or "")]
    check("用户资料修改日志含 diff 且手机号脱敏",
          bool(u_upd_logs) and "13912345678" not in u_upd_logs[0]["description"],
          [x["description"] for x in u_upd_logs])
    r_login_new = requests.post(f"{BASE}/auth/login", data={"username": uname, "password": pwd_new}, timeout=15)
    check("重置后的新密码可正常登录（验证密码确实已重置）", r_login_new.status_code == 200, r_login_new.status_code)

    # 角色新增 + 权限/数据范围修改
    role_name = f"{M}审计角色"
    r_cr = api("POST", "/roles", tokA, json={"name": role_name, "data_scope": "self", "description": "自测审计角色"})
    check("创建测试角色成功", r_cr.status_code == 200, r_cr.text[:200])
    test_rid = j(r_cr)["data"]["id"]
    cleanup_ids["roles"].append(test_rid)
    r_rp = api("PUT", f"/roles/{test_rid}/permissions", tokA,
               json={"permissions": ["customer:view"], "data_scope": "dept"})
    check("修改测试角色权限与数据范围成功", r_rp.status_code == 200, r_rp.text[:200])
    r_rlogs = api("GET", "/operation-logs", tokA, params={"module": "roles", "keyword": role_name, "page_size": 50})
    rlog_items = j(r_rlogs)["data"]["items"]
    check("角色权限修改产生审计日志（含权限/数据范围变化）",
          any("权限" in (x["description"] or "") and "→" in (x["description"] or "") for x in rlog_items),
          [x["description"] for x in rlog_items])

    # ==================== 4. /cases/push 防覆盖 ====================
    case_list = j(api("GET", "/cases", tokA, params={"page": 1, "page_size": 1}))["data"]["items"]
    assert case_list, "库中无可用案件"
    target_case = case_list[0]
    case_id = int(target_case["id"])
    sheet = target_case["source_sheet"]
    row_no = target_case["source_row"]

    db = SessionLocal()
    try:
        from app.models.case import Case
        c_row = db.query(Case).filter(Case.id == case_id).first()
        case_backup = {"id": case_id, "remark": c_row.remark, "updated_at": c_row.updated_at}
        case_section_start_log_id = int(db.execute(text("SELECT COALESCE(MAX(id),0) FROM operation_logs")).scalar())
    finally:
        db.close()

    expected_push_summary = (
        f"工作台写入 {sheet} 第{row_no}行（{target_case.get('customer_name') or ''}）：remark"
    )

    orig_remark = case_backup["remark"]
    r_p1 = api("POST", "/cases/push", tokA, json={
        "sheet": sheet, "row": row_no, "case_id": case_id, "values": {"remark": orig_remark},
    })
    check("push 传 case_id 写入原 remark 成功",
          r_p1.status_code == 200 and r_p1.json()["data"]["case"]["remark"] == (orig_remark or ""),
          f"{r_p1.status_code} {r_p1.text[:200]}")

    marker_conflict = f"{M}冲突值不应写入"
    r_p2 = api("POST", "/cases/push", tokA, json={
        "sheet": sheet, "row": row_no, "case_id": case_id,
        "base_updated_at": "2020-01-01T00:00:00", "values": {"remark": marker_conflict},
    })
    after_409 = j(api("GET", f"/cases/{case_id}", tokA))["data"]
    check("过期 base_updated_at 返回 409（含 updated_at 提示）且值未被覆盖",
          r_p2.status_code == 409 and "updated_at" in r_p2.text
          and after_409["remark"] == (orig_remark or "") and after_409["remark"] != marker_conflict,
          f"{r_p2.status_code} {r_p2.text[:200]}")

    r_p3 = api("POST", "/cases/push", tokA, json={
        "sheet": sheet, "row": row_no, "values": {"remark": orig_remark},
    })
    check("不传新字段时按 sheet/row 原调用方式仍正常（200）",
          r_p3.status_code == 200 and r_p3.json()["data"]["id"] == case_id,
          f"{r_p3.status_code} {r_p3.text[:200]}")

    r_p404 = api("POST", "/cases/push", tokA, json={
        "case_id": 999999999, "values": {"remark": "x"},
    })
    check("push 传不存在的 case_id 返回 404", r_p404.status_code == 404, r_p404.status_code)

    # 额外验证非过期 base_updated_at（当前时间+容差内）可正常写入
    cur_updated = after_409.get("updated_at")  # 'YYYY-MM-DD HH:MM:SS'
    base_ok = (cur_updated or "").replace(" ", "T")
    if base_ok:
        r_p_ok = api("POST", "/cases/push", tokA, json={
            "case_id": case_id, "base_updated_at": base_ok, "values": {"remark": orig_remark},
        })
        check("传有效（未过期）base_updated_at 时正常写入", r_p_ok.status_code == 200,
              f"{r_p_ok.status_code} {r_p_ok.text[:200]}")

    # ==================== 5. 提成结算自动生成财务付款单 ====================
    r_bp = api("POST", "/basedata/partners", tokA, json={"name": f"{M}介绍人", "partner_types": ["introducer"]})
    check("创建测试介绍人（合作方）成功", r_bp.status_code == 200, r_bp.text[:200])
    partner_id = j(r_bp)["data"]["id"]
    cleanup_ids["partners"].append(partner_id)

    r_cc = api("POST", "/customers", tokA, json={"name": f"{M}提成客户", "type": "enterprise"})
    comm_cust_id = j(r_cc)["data"]["id"]
    cleanup_ids["customers"].append(comm_cust_id)

    r_ref = api("POST", "/referrals", tokA, json={
        "customer_id": comm_cust_id, "referrer_type": "partner", "referrer_id": partner_id, "share_ratio": 100,
    })
    check("登记介绍关系成功", r_ref.status_code == 200, r_ref.text[:200])
    cleanup_ids["referrals"].append(j(r_ref)["data"]["id"])

    r_rule = api("POST", "/referrals/commission-rules", tokA, json={
        "name": f"{M}专属提成规则", "referrer_type": "partner", "referrer_id": partner_id,
        "ratio": 10, "priority": 999,
    })
    check("创建测试提成规则成功（10%，绑定专属介绍人）", r_rule.status_code == 200, r_rule.text[:200])
    cleanup_ids["rules"].append(j(r_rule)["data"]["id"])

    r_pay = api("POST", "/payments/record", tokA, json={
        "customer_id": comm_cust_id, "amount": 2000, "payment_type": "other",
        "payment_date": today_str, "payment_method": "bank_transfer", "remark": f"{M}提成测试收款",
    })
    check("登记收款成功并触发提成计提", r_pay.status_code == 200, r_pay.text[:200])
    pay_id = j(r_pay)["data"]["id"]

    r_cl = api("GET", "/referrals/commissions", tokA, params={"customer_id": comm_cust_id, "limit": 50})
    earn_rows = [x for x in j(r_cl)["data"]["items"] if x["log_kind"] == "earn" and x["payment_id"] == pay_id]
    check("生成该笔收款对应的提成流水（金额 200 元）",
          bool(earn_rows) and earn_rows[0]["amount"] == 200, earn_rows)
    comm_id = earn_rows[0]["id"]

    api("POST", f"/referrals/commissions/{comm_id}/confirm", tokA)
    voucher_text = f"{M}结算凭证"
    r_settle = api("POST", f"/referrals/commissions/{comm_id}/settle", tokA, json={"settle_voucher": voucher_text})
    check("提成结算接口成功（200）且返回 payout 信息",
          r_settle.status_code == 200 and j(r_settle)["data"].get("payout_id"), r_settle.text[:200])

    db = SessionLocal()
    try:
        from app.models.finance_ext import Payout
        found_payouts = []
        for p_row in db.query(Payout).filter(Payout.is_deleted == 0).all():
            ej = p_row.extra_json or {}
            if isinstance(ej, dict) and ej.get("commission_id") == comm_id:
                found_payouts.append(p_row)
        ok_payout = (
            len(found_payouts) == 1
            and float(found_payouts[0].amount) == 200.0
            and found_payouts[0].status == "pending"
            and found_payouts[0].partner_id is None
            and found_payouts[0].created_by is not None
            and found_payouts[0].voucher_no == voucher_text
        )
        check("DB payouts 中存在 extra_json.commission_id 对应记录，金额/pending/凭证/partner_id 正确",
              ok_payout,
              [(p.id, float(p.amount), p.status, p.partner_id, p.extra_json) for p in found_payouts])
        if found_payouts:
            payout_pk = found_payouts[0].id
            if payout_pk not in cleanup_ids["payouts"]:
                cleanup_ids["payouts"].append(payout_pk)
            # 验证付款审批列表中可见
            r_fin_list = api("GET", "/finance/payouts", tokA, params={"status": "pending", "keyword": "介绍人提成结算"})
            fin_items = j(r_fin_list)["data"]["items"]
            check("生成的提成付款单在财务管理付款列表（pending）可见",
                  any(x["id"] == payout_pk for x in fin_items), fin_items[:3])
    finally:
        db.close()

except Exception as exc:
    import traceback
    traceback.print_exc()
    results.append((f"未捕获异常：{exc}", False))
finally:
    # ==================== 精确清理本次测试产生的全部数据与日志 ====================
    db = SessionLocal()
    try:
        # 0. 先恢复案件 remark 与 updated_at
        if case_backup is not None:
            db.execute(
                text("UPDATE cases SET remark=:rm, updated_at=:ua WHERE id=:cid"),
                {"rm": case_backup["remark"], "ua": case_backup["updated_at"], "cid": case_backup["id"]},
            )
        if expected_push_summary:
            for lrow in db.execute(
                    text("SELECT id FROM operation_logs WHERE id > :sid AND module='cases' AND description = :desc"),
                    {"sid": case_section_start_log_id, "desc": expected_push_summary}).fetchall():
                case_push_log_ids.append(lrow[0])

        # 1. 找出本测试所有相关提成流水（含测试客户/介绍人名下），据此清理关联付款单与审批单
        comm_rows = []
        for cid in cleanup_ids["customers"]:
            comm_rows.extend(db.execute(
                text("SELECT id FROM commission_logs WHERE customer_id=:cid"), {"cid": cid}).fetchall())
        for pid in cleanup_ids["partners"]:
            comm_rows.extend(db.execute(
                text("SELECT id FROM commission_logs WHERE referrer_type='partner' AND referrer_id=:pid"),
                {"pid": pid}).fetchall())
        comm_ids = sorted({r[0] for r in comm_rows})

        # 扫描本次新增的提成结算付款单（extra_json.commission_id 命中测试提成或事由含测试标记）
        payout_ids = list(cleanup_ids["payouts"])
        approval_ids = list(cleanup_ids["approvals"])
        all_payouts = db.execute(text("SELECT id, extra_json FROM payouts WHERE id > 0")).fetchall()
        for prow in all_payouts:
            try:
                ej = json.loads(prow[1]) if isinstance(prow[1], str) else (prow[1] or {})
            except (TypeError, ValueError):
                ej = {}
            if isinstance(ej, dict) and ej.get("commission_id") in comm_ids and prow[0] not in payout_ids:
                payout_ids.append(prow[0])

        # 仅清理付款事由含“介绍人提成结算”且属于本测试提成的审批单
        for p_id in payout_ids:
            for arow in db.execute(
                    text("SELECT id FROM approvals WHERE biz_type='payout' AND biz_id=:pid"),
                    {"pid": p_id}).fetchall():
                if arow[0] not in approval_ids:
                    approval_ids.append(arow[0])

        for a_id in approval_ids:
            db.execute(text("DELETE FROM notifications WHERE biz_type='approval' AND biz_id=:aid"), {"aid": a_id})
            db.execute(text("DELETE FROM approvals WHERE id=:aid"), {"aid": a_id})
        for p_id in payout_ids:
            db.execute(text("DELETE FROM payouts WHERE id=:pid"), {"pid": p_id})

        # 2. 删除提成、积分、规则、介绍关系、收付款与核销
        for c_id in comm_ids:
            db.execute(text("DELETE FROM commission_logs WHERE id=:cid"), {"cid": c_id})
        for pid in cleanup_ids["partners"]:
            db.execute(text("DELETE FROM point_logs WHERE referrer_type='partner' AND referrer_id=:pid"), {"pid": pid})
        for rid in cleanup_ids["rules"]:
            db.execute(text("DELETE FROM commission_rules WHERE id=:rid"), {"rid": rid})
        for r_id in cleanup_ids["referrals"]:
            db.execute(text("DELETE FROM referrals WHERE id=:rid"), {"rid": r_id})
        for c_id in cleanup_ids["customers"]:
            db.execute(text(
                "DELETE FROM payment_allocations WHERE payment_id IN (SELECT id FROM (SELECT id FROM payments WHERE customer_id=:cid) t)"
            ), {"cid": c_id})
            db.execute(text("DELETE FROM payment_allocations WHERE biz_type='service' AND biz_id IN "
                            "(SELECT id FROM (SELECT id FROM services WHERE customer_id=:cid) s)"), {"cid": c_id})
            db.execute(text("DELETE FROM payments WHERE customer_id=:cid"), {"cid": c_id})

        # 3. 删除本次测试产生的操作日志（按唯一标记 M 与精确收集的日志 ID，避免误删他人日志）
        db.execute(text("DELETE FROM operation_logs WHERE id > :sl AND (description LIKE :mk OR LOWER(description) LIKE :mkl)"),
                   {"sl": start_log_id, "mk": f"%{M}%", "mkl": f"%{M.lower()}%"})
        for lid in case_push_log_ids:
            db.execute(text("DELETE FROM operation_logs WHERE id=:lid"), {"lid": lid})

        # 4. 删除角色、用户（先删关联表）
        for rid in cleanup_ids["roles"]:
            db.execute(text("DELETE FROM roles WHERE id=:rid"), {"rid": rid})
        for uid in cleanup_ids["users"]:
            db.execute(text("DELETE FROM user_roles WHERE user_id=:uid"), {"uid": uid})
            db.execute(text("DELETE FROM users WHERE id=:uid"), {"uid": uid})

        # 5. 删除测试客户及关联子表、合作方
        for c_id in cleanup_ids["customers"]:
            db.execute(text("DELETE FROM pool_logs WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM customer_tag_relations WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM customer_collaborators WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM customer_aliases WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM contacts WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM follow_records WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM transfer_requests WHERE customer_id=:cid"), {"cid": c_id})
            db.execute(text("DELETE FROM customers WHERE id=:cid"), {"cid": c_id})
        for pid in cleanup_ids["partners"]:
            db.execute(text("DELETE FROM partners WHERE id=:pid"), {"pid": pid})

        db.commit()
    except Exception as clean_exc:
        db.rollback()
        print("cleanup warn:", clean_exc)
    finally:
        db.close()

passed = sum(1 for _, ok in results if ok)
print(f"\n===== 设计优化整改自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
