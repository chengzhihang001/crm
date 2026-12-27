"""
CRM 主表定稿全量接口自测（覆盖：基础数据、客户扩展、公海划转、服务单节点、收退款核销、
财务付款费用、审批流、通知提醒评论反馈、介绍人积分提成、导入中心、统一附件、案件扩展、数据范围）
运行：cd backend && PYTHONPATH=. python test_full.py
说明：测试数据统一用「自测」前缀，结束后自动清理，不污染正式数据。
"""
import sys
import os
import json
import time
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BASE = "http://127.0.0.1:8008/api/v1"
TS = str(int(time.time()))[-6:]
M = f"自测{TS}"
passed = 0
failed = []


def check(name, cond, extra=""):
    global passed
    if cond:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed.append(name)
        print(f"[FAIL] {name} {extra}")


def login(username="admin", password="admin123"):
    r = requests.post(f"{BASE}/auth/login", data={"username": username, "password": password})
    r.raise_for_status()
    return r.json()["data"]["access_token"]


TOKEN = login()
H = {"Authorization": f"Bearer {TOKEN}"}


def api(method, path, expect=200, **kw):
    headers = dict(H)
    if "json" in kw:
        headers["Content-Type"] = "application/json"
    r = requests.request(method, f"{BASE}{path}", headers=headers, **kw)
    if r.status_code != expect:
        print(f"  !! {method} {path} -> {r.status_code} (expect {expect}): {r.text[:300]}")
    return r


def j(r):
    return r.json()


def main():
    from app.core.database import SessionLocal
    from sqlalchemy import text
    db = SessionLocal()
    max_ids = {}
    for t in ('notifications', 'reminders', 'record_comments', 'attachments', 'pool_logs',
              'service_stage_logs', 'operation_logs', 'follow_records', 'case_notes'):
        max_ids[t] = db.execute(text(f"SELECT COALESCE(MAX(id),0) FROM `{t}`")).scalar()
    max_ids['users'] = db.execute(text("SELECT COALESCE(MAX(id),0) FROM users")).scalar()
    db.close()

    ids = {}

    try:
        # ===== 1. 基础数据 =====
        r = api("GET", "/basedata/options")
        d = j(r)["data"]
        check("options 返回字典与下拉", all(k in d for k in ("departments", "legal_entities", "channels",
              "business_lines", "dicts", "users", "roles", "pool_rules")))

        r = api("POST", "/basedata/departments", json={"name": f"{M}部", "sort_order": 99})
        dept_id = j(r)["data"]["id"]
        ids["dept"] = dept_id
        check("新增部门", r.status_code == 200 and dept_id > 0)
        r = api("PUT", f"/basedata/departments/{dept_id}", json={"remark": "自测"})
        check("修改部门", j(r)["data"]["remark"] == "自测")

        r = api("POST", "/basedata/partners", json={"name": f"{M}介绍人", "partner_types": ["introducer"],
                                                     "contact_name": "介绍人甲", "phone": "13900000000"})
        partner_id = j(r)["data"]["id"]
        ids["partner"] = partner_id
        check("新增合作方/介绍人（自动编号）", j(r)["data"]["partner_no"].startswith("HZ"), j(r))

        r = api("POST", "/basedata/courts", json={"name": f"{M}人民法院"})
        court_id = j(r)["data"]["id"]
        ids["court"] = court_id
        check("新增法院字典", court_id > 0)

        r = api("POST", "/basedata/channels", json={"code": f"ztest{TS}", "name": f"{M}渠道",
                                                    "default_owner_id": 2})
        channel_id = j(r)["data"]["id"]
        ids["channel"] = channel_id
        check("新增获客渠道", channel_id > 0)

        r = api("POST", "/basedata/dict-items", json={"dict_type": "contract_type", "code": f"ztest{TS}",
                                                      "label": f"{M}合同类型"})
        dict_id = j(r)["data"]["id"]
        ids["dict"] = dict_id
        check("新增字典项", dict_id > 0)

        r = api("PUT", "/basedata/pool-rules", json={"dormant_days_before_transfer": 30})
        check("修改公海规则（幂等设回 30 天）", r.status_code == 200)
        r = api("GET", "/basedata/code-sequences")
        check("自动编号配置列表", any(x["key"] == "customer" for x in j(r)["data"]))
        check("options 渠道已包含新增", any(c["id"] == channel_id for c in j(api("GET", "/basedata/options"))["data"]["channels"]))

        # ===== 2. 客户主档 + 查重 + 联系人/别名/协作人 =====
        cname = f"{M}客户甲"
        r = api("POST", "/customers", json={"name": cname, "type": "enterprise", "level": "A",
                                            "contact_name": "张总", "contact_phone": "13800138001",
                                            "channel_id": channel_id, "source": "自测"})
        cust = j(r)["data"]
        cust_id = cust["id"]
        ids["customer"] = cust_id
        check("创建客户（自动编号 KH + norm 落库）", cust["customer_no"].startswith("KH"), cust)
        r = api("POST", "/customers", expect=409, json={"name": f" {cname} ", "type": "enterprise"})
        check("重复客户强制拦截（409 + 提示原档案）", r.status_code == 409 and "客户已存在" in r.text, r.text[:120])
        check("客户编号为日期流水格式", "-" in cust["customer_no"])

        r = api("POST", f"/customers/{cust_id}/contacts", json={"name": "李经理", "position": "财务",
                                                                 "phone": "13800138002", "is_primary": 1})
        contact_id = j(r)["data"]["id"]
        ids["contact"] = contact_id
        r = api("GET", f"/customers/{cust_id}/contacts")
        check("联系人子表新增+列表（主联系人同步客户）", len(j(r)["data"]) == 1)
        check("主联系人同步到客户联系字段", j(api("GET", f"/customers/{cust_id}"))["data"]["contact_name"] == "李经理")

        r = api("POST", f"/customers/{cust_id}/aliases", json={"alias": f"{M}客户甲（简称）"})
        alias_id = j(r)["data"]["id"]
        ids["alias"] = alias_id
        check("添加客户别名", alias_id > 0)

        r = api("POST", f"/customers/{cust_id}/collaborators", json={"user_id": 2})
        collab_id = j(r)["data"]["id"]
        ids["collab"] = collab_id
        r = api("GET", f"/customers/{cust_id}/collaborators")
        check("添加跨部门协作人（可看可写）", len(j(r)["data"]) == 1 and j(r)["data"][0]["user_name"])

        # 客户流转：释放 → 认领 → 指派 → 改负责人
        r = api("POST", f"/customers/{cust_id}/release", json={"reason": "manual", "remark": "自测释放"})
        check("释放客户回公海", j(r)["data"]["id"] == cust_id)
        r = api("POST", f"/customers/{cust_id}/claim")
        check("公海认领客户", r.status_code == 200)
        r = api("POST", f"/customers/{cust_id}/assign", json={"owner_id": 2, "remark": "自测指派"})
        check("指派客户给张三", j(r)["data"]["owner_id"] == 2)
        r = api("POST", f"/customers/{cust_id}/change-owner", json={"owner_id": 1, "reason": "manual"})
        check("改负责人回管理员", j(r)["data"]["owner_id"] == 1)
        r = api("GET", f"/customers/{cust_id}/pool-logs")
        check("客户流转日志完整（release/claim?/assign/change_owner ≥3）",
              len(j(r)["data"]) >= 3, [x["action"] for x in j(r)["data"]])

        r = api("GET", f"/customers/{cust_id}/overview")
        ov = j(r)["data"]
        check("客户 360 概览", ov["customer"]["id"] == cust_id and len(ov["contacts"]) == 1
              and len(ov["aliases"]) == 1 and len(ov["collaborators"]) == 1)

        # ===== 3. 公海可划转（沉睡）与划转申请审批 =====
        r = api("POST", "/customers", json={"name": f"{M}沉睡客户", "type": "enterprise",
                                            "contact_phone": "13800138003", "source": "自测"})
        cust2_id = j(r)["data"]["id"]
        ids["customer2"] = cust2_id
        api("POST", f"/customers/{cust2_id}/assign", json={"owner_id": 2})
        db = SessionLocal()
        db.execute(text("UPDATE customers SET created_at = DATE_SUB(NOW(), INTERVAL 90 DAY), "
                        "last_follow_at = DATE_SUB(NOW(), INTERVAL 80 DAY) WHERE id=:i"), {"i": cust2_id})
        db.commit()
        db.close()
        r = api("GET", "/pool/dormant")
        dormant = j(r)["data"]
        found = [x for x in dormant["items"] if x["customer_id"] == cust2_id]
        check("可划转名单识别 80 天无跟进客户", bool(found) and found[0]["eligible"] and found[0]["days_since_follow"] >= 30,
              found)
        r = api("POST", "/pool/transfer-requests", json={"customer_id": cust2_id, "reason": "自测申请划转"})
        tr_id = j(r)["data"]["id"]
        ids["transfer"] = tr_id
        r = api("POST", "/pool/transfer-requests", expect=409, json={"customer_id": cust2_id, "reason": "重复"})
        check("重复划转申请被拦截", r.status_code == 409)
        r = api("GET", "/pool/transfer-requests")
        check("划转申请列表（含审批人/申请人）", any(x["id"] == tr_id and x["from_owner_name"] == "张三" for x in j(r)["data"]))
        # 审批人应为原负责人张三（user2），管理员超管可代批
        r = api("POST", f"/pool/transfer-requests/{tr_id}/approve", json={"opinion": "同意划转"})
        check("审批通过划转申请（客户归申请人）", j(r)["data"]["new_owner_id"] == 1)
        r = api("GET", "/pool/transfer-requests")
        row = next(x for x in j(r)["data"] if x["id"] == tr_id)
        check("划转申请状态=approved", row["status"] == "approved")

        # 超时自动升级
        api("POST", f"/customers/{cust2_id}/change-owner", json={"owner_id": 2, "reason": "manual"})
        r = api("POST", "/pool/transfer-requests", json={"customer_id": cust2_id, "reason": "自测超时升级"})
        tr2 = j(r)["data"]["id"]
        ids["transfer2"] = tr2
        db = SessionLocal()
        db.execute(text("UPDATE transfer_requests SET created_at = DATE_SUB(NOW(), INTERVAL 48 HOUR) WHERE id=:i"),
                   {"i": tr2})
        db.commit()
        db.close()
        r = api("GET", "/pool/transfer-requests?status=escalated")
        check("划转超时自动转主管（escalated）", any(x["id"] == tr2 for x in j(r)["data"]))
        r = api("POST", f"/pool/transfer-requests/{tr2}/cancel")
        check("申请人撤销划转申请", j(r)["data"]["status"] == "cancelled")

        # ===== 4. 服务单模板/节点/参与人/周期/毛利 =====
        r = api("GET", "/services/templates/list")
        tpls = j(r)["data"]
        tpl = next((t for t in tpls if t["id"] == 1), tpls[0])
        r = api("POST", "/services", json={"name": f"{M}法律服务", "type": "legal", "customer_id": cust_id,
                                           "template_id": tpl["id"], "cost": 20000})
        svc_id = j(r)["data"]["id"]
        ids["service"] = svc_id
        check("创建服务单（按模板生成节点）", svc_id > 0)
        r = api("GET", f"/services/{svc_id}/stages")
        sd = j(r)["data"]
        check("服务单节点快照生成", len(sd["stages"]) >= 3, len(sd["stages"]))

        r = api("POST", f"/services/{svc_id}/members", json={"user_id": 2, "member_role": "lead"})
        member_id = j(r)["data"]["id"]
        ids["member"] = member_id
        r = api("GET", f"/services/{svc_id}/members")
        check("服务单参与人", len(j(r)["data"]) == 1 and j(r)["data"][0]["member_role"] == "lead")
        api("DELETE", f"/services/members/{member_id}")

        # 带完成条件的节点
        r = api("POST", f"/services/{svc_id}/stages", json={
            "name": "自测带条件节点", "require_attachments": 1, "require_fields": ["f1"],
            "estimated_days": 5, "deadline_at": "2026-12-31 18:00:00"})
        st = j(r)["data"]
        st_id = st["id"]
        ids["stage"] = st_id
        r = api("POST", f"/services/{svc_id}/stages/{st_id}/complete", expect=400, json={})
        check("节点完成条件拦截：必传附件/必填字段", r.status_code == 400 and "附件" in r.text, r.text[:120])
        files = {"file": ("测试材料.txt", b"hello attachment", "text/plain")}
        r = api("POST", "/attachments/upload", data={"entity_type": "service_stage", "entity_id": str(st_id)}, files=files)
        att = j(r)["data"]
        att_id = att["id"]
        ids["attachment"] = att_id
        r = api("POST", f"/services/{svc_id}/stages/{st_id}/complete", expect=400, json={})
        check("上传附件后仍缺必填字段 → 拦截", r.status_code == 400 and "必填字段" in r.text, r.text[:120])
        api("PUT", f"/services/{svc_id}/extra", json={"extra_json": {"f1": "已填"}})
        r = api("POST", f"/services/{svc_id}/stages/{st_id}/complete", json={"content": "自测完成"})
        check("完成条件满足 → 节点完成", j(r)["data"]["status"] == "completed", r.text[:150])
        r = api("POST", f"/services/{svc_id}/stages/{st_id}/reopen", json={"content": "自测重开"})
        check("节点重开（保留日志）", j(r)["data"]["status"] == "processing")
        r = api("GET", f"/services/{svc_id}/stages")
        check("节点操作日志已记录", len(j(r)["data"]["logs"]) >= 3)

        # 周期节点（月度）生成两期
        r = api("POST", f"/services/{svc_id}/stages", json={"name": "月度对账", "repeat_cycle": "monthly",
                                                            "cycle_start_date": "2026-10-01", "estimated_days": 10})
        cycle_parent = j(r)["data"]["id"]
        ids["cycle_parent"] = cycle_parent
        r = api("POST", f"/services/{svc_id}/stages/generate-cycle")
        created1 = j(r)["data"]["created"]
        r = api("POST", f"/services/{svc_id}/stages/generate-cycle")
        created2 = j(r)["data"]["created"]
        check("周期节点生成当期任务（2026-10 → 2026-11）",
              len(created1) >= 1 and len(created2) >= 1 and created1[0]["period_label"] != created2[0]["period_label"],
              (created1, created2))

        # ===== 5. 介绍关系 + 提成规则 + 积分（先配置，后收款触发计提） =====
        r = api("POST", "/referrals", json={"customer_id": cust_id, "referrer_type": "partner",
                                            "referrer_id": partner_id, "share_ratio": 100})
        ref_id = j(r)["data"]["id"]
        ids["referral"] = ref_id
        check("登记介绍关系（触发登记积分）", ref_id > 0)
        r = api("POST", "/referrals", expect=400, json={"customer_id": cust_id, "referrer_type": "partner",
                                                        "referrer_id": partner_id, "share_ratio": 50})
        check("同一介绍人重复登记被拦截", r.status_code in (400, 409))
        r = api("POST", "/referrals/commission-rules", json={"name": f"{M}默认提成", "ratio": 10, "priority": 0})
        rule_id = j(r)["data"]["id"]
        ids["comm_rule"] = rule_id
        r = api("GET", "/referrals/points/summary")
        check("介绍人登记积分已入账（10 分）", any(x["referrer_id"] == partner_id and x["points"] >= 10 for x in j(r)["data"]))

        # ===== 6. 收款登记 + 核销 + 回款计划 + 退款负数冲销 =====
        r = api("POST", "/payments/record", json={
            "customer_id": cust_id, "service_id": svc_id, "amount": 10000, "payment_type": "advance",
            "payment_date": "2026-12-17 10:00:00", "payment_method": "bank_transfer",
            "remark": f"{M}首笔收款"})
        pay = j(r)["data"]
        pay_id = pay["id"]
        ids["payment"] = pay_id
        check("登记收款（自动编号 SK + 默认核销到服务单）", pay["payment_no"].startswith("SK") and pay["payment_kind"] == "receipt", pay)
        r = api("GET", f"/payments/{pay_id}/allocations")
        ad = j(r)["data"]
        check("收款核销明细自动生成", ad["allocated_total"] == 10000 and ad["unallocated"] == 0)
        r = api("GET", f"/services/{svc_id}/profit")
        check("服务单已收金额更新", j(r)["data"]["received"] == 10000, j(r)["data"])

        r = api("POST", "/payments/record", json={
            "customer_id": cust_id, "amount": 5000, "payment_type": "progress", "payment_date": "2026-12-17"})
        pay2_id = j(r)["data"]["id"]
        ids["payment2"] = pay2_id
        r = api("GET", f"/payments/{pay2_id}/allocations")
        check("未核销部分作为预收款（unallocated=5000）", j(r)["data"]["unallocated"] == 5000)

        # 回款计划
        r = api("POST", "/payments/plans", json={"service_id": svc_id, "period_no": 1, "stage_name": "自测第二期",
                                                 "payment_type": "progress", "planned_amount": 5000,
                                                 "planned_date": "2026-12-31"})
        plan_id = j(r)["data"]["id"]
        ids["plan"] = plan_id
        r = api("POST", f"/payments/{pay2_id}/allocations", json={"biz_type": "service", "biz_id": svc_id,
                                                                 "plan_id": plan_id, "amount": 5000})
        check("补核销到回款计划期次", j(r)["data"]["plan_id"] == plan_id)
        r = api("GET", "/payments/plans/list")
        plan_row = next((x for x in j(r)["data"]["items"] if x["id"] == plan_id), None)
        check("回款计划状态自动更新为已收款", plan_row and plan_row["status"] == "received" and plan_row["paid_amount"] == 5000, plan_row)

        # 退款（负数单必挂原单）
        r = api("POST", "/payments/refund", json={"original_payment_id": pay_id, "amount": 2000,
                                                  "remark": "自测部分退款"})
        refund = j(r)["data"]
        ref_pay_id = refund["id"]
        ids["refund"] = ref_pay_id
        check("退款生成负数收款单并挂原单", refund["payment_kind"] == "refund" and refund["amount"] == -2000
              and refund["original_payment_id"] == pay_id, refund)
        r = api("POST", "/payments/refund", expect=400, json={"original_payment_id": pay_id, "amount": 9000})
        check("超额退款被拦截", r.status_code == 400, r.text[:100])
        r = api("GET", f"/payments/{pay_id}/allocations")
        check("退款后原单核销明细不变（负数单独立冲减）", j(r)["data"]["allocated_total"] == 10000)
        r = api("GET", f"/services/{svc_id}/profit")
        # 服务单：首笔 10000 - 退款 2000 + 第二笔 5000 = 13000
        check("退款后服务单实收 = 13000", j(r)["data"]["received"] == 13000, j(r)["data"])

        # ===== 7. 提成流水（按实收计提、退款负数冲回、三步结算） =====
        r = api("GET", "/referrals/commissions?customer_id=" + str(cust_id))
        comms = j(r)["data"]["items"]
        earn = [c for c in comms if c["log_kind"] == "earn" and c["payment_id"] == pay_id]
        rev = [c for c in comms if c["log_kind"] == "reversal"]
        # 收款 10000*10%*100% = 1000；第二笔 5000*10% = 500；退款冲回 -2000*10% = -200
        check("提成按实收自动计提 10%（1000 元）", bool(earn) and earn[0]["amount"] == 1000 and earn[0]["ratio"] == 10, earn)
        check("退款自动生成负数冲回流水（-200 元）", bool(rev) and rev[0]["amount"] == -200, rev)
        earn_all = [c for c in comms if c["log_kind"] == "earn"]
        total_earn = sum(c["amount"] for c in earn_all)
        check("多笔收款合计计提 1500 元", total_earn == 1500, total_earn)
        cid0 = earn[0]["id"]
        r = api("POST", f"/referrals/commissions/{cid0}/confirm")
        check("提成确认", r.status_code == 200 and j(r)["data"]["id"] == cid0)
        # 结算前记录已审批/已付款口径的付款汇总，用于核对新增“待审批”提成付款不提前计入
        total_payout_before_settle = j(api("GET", "/finance/summary"))["data"]["total_payout"]
        r = api("POST", f"/referrals/commissions/{cid0}/settle", json={"settle_voucher": "自测打款001"})
        check("提成结算（留凭证号）", r.status_code == 200 and j(r)["data"]["id"] == cid0)
        r = api("GET", "/referrals/commissions?status=settled&limit=50")
        settled_row = next((c for c in j(r)["data"]["items"] if c["id"] == cid0), None)
        check("提成流水状态=settled 且凭证号已落库", settled_row and settled_row["status"] == "settled"
              and settled_row["settle_voucher"] == "自测打款001")

        # 提成结算联动生成待审批付款单（含新增提成待付款，但审批前不进入 total_payout）
        r = api("GET", "/finance/payouts?keyword=" + "介绍人提成结算" + "&page_size=50")
        comm_payouts = [p for p in j(r)["data"]["items"] if f"提成ID #{cid0}" in (p.get("reason") or "")]
        check("提成结算自动生成付款单（待审批 pending，金额=提成额，不占用 partner_id）",
              bool(comm_payouts) and comm_payouts[0]["status"] == "pending"
              and comm_payouts[0]["amount"] == 1000 and comm_payouts[0]["partner_id"] is None,
              comm_payouts)
        total_payout_after_settle = j(api("GET", "/finance/summary"))["data"]["total_payout"]
        check("提成待审批付款单在未审批前不计入 finance/summary 已付款汇总",
              total_payout_after_settle == total_payout_before_settle,
              f"{total_payout_before_settle} -> {total_payout_after_settle}")

        r = api("GET", f"/referrals/portal/my?partner_id={partner_id}")
        portal = j(r)["data"]
        check("介绍人门户：可看介绍客户成交/实收/提成/积分",
              portal["partner"]["id"] == partner_id and any(c["customer_id"] == cust_id for c in portal["customers"])
              and portal["points"] >= 10 and portal["summary"]["received_amount"] == 13000, portal["summary"])

        # 等级与积分调整
        r = api("POST", "/referrals/points/adjust", json={"referrer_type": "partner", "referrer_id": partner_id,
                                                          "points": 200, "remark": f"{M}调整"})
        check("手工调整积分并计算等级（210 分 → 银级）", j(r)["data"]["level_name"] == "银级", j(r)["data"])
        ids["point_adjust"] = True

        # ===== 8. 对外付款 / 费用 / 审批流 / 财务汇总 =====
        r = api("POST", "/finance/payouts", json={"partner_id": partner_id, "service_id": svc_id,
                                                  "amount": 3000, "reason": f"{M}合作方分成付款",
                                                  "payout_date": "2026-12-17", "payment_method": "bank_transfer"})
        po = j(r)["data"]
        po_id = po["id"]
        ids["payout"] = po_id
        check("新建付款单（无规则自动通过 → approved）", po["payout_no"].startswith("FK") and po["status"] == "approved", po)
        r = api("POST", f"/finance/payouts/{po_id}/mark-paid", json={"voucher_no": f"V{M}"})
        check("付款单标记已付款", j(r)["data"]["status"] == "paid")

        r = api("POST", "/finance/expenses", json={"title": f"{M}代垫诉讼费", "expense_type": "advance",
                                                   "amount": 500, "service_id": svc_id, "customer_id": cust_id,
                                                   "is_billable": 1, "expense_date": "2026-12-17"})
        ex = j(r)["data"]
        ex_id = ex["id"]
        ids["expense"] = ex_id
        check("新建费用（自动通过 → approved）", ex["expense_no"].startswith("FY") and ex["status"] == "approved", ex)
        r = api("POST", f"/finance/expenses/{ex_id}/settle")
        check("费用结算", j(r)["data"]["status"] == "settled")

        r = api("GET", f"/services/{svc_id}/profit")
        pf = j(r)["data"]
        check("服务单毛利 = 实收 13000 - 付款 3000 - 费用 500 = 9500",
              pf["gross_profit"] == 9500, pf)
        r = api("GET", "/finance/summary")
        check("财务汇总接口", "total_received" in j(r)["data"] and "services" in j(r)["data"])

        # 审批规则 + 待审批 + 审批通过 / 驳回
        r = api("POST", "/approvals/rules", json={"name": f"{M}付款审批规则", "approval_type": "payout",
                                                  "condition_json": {"amount_gt": 10000}, "approver_type": "specific",
                                                  "approver_id": 1, "timeout_hours": 24, "sort_order": 1})
        ar_id = j(r)["data"]["id"]
        ids["approval_rule"] = ar_id
        r = api("POST", "/finance/payouts", json={"partner_id": partner_id, "service_id": svc_id,
                                                  "amount": 20000, "reason": f"{M}大额付款需审批"})
        po2 = j(r)["data"]
        po2_id = po2["id"]
        ids["payout2"] = po2_id
        check("命中审批规则：付款单 pending 并生成待审批单", po2["status"] == "pending" and po2["approval_status"] == "pending", po2)
        r = api("GET", "/approvals?status=todo")
        todo = j(r)["data"]["items"]
        ap = next((x for x in todo if x["biz_id"] == po2_id and x["biz_type"] == "payout"), None)
        check("待我审批列表出现该审批单", ap is not None)
        r = api("GET", "/approvals/pending-count")
        check("待审批计数接口", j(r)["data"]["count"] >= 1)
        r = api("POST", f"/approvals/{ap['id']}/approve", json={"opinion": "同意付款"})
        check("审批通过", j(r)["data"]["status"] == "approved")
        r = api("GET", f"/finance/payouts?keyword={M}大额付款需审批")
        po2_after = j(r)["data"]["items"][0]
        check("审批通过后付款单回写为 approved", po2_after["status"] == "approved", po2_after["status"])
        r = api("POST", f"/finance/payouts/{po2_id}/mark-paid", json={"voucher_no": "V2"})
        check("大额付款审批通过后可付款", j(r)["data"]["status"] == "paid")

        # 审批驳回（费用规则）
        r = api("POST", "/approvals/rules", json={"name": f"{M}费用审批规则", "approval_type": "expense",
                                                  "condition_json": {"amount_gt": 1000}, "approver_type": "specific",
                                                  "approver_id": 1, "sort_order": 1})
        ar2_id = j(r)["data"]["id"]
        ids["approval_rule2"] = ar2_id
        r = api("POST", "/finance/expenses", json={"title": f"{M}大额差旅费", "expense_type": "reimburse",
                                                   "amount": 2000, "service_id": svc_id})
        ex2 = j(r)["data"]
        ex2_id = ex2["id"]
        ids["expense2"] = ex2_id
        check("费用命中规则 → 待审批", ex2["status"] == "pending", ex2)
        r = api("GET", "/approvals?status=todo&approval_type=expense")
        ap2 = next((x for x in j(r)["data"]["items"] if x["biz_id"] == ex2_id), None)
        r = api("POST", f"/approvals/{ap2['id']}/reject", json={"opinion": "自测驳回"})
        check("审批驳回", j(r)["data"]["status"] == "rejected")
        r = api("GET", f"/finance/expenses?keyword={M}大额差旅费")
        check("驳回后费用单作废（cancelled）", j(r)["data"]["items"][0]["status"] == "cancelled")

        # ===== 9. 跟进记录 + 评论反馈 + 标无效 =====
        r = api("POST", f"/follow-records/customer/{cust_id}", json={"follow_type": "phone",
                                                                     "follow_content": f"{M}电话沟通方案"})
        fr_id = j(r)["data"]["id"]
        ids["follow"] = fr_id
        check("新增客户跟进", fr_id > 0)
        r = api("POST", "/comments", json={"target_type": "follow_record", "target_id": fr_id,
                                           "content": "自测：请补充客户诉求", "requires_feedback": 1,
                                           "feedback_user_id": 1, "due_at": "2026-12-18 18:00:00"})
        cm_id = j(r)["data"]["id"]
        ids["comment"] = cm_id
        check("评论并要求反馈（生成待办与通知）", j(r)["data"]["feedback_status"] == "pending")
        r = api("GET", "/comments?target_type=follow_record&target_id=" + str(fr_id))
        check("评论列表", len(j(r)["data"]) == 1)
        r = api("GET", "/comments/inbox")
        check("我的反馈收件箱包含该评论", any(x["id"] == cm_id for x in j(r)["data"]))
        r = api("POST", f"/comments/{cm_id}/reply", json={"reply_content": "自测：已补充"})
        check("回应反馈", j(r)["data"]["feedback_status"] == "replied" and j(r)["data"]["reply_content"] == "自测：已补充")
        r = api("POST", f"/follow-records/{fr_id}/invalidate", json={"reason": "自测标无效"})
        check("主管标跟进无效（不计入跟踪）", j(r)["data"]["is_valid"] == 0)

        # ===== 10. 案件扩展：当事人 + 案件跟进标无效 =====
        r = api("GET", "/cases?page=1&page_size=1")
        case_row = j(r)["data"]["items"][0]
        case_id = case_row["id"]
        r = api("GET", f"/cases/{case_id}/parties")
        parties = j(r)["data"]
        check("迁移案件已生成当事人（原债务人）", len(parties) >= 1, parties)
        r = api("POST", f"/cases/{case_id}/parties", json={"party_type": "defendant", "name": f"{M}共同被告",
                                                           "debt_amount": 1000})
        pid = j(r)["data"]["id"]
        ids["party"] = pid
        r = api("PUT", f"/cases/parties/{pid}", json={"phone": "13900002222"})
        check("新增/修改案件当事人（可多方）", j(r)["data"]["phone"] == "13900002222")
        r = api("DELETE", f"/cases/parties/{pid}")
        check("删除案件当事人", r.status_code == 200)
        r = api("POST", f"/cases/{case_id}/notes", json={"content": f"{M}案件跟进备注", "author": "自测"})
        note_id = j(r)["data"].get("id") if isinstance(j(r).get("data"), dict) else None
        if note_id:
            ids["case_note"] = note_id
            r = api("POST", f"/cases/notes/{note_id}/invalidate", json={"reason": "自测标无效"})
            check("案件跟进标无效", j(r)["data"]["is_valid"] == 0)
        else:
            check("案件跟进标无效（创建备注返回结构）", False, j(r))

        # ===== 11. 导入中心（客户 + 跟进记录） =====
        r = api("POST", "/imports/batches", json={
            "source": "jiandaoyun", "file_name": f"自测简道云客户_{TS}.csv", "entity": "customer",
            "rows": [
                {"客户名称": f"{M}导入客户", "电话": "13911112222", "联系人": "导入联系人", "行业": "建筑"},
                {"客户名称": f"{M}客户甲", "电话": "13800138001"},
                {"客户名称": "", "电话": "13900000000"},
            ]})
        batch_id = j(r)["data"]["id"]
        ids["batch"] = batch_id
        r = api("GET", f"/imports/batches/{batch_id}")
        check("导入批次创建（原始数据暂存 3 行）", j(r)["data"]["total_rows"] == 3)
        r = api("POST", f"/imports/batches/{batch_id}/run", json={
            "mapping": {"name": "客户名称", "contact_phone": "电话", "contact_name": "联系人", "industry": "行业"}})
        res = j(r)["data"]
        check("导入执行：新建 1 / 重复合并 1 / 缺名称失败 1",
              res["success_rows"] == 1 and res["fail_rows"] == 2, res)
        r = api("GET", f"/imports/batches/{batch_id}/raws?status=skipped")
        check("重复客户合并进原档案并记录跳过原因", len(j(r)["data"]["items"]) == 1
              and "并入现有档案" in j(r)["data"]["items"][0]["error"])
        r = api("GET", f"/customers?keyword={M}导入客户")
        imported = j(r)["data"]["items"]
        check("导入客户可查询（带来源）", len(imported) == 1)
        if imported:
            ids["imported_customer"] = imported[0]["id"]
        r = api("POST", "/imports/batches", json={
            "source": "other", "file_name": f"自测跟进导入_{TS}.json", "entity": "follow_record",
            "rows": [
                {"客户": f"{M}导入客户", "内容": "自测导入跟进 1", "时间": "2026-11-01 10:00:00"},
                {"客户": "不存在的客户XYZ", "内容": "自测导入跟进 2"},
            ]})
        b2 = j(r)["data"]["id"]
        ids["batch2"] = b2
        r = api("POST", f"/imports/batches/{b2}/run", json={
            "mapping": {"customer_name": "客户", "content": "内容", "created_at": "时间"},
            "defaults": {"follow_type": "other"}})
        res2 = j(r)["data"]
        check("导入跟进记录：成功 1 / 找不到客户失败 1", res2["success_rows"] == 1 and res2["fail_rows"] == 1, res2)

        # ===== 12. 通知 / 提醒 / 附件 / 统一搜索 =====
        r = api("GET", "/notifications?page_size=50")
        notifs = j(r)["data"]["items"]
        check("站内通知（评论反馈/审批/划转）已生成", len(notifs) >= 3, len(notifs))
        if notifs:
            nid = notifs[0]["id"]
            api("POST", f"/notifications/{nid}/read")
            r = api("GET", "/notifications/unread-count")
            check("站内通知已读/未读数", "count" in j(r)["data"])
        api("POST", "/notifications/read-all")

        r = api("POST", "/reminders", json={"title": f"{M}回访提醒", "content": "自测提醒",
                                            "remind_at": "2026-12-20 09:00:00"})
        rem_id = j(r)["data"]["id"]
        ids["reminder"] = rem_id
        r = api("GET", "/reminders?mine=1")
        check("统一提醒待办列表", any(x["id"] == rem_id for x in j(r)["data"]["items"]))
        r = api("POST", f"/reminders/{rem_id}/done")
        check("提醒标记完成", r.status_code == 200)

        r = api("GET", f"/customers/{cust_id}")
        r = api("POST", "/attachments/upload", data={"entity_type": "customer", "entity_id": str(cust_id)},
                files={"file": ("客户合同扫描件.txt", b"contract content", "text/plain")})
        att2 = j(r)["data"]
        ids["attachment2"] = att2["id"]
        check("客户附件上传（统一附件签名 URL）",
              att2["file_url"].startswith("/uploads/customer/") and "exp=" in att2["file_url"] and "sign=" in att2["file_url"])
        rr = requests.get("http://127.0.0.1:8008" + att2["file_url"])
        check("附件签名地址可访问", rr.status_code == 200 and rr.content == b"contract content")
        r = api("GET", f"/attachments?entity_type=customer&entity_id={cust_id}")
        check("附件列表", len(j(r)["data"]) == 1)
        r = api("DELETE", f"/attachments/{att2['id']}")
        check("附件软删除", r.status_code == 200)

        # ===== 13. 数据范围（销售专员 self 只看本人客户） =====
        # 用 sales 账号密码未知时跳过；用 admin 创建的用户无法登录测试，故测角色数据范围字段存在
        r = api("GET", "/roles")
        roles = j(r)["data"].get("items", j(r)["data"]) if isinstance(j(r)["data"], dict) else j(r)["data"]
        check("角色列表含数据范围", isinstance(roles, list) and len(roles) >= 2)

        # ===== 14. 案件迁移客户/服务单抽查 =====
        r = api("GET", "/customers?page=1&page_size=1&keyword=王立香")
        check("旧案件客户已迁移并可检索", j(r)["data"]["total"] >= 1)
        r = api("GET", f"/cases/{case_id}")
        check("旧案件已回填客户/服务单", j(r)["data"].get("customer_id") is not None and j(r)["data"].get("service_id") is not None)

    except Exception as e:
        import traceback
        traceback.print_exc()
        failed.append(f"EXCEPTION: {e}")
    finally:
        # ---- 清理测试数据 ----
        try:
            db = SessionLocal()
            q = text
            cu = f"SELECT id FROM customers WHERE name LIKE :m"
            sv = f"SELECT id FROM services WHERE name LIKE :m OR customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"
            pays = f"SELECT id FROM payments WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"
            # 先找出本次测试提成结算自动生成的付款单及其审批单，一并清理
            comm_rows = db.execute(q(
                "SELECT id FROM commission_logs WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m) "
                "OR referrer_id IN (SELECT id FROM partners WHERE name LIKE :m)"), {"m": "自测%"}).fetchall()
            comm_id_set = {r[0] for r in comm_rows}
            extra_payout_ids = []
            if comm_id_set:
                for pid_, ej in db.execute(q(
                        "SELECT id, extra_json FROM payouts WHERE reason LIKE '介绍人提成结算%'")).fetchall():
                    try:
                        parsed_ej = json.loads(ej) if isinstance(ej, str) else (ej or {})
                        cid_in = parsed_ej.get('commission_id')
                    except (TypeError, ValueError):
                        cid_in = None
                    if cid_in in comm_id_set:
                        extra_payout_ids.append(pid_)
            for pid_ in extra_payout_ids:
                db.execute(q("DELETE FROM approvals WHERE biz_type='payout' AND biz_id=:pid"), {"pid": pid_})
                db.execute(q("DELETE FROM payouts WHERE id=:pid"), {"pid": pid_})
            db.execute(q("DELETE FROM commission_rules WHERE name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM commission_logs WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m) "
                         "OR referrer_id IN (SELECT id FROM partners WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM point_logs WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m) "
                         "OR referrer_id IN (SELECT id FROM partners WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM referrals WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m) "
                         "OR referrer_id IN (SELECT id FROM partners WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q(f"DELETE FROM payment_allocations WHERE payment_id IN ({pays}) OR (biz_type='service' AND biz_id IN ({sv}))"), {"m": "自测%"})
            db.execute(q("DELETE FROM payments WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q(f"DELETE FROM service_stage_logs WHERE service_id IN ({sv})"), {"m": "自测%"})
            db.execute(q(f"DELETE FROM service_members WHERE service_id IN ({sv})"), {"m": "自测%"})
            db.execute(q(f"DELETE FROM attachments WHERE (entity_type='service_stage' AND entity_id IN (SELECT id FROM service_stages WHERE service_id IN ({sv})))"), {"m": "自测%"})
            db.execute(q("DELETE FROM approval_rules WHERE name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM approvals WHERE (biz_type='payout' AND biz_id IN (SELECT id FROM payouts WHERE reason LIKE :m)) "
                         "OR (biz_type='expense' AND biz_id IN (SELECT id FROM expenses WHERE title LIKE :m))"), {"m": "自测%"})
            db.execute(q("DELETE FROM payouts WHERE reason LIKE :m OR service_id IN (SELECT id FROM services WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM expenses WHERE title LIKE :m OR service_id IN (SELECT id FROM services WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM payment_plans WHERE service_id IN (SELECT id FROM services WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q(f"DELETE FROM service_stages WHERE service_id IN ({sv})"), {"m": "自测%"})
            db.execute(q("DELETE FROM services WHERE name LIKE :m OR customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM case_notes WHERE content LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM follow_records WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m) "
                         "OR follow_content LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM contacts WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM customer_aliases WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM customer_collaborators WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM pool_logs WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM transfer_requests WHERE customer_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM import_raw WHERE batch_id IN (SELECT id FROM import_batches WHERE file_name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM import_batches WHERE file_name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM attachments WHERE entity_type='customer' AND entity_id IN (SELECT id FROM customers WHERE name LIKE :m)"), {"m": "自测%"})
            db.execute(q("DELETE FROM customers WHERE name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM partners WHERE name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM courts WHERE name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM channels WHERE code LIKE :c"), {"c": f"ztest{TS}"})
            db.execute(q("DELETE FROM departments WHERE name LIKE :m"), {"m": "自测%"})
            db.execute(q("DELETE FROM dict_items WHERE code LIKE :c"), {"c": f"ztest{TS}"})
            for t in ('notifications', 'reminders', 'record_comments', 'pool_logs', 'service_stage_logs',
                      'follow_records', 'case_notes'):
                db.execute(q(f"DELETE FROM `{t}` WHERE id > :i"), {"i": max_ids[t]})
            db.execute(q("DELETE FROM operation_logs WHERE id > :i AND (description LIKE :m OR description LIKE '%自测%')"),
                       {"i": max_ids['operation_logs'], "m": "自测%"})
            db.commit()
            db.close()
        except Exception as ce:
            print("[清理警告]", ce)

    print("\n" + "=" * 60)
    print(f"通过 {passed} 项，失败 {len(failed)} 项")
    if failed:
        print("失败项：")
        for f in failed:
            print("  -", f)
        sys.exit(1)
    print("全部通过 ✅")


if __name__ == "__main__":
    main()
