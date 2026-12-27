# -*- coding: utf-8 -*-
"""CRM 后端收尾整改回归自测（运行需后端 8008 已启动、MySQL 3307 已运行）。

覆盖：
1. 附件 HMAC 签名下载 URL：签名下载 200、未签名 401/403、篡改签名 403、篡改 exp 401/403、
   路径穿越拦截、link 带查询串校验与列表签名 URL
2. 服务进度按有效节点自动汇总：无节点保留手工 progress、新增/完成/重开/旧状态接口统一重算
3. /reports/dashboard statistics.case_ledger_received（案件台账累计回款）存在且数值正确
4. 边角模块审计日志：basedata 字典/部门增改删、审批通过与驳回、积分调整、导入批次执行日志

测试数据统一使用唯一前缀 M（不含“自测”字样，避免与并发测试清理规则冲突），结束后自清理
（含物理文件、业务行与本测试产生的 operation_logs 行）。
"""
import logging
import socket
import sys
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit

import requests
from sqlalchemy import func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.api.v1.attachments import UPLOAD_ROOT, sign_upload_relpath
from app.core.database import SessionLocal
from app.models.operation_log import OperationLog

logger = logging.getLogger("test_closure_fixes")

BASE = "http://127.0.0.1:8008/api/v1"
ORIGIN = "http://127.0.0.1:8008"
TS = str(int(time.time()))[-8:]
M = f"ZZClose{TS}"
DICT_CODE = f"zzc_{TS}"

results: list[tuple[str, bool]] = []
physical_files: set[Path] = set()
created_log_ids: set[int] = set()
ids: dict[str, list[int]] = {
    "customers": [], "attachments": [], "services": [], "departments": [],
    "dict_items": [], "partners": [], "referrals": [], "approvals": [], "batches": [],
}


def check(name: str, cond: bool, extra: Any = "") -> None:
    """记录并打印一条断言结果。

    Args:
        name: 断言名称。
        cond: 断言是否成立。
        extra: 失败时输出的附加诊断信息。
    """
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), "-", name, ("" if cond else f"| {str(extra)[:300]}"))


def api(method: str, path: str, tok: Optional[str] = None, **kw: Any) -> requests.Response:
    """携带 Bearer 令牌调用 /api/v1 接口。

    Args:
        method: HTTP 方法。
        path: 以 / 开头的接口相对路径。
        tok: 访问令牌；None 表示不携带令牌。
        **kw: 透传给 requests.request 的参数。

    Returns:
        requests.Response: 原始响应。
    """
    headers = kw.pop("headers", {})
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return requests.request(method, f"{BASE}{path}", headers=headers, timeout=30, **kw)


def j(r: requests.Response) -> dict:
    """解析 JSON 响应体。"""
    return r.json()


def raw_http_status(raw_target: str) -> int:
    """用原始 socket 发送未经客户端规范化的 HTTP GET 请求行并解析状态码。

    说明：requests/urllib3 会自动折叠 URL 中的 .. 与 %2e%2e 段，导致路径穿越测试请求
    根本到不了 /uploads 路由；原样发送请求行可真实验证服务端防穿越逻辑。

    Args:
        raw_target: 原样请求目标（如 /uploads/../../app/main.py?exp=...&sign=...）。

    Returns:
        int: HTTP 状态码。
    """
    req = f"GET {raw_target} HTTP/1.1\r\nHost: 127.0.0.1:8008\r\nConnection: close\r\n\r\n".encode("latin-1")
    with socket.create_connection(("127.0.0.1", 8008), timeout=10) as sock:
        sock.sendall(req)
        buf = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
            if b"\r\n" in buf and b"\r\n\r\n" in buf:
                break
    status_line = buf.split(b"\r\n", 1)[0].decode("latin-1")
    return int(status_line.split(" ")[1])


def replace_query_param(url: str, key: str, value: str) -> str:
    """替换 URL 中指定查询参数的值（保留其余参数）。"""
    parts = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != key]
    q.append((key, value))
    return f"{parts.path}?{urlencode(q)}"


def collect_audit_log_ids() -> None:
    """把测试断言查到的本测试日志主键记入待清理集合（双重保险）。"""
    db = SessionLocal()
    try:
        rows = db.query(OperationLog.id).filter(OperationLog.description.like(f"%{M}%")).all()
        created_log_ids.update(r[0] for r in rows)
    except SQLAlchemyError as exc:
        logger.warning("收集审计日志 ID 失败：%s", exc.__class__.__name__)
    finally:
        db.close()


r = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin123"}, timeout=15)
tokA = r.json()["data"]["access_token"]
cust_id: Optional[int] = None

try:
    # ============================ 1. 附件签名下载 ============================
    r = api("POST", "/customers", tokA, json={"name": f"{M}附件客户", "type": "enterprise"})
    cust_id = j(r)["data"]["id"]
    ids["customers"].append(cust_id)

    content = b"closure signed attachment payload 12345"
    r = api("POST", "/attachments/upload", tokA,
            data={"entity_type": "customer", "entity_id": str(cust_id)},
            files={"file": (f"{M}_test.txt", content, "text/plain")})
    check("附件上传成功（200）", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
    att = j(r)["data"]
    att_id = att["id"]
    ids["attachments"].append(att_id)
    if att.get("file_path"):
        physical_files.add(Path(att["file_path"]))

    signed_url = att["file_url"]
    check("上传响应 file_url 带 exp/sign 签名参数",
          signed_url.startswith(f"/uploads/customer/{cust_id}/") and "exp=" in signed_url and "sign=" in signed_url,
          signed_url)
    rr = requests.get(ORIGIN + signed_url, timeout=10)
    check("使用响应签名 URL 无需令牌下载 200 且内容一致",
          rr.status_code == 200 and rr.content == content, f"{rr.status_code}")
    check("签名下载响应保留 nosniff 与强制下载头",
          rr.headers.get("X-Content-Type-Options") == "nosniff" and
          "attachment" in (rr.headers.get("Content-Disposition") or ""), dict(rr.headers))

    unsigned_url = urlsplit(signed_url).path
    r_un = requests.get(ORIGIN + unsigned_url, timeout=10)
    check("去掉 query 直接请求原路径返回 401/403", r_un.status_code in (401, 403), r_un.status_code)

    raw_sign = dict(parse_qsl(urlsplit(signed_url).query)).get("sign", "")
    bad_sign = raw_sign[:-1] + ("0" if raw_sign[-1:] != "0" else "1")
    tamper_sign_url = replace_query_param(signed_url, "sign", bad_sign)
    r_ts = requests.get(ORIGIN + tamper_sign_url, timeout=10)
    check("篡改 sign 一个字符返回 403", r_ts.status_code == 403, f"{r_ts.status_code} {r_ts.text[:100]}")

    past_exp = str(int(time.time()) - 3600)
    tamper_exp_url = replace_query_param(signed_url, "exp", past_exp)
    r_te = requests.get(ORIGIN + tamper_exp_url, timeout=10)
    check("用旧 sign 篡改 exp 为过去时间返回 401/403", r_te.status_code in (401, 403), r_te.status_code)

    # 路径穿越（即便签名合法也越界拒绝；用 %2e%2e%2f 防止客户端 requests 预先折叠 ..）与不存在文件（签名合法但 404）
    evil_rel = "../../app/main.py"
    evil_exp = int(time.time()) + 3600
    evil_signed = f"/uploads/%2e%2e%2f%2e%2e%2fapp/main.py?exp={evil_exp}&sign={sign_upload_relpath(evil_rel, evil_exp)}"
    r_evil_code = raw_http_status(evil_signed)
    check("合法签名但路径越界返回 403", r_evil_code == 403, r_evil_code)
    r_evil_no_sign = raw_http_status("/uploads/../../app/main.py")
    check("未签名路径穿越请求返回 401/403", r_evil_no_sign in (401, 403), r_evil_no_sign)

    miss_rel = f"customer/{cust_id}/nonexistent_{TS}.txt"
    miss_exp = int(time.time()) + 3600
    miss_signed = f"/uploads/{miss_rel}?exp={miss_exp}&sign={sign_upload_relpath(miss_rel, miss_exp)}"
    r_miss = requests.get(ORIGIN + miss_signed, timeout=10)
    check("合法签名但文件不存在返回 404", r_miss.status_code == 404, r_miss.status_code)

    # 列表接口返回签名 URL 且幂等（先剥离旧签名再重签）
    r_list = api("GET", f"/attachments?entity_type=customer&entity_id={cust_id}", tokA)
    items = j(r_list)["data"]
    row_in_list = next((x for x in items if x["id"] == att_id), None)
    rr_list = requests.get(ORIGIN + row_in_list["file_url"], timeout=10) if row_in_list else None
    check("附件列表返回的签名 URL 可正常下载（200）",
          rr_list is not None and rr_list.status_code == 200 and rr_list.content == content,
          rr_list.status_code if rr_list is not None else "未找到附件")

    # link 传入带 ?exp=...&sign=... 的已签名 URL：按 ? 前路径校验通过，落库后返回新签名 URL
    r_link = api("POST", "/attachments/link", tokA, json={
        "entity_type": "customer", "entity_id": cust_id,
        "file_name": f"{M}_linked.txt", "file_url": signed_url, "file_size": len(content),
    })
    check("link 关联带签名查询串的地址成功（200）", r_link.status_code == 200, f"{r_link.status_code} {r_link.text[:150]}")
    if r_link.status_code == 200:
        link_att = j(r_link)["data"]
        ids["attachments"].append(link_att["id"])
        rr_link = requests.get(ORIGIN + link_att["file_url"], timeout=10)
        check("link 返回的新签名 URL 下载 200 且内容一致",
              rr_link.status_code == 200 and rr_link.content == content, rr_link.status_code)

    r_bad_link = api("POST", "/attachments/link", tokA, json={
        "entity_type": "customer", "entity_id": cust_id, "file_name": "evil.txt",
        "file_url": f"/uploads/../outside_{TS}.txt?exp={evil_exp}&sign=abc",
    })
    check("link 路径含 .. 穿越段被拒（400）", r_bad_link.status_code == 400, r_bad_link.status_code)

    # 客户 360 概览中的附件地址同样返回签名 URL
    r_360 = api("GET", f"/customers/{cust_id}/overview", tokA)
    att360 = (j(r_360)["data"].get("attachments") or []) if r_360.status_code == 200 else []
    check("客户 360 概览附件返回签名 URL",
          r_360.status_code == 200 and bool(att360) and all("sign=" in (x.get("file_url") or "") for x in att360),
          f"{r_360.status_code} {r_360.text[:200]}")

    # ============================ 2. 服务进度按节点汇总 ============================
    r = api("POST", "/services", tokA,
            json={"name": f"{M}进度服务", "type": "legal", "customer_id": cust_id, "cost": 1000})
    check("创建无模板服务单成功", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
    svc_id = j(r)["data"]["id"]
    ids["services"].append(svc_id)

    # 无节点时保留手工 progress，不强制归零
    api("PUT", f"/services/{svc_id}", tokA, json={"progress": 35})
    r_det = api("GET", f"/services/{svc_id}", tokA)
    check("无节点时手工 progress 保留（35）", j(r_det)["data"]["progress"] == 35, j(r_det)["data"]["progress"])

    st_ids = []
    for idx in (1, 2):
        rs = api("POST", f"/services/{svc_id}/stages", tokA, json={"name": f"{M}节点{idx}"})
        check(f"新增服务节点{idx}成功", rs.status_code == 200, rs.text[:150])
        st_ids.append(j(rs)["data"]["id"])

    r_det = api("GET", f"/services/{svc_id}", tokA)
    check("新增 2 个待办节点后进度按节点重算为 0 且节点数为 2",
          j(r_det)["data"]["progress"] == 0 and len(j(r_det)["data"]["stages"]) == 2, j(r_det)["data"]["progress"])

    rc1 = api("POST", f"/services/{svc_id}/stages/{st_ids[0]}/complete", tokA, json={"content": f"{M}完成1"})
    check("完成第 1 个节点成功", rc1.status_code == 200, rc1.text[:150])
    p_after_c1 = j(api("GET", f"/services/{svc_id}", tokA))["data"]["progress"]
    check("2 节点完成 1 个后服务详情 progress=50", p_after_c1 == 50, p_after_c1)

    api("POST", f"/services/{svc_id}/stages/{st_ids[0]}/reopen", tokA, json={"content": f"{M}重开1"})
    p_after_r1 = j(api("GET", f"/services/{svc_id}", tokA))["data"]["progress"]
    check("重开该节点后 progress 回落为 0", p_after_r1 == 0, p_after_r1)

    # 旧 PUT 状态接口与新 complete 混用也走统一进度重算
    api("PUT", f"/services/{svc_id}/stages/{st_ids[1]}", tokA, json={"status": "completed"})
    api("POST", f"/services/{svc_id}/stages/{st_ids[0]}/complete", tokA, json={"content": f"{M}完成1"})
    p_all_done = j(api("GET", f"/services/{svc_id}", tokA))["data"]["progress"]
    check("两个节点均完成后 progress=100", p_all_done == 100, p_all_done)

    # 已全完成服务单新增节点后进度立即按新分母重算
    rs3 = api("POST", f"/services/{svc_id}/stages", tokA, json={"name": f"{M}节点3"})
    st3_id = j(rs3)["data"]["id"] if rs3.status_code == 200 else None
    p_after_add3 = j(api("GET", f"/services/{svc_id}", tokA))["data"]["progress"]
    check("已完成 2 节点服务新增第 3 个待办节点后 progress=int(200/3)=66",
          st3_id is not None and p_after_add3 == 66, p_after_add3)

    # ============================ 3. 案件台账累计回款 ============================
    r_dash = api("GET", "/reports/dashboard", tokA)
    stats = j(r_dash).get("data", {}).get("statistics", {})
    clr_val = stats.get("case_ledger_received")
    check("/reports/dashboard statistics 含数值型 case_ledger_received 且 >= 0",
          "case_ledger_received" in stats and isinstance(clr_val, (int, float))
          and not isinstance(clr_val, bool) and clr_val >= 0, clr_val)

    # 与数据库 Case.repaid_amount 汇总核对（若并发写入导致瞬时差，重试一次）
    from app.models.case import Case
    for _attempt in range(2):
        db = SessionLocal()
        try:
            expected_sum = float(db.query(func.coalesce(func.sum(Case.repaid_amount), 0))
                                 .filter(Case.is_deleted == 0).scalar() or 0)
        finally:
            db.close()
        r_now = api("GET", "/reports/dashboard", tokA)
        got_now = j(r_now)["data"]["statistics"]["case_ledger_received"]
        if abs(float(got_now) - expected_sum) < 0.01:
            break
        time.sleep(0.5)
    check("case_ledger_received 等于未删除 Case.repaid_amount 全量汇总（admin）",
          abs(float(got_now) - expected_sum) < 0.01, f"got={got_now}, expected={expected_sum}")

    # ============================ 4. 审计日志补齐 ============================
    # 4.1 basedata 字典项与部门增/改/删
    rd = api("POST", "/basedata/dict-items", tokA,
             json={"dict_type": "zz_close_test", "code": DICT_CODE, "label": f"{M}字典", "sort_order": 1})
    dict_id = j(rd)["data"]["id"]
    ids["dict_items"].append(dict_id)
    api("PUT", f"/basedata/dict-items/{dict_id}", tokA, json={"label": f"{M}字典改", "remark": f"{M}改备注"})

    rdep = api("POST", "/basedata/departments", tokA,
               json={"name": f"{M}部门", "code": DICT_CODE, "sort_order": 98})
    dept_id = j(rdep)["data"]["id"]
    ids["departments"].append(dept_id)
    api("PUT", f"/basedata/departments/{dept_id}", tokA, json={"remark": f"{M}部门备注"})

    r_api_logs = api("GET", "/operation-logs", tokA,
                     params={"module": "basedata", "keyword": f"{M}字典", "page_size": 50})
    api_log_items = j(r_api_logs).get("data", {}).get("items", [])
    check("通过 /operation-logs 可查询到字典项新增/修改审计记录",
          any(x["operation_type"] == "CREATE" for x in api_log_items) and
          any(x["operation_type"] == "UPDATE" and "→" in x["description"] for x in api_log_items),
          r_api_logs.text[:200])

    api("DELETE", f"/basedata/dict-items/{dict_id}", tokA)
    api("DELETE", f"/basedata/departments/{dept_id}", tokA)

    db = SessionLocal()
    try:
        bd_logs = db.query(OperationLog).filter(
            OperationLog.module == "basedata", OperationLog.description.like(f"%{M}%")
        ).all()
        created_log_ids.update(x.id for x in bd_logs)
        ops_seen = {(x.operation_type, ("字典项" in x.description), ("部门" in x.description)) for x in bd_logs}
        has_dict_all = all(any(op == o and is_dict for op, is_dict, _ in ops_seen) for o in ("CREATE", "UPDATE", "DELETE"))
        has_dept_all = all(any(op == o and is_dept for op, _, is_dept in ops_seen) for o in ("CREATE", "UPDATE", "DELETE"))
        check("字典项与部门增改删均产生 basedata 审计日志（含变更 diff）",
              has_dict_all and has_dept_all and all("变更明细" in x.description or x.operation_type != "UPDATE" for x in bd_logs),
              [(x.operation_type, x.description[:60]) for x in bd_logs])
    finally:
        db.close()

    # 4.2 审批发起、通过与驳回审计
    ap_ids = []
    r_ap1 = api("POST", "/approvals", tokA,
                json={"title": f"{M}审批A", "approval_type": "expense", "auto_approve": False})
    ap1 = j(r_ap1)["data"]
    ids["approvals"].append(ap1["id"])
    ap_ids.append(ap1["id"])
    r_app = api("POST", f"/approvals/{ap1['id']}/approve", tokA, json={"opinion": f"{M}同意付款"})
    check("审批通过接口正常", r_app.status_code == 200 and j(r_app)["data"]["status"] == "approved", r_app.text[:150])

    r_ap2 = api("POST", "/approvals", tokA,
                json={"title": f"{M}审批B", "approval_type": "expense", "auto_approve": False})
    ap2 = j(r_ap2)["data"]
    ids["approvals"].append(ap2["id"])
    ap_ids.append(ap2["id"])
    r_rej = api("POST", f"/approvals/{ap2['id']}/reject", tokA, json={"opinion": f"{M}驳回原因"})
    check("审批驳回接口正常", r_rej.status_code == 200 and j(r_rej)["data"]["status"] == "rejected", r_rej.text[:150])

    db = SessionLocal()
    try:
        ap_logs = db.query(OperationLog).filter(
            OperationLog.module == "approvals", OperationLog.description.like(f"%{M}%")
        ).all()
        created_log_ids.update(x.id for x in ap_logs)
        descs = [x.description for x in ap_logs]
        has_approve_log = any("pending → approved" in d and f"{M}同意付款" in d for d in descs)
        has_reject_log = any("pending → rejected" in d and f"{M}驳回原因" in d for d in descs)
        has_create_log = any("发起审批" in d for d in descs)
        check("审批发起、通过（pending→approved+意见）、驳回（pending→rejected+意见）均有审计日志",
              has_approve_log and has_reject_log and has_create_log, descs)
    finally:
        db.close()

    # 4.3 介绍关系与手工调整积分审计
    r_pt = api("POST", "/basedata/partners", tokA,
               json={"name": f"{M}合作方", "partner_types": ["introducer"]})
    partner_id = j(r_pt)["data"]["id"]
    ids["partners"].append(partner_id)

    r_adj = api("POST", "/referrals/points/adjust", tokA,
                json={"referrer_type": "partner", "referrer_id": partner_id, "points": 5, "remark": f"{M}加分原因"})
    check("手工调整积分接口正常", r_adj.status_code == 200 and j(r_adj)["data"]["total"] == 5, r_adj.text[:150])

    r_ref = api("POST", "/referrals", tokA,
                json={"customer_id": cust_id, "referrer_type": "partner", "referrer_id": partner_id, "share_ratio": 100})
    ref_id = j(r_ref)["data"]["id"]
    ids["referrals"].append(ref_id)
    api("DELETE", f"/referrals/{ref_id}", tokA)

    db = SessionLocal()
    try:
        rf_logs = db.query(OperationLog).filter(
            OperationLog.module == "referrals", OperationLog.description.like(f"%{M}%")
        ).all()
        created_log_ids.update(x.id for x in rf_logs)
        descs = [x.description for x in rf_logs]
        check("手工积分（0→5 及原因）、介绍关系创建与删除均有审计日志",
              any("积分总额" in d and "5" in d and f"{M}加分原因" in d for d in descs) and
              any("登记介绍关系" in d for d in descs) and any("删除介绍关系" in d for d in descs), descs)
    finally:
        db.close()

    # 4.4 导入批次执行审计（不重复记录同一动作，信息含批次ID/文件名/条数/状态前后）
    imp_cust_name = f"{M}导入客户"
    r_ib = api("POST", "/imports/batches", tokA, json={
        "entity": "customer", "file_name": f"{M}_import.csv", "source": "other",
        "rows": [{"客户名称": imp_cust_name}, {"客户名称": ""}],
    })
    batch_id = j(r_ib)["data"]["id"]
    ids["batches"].append(batch_id)
    r_run = api("POST", f"/imports/batches/{batch_id}/run", tokA, json={"mapping": {"name": "客户名称"}})
    check("导入批次执行完成", r_run.status_code == 200 and j(r_run)["data"]["status"] == "done", r_run.text[:150])

    db = SessionLocal()
    try:
        imp_logs = db.query(OperationLog).filter(
            OperationLog.module == "导入中心",
            OperationLog.description.contains(f"批次ID {batch_id}"),
        ).all()
        created_log_ids.update(x.id for x in imp_logs)
        check("导入批次执行日志唯一且包含批次ID、文件名、状态前后与成功/失败条数",
              len(imp_logs) == 1 and f"{M}_import.csv" in imp_logs[0].description and
              "pending → done" in imp_logs[0].description and "成功" in imp_logs[0].description and
              "失败" in imp_logs[0].description,
              [x.description for x in imp_logs])
    finally:
        db.close()

    collect_audit_log_ids()
except (requests.RequestException, ValueError, KeyError, SQLAlchemyError) as exc:
    import traceback
    traceback.print_exc()
    check(f"测试过程无未处理异常（{exc.__class__.__name__}: {exc}）", False, repr(exc))
finally:
    # ---------- 测试数据自清理（仅删除本测试 ID 或带 M 标识的行） ----------
    def in_sql(col: str, values: list[int]) -> str:
        """把整数 ID 列表渲染为安全的 SQL IN 片段（非空，元素强制 int）。"""
        ints = [str(int(x)) for x in values] or ["-1"]
        return f"{col} IN ({', '.join(ints)})"

    db: Optional[Session] = None
    try:
        collect_audit_log_ids()
        db = SessionLocal()
        # 先把本测试上传但仍在 DB 的附件行查出来，保证物理文件全部清理
        cust_ids = list(ids["customers"])
        svc_ids = list(ids["services"])
        att_ids = list(ids["attachments"])
        ap_ids = list(ids["approvals"])
        partner_ids = list(ids["partners"])
        ref_ids = list(ids["referrals"])
        batch_ids = list(ids["batches"])

        att_rows = db.execute(
            text(f"SELECT id, file_path FROM attachments WHERE (entity_type='customer' AND {in_sql('entity_id', cust_ids)}) "
                 f"OR {in_sql('id', att_ids)}")
        ).fetchall()
        for aid_, fpath in att_rows:
            if aid_ not in att_ids:
                att_ids.append(aid_)
            if fpath and str(fpath).replace("\\", "/").startswith(str(UPLOAD_ROOT).replace("\\", "/")):
                physical_files.add(Path(str(fpath)))

        # 导入批次新建的客户也找出来一并清理
        imp_cids = [int(r[0]) for r in db.execute(
            text(f"SELECT DISTINCT target_id FROM import_raw WHERE {in_sql('batch_id', batch_ids)} "
                 "AND target_table='customers' AND target_id IS NOT NULL")
        ).fetchall()]
        for icid in imp_cids:
            if icid not in cust_ids:
                cust_ids.append(icid)

        # 清理本测试产生的 operation_logs 行（按精确 ID 集合 + 唯一前缀 M 双重匹配）
        all_log_ids = sorted(created_log_ids)
        for i in range(0, len(all_log_ids), 500):
            db.execute(text(f"DELETE FROM operation_logs WHERE {in_sql('id', all_log_ids[i:i + 500])}"))
        db.execute(text("DELETE FROM operation_logs WHERE description LIKE :mk"), {"mk": f"%{M}%"})

        # 通知、审批、积分流水、介绍关系
        db.execute(text(f"DELETE FROM notifications WHERE (biz_type='approval' AND {in_sql('biz_id', ap_ids)}) "
                        "OR title LIKE :mk OR content LIKE :mk"),
                   {"mk": f"%{M}%"})
        db.execute(text(f"DELETE FROM approvals WHERE {in_sql('id', ap_ids)}"))
        db.execute(text(f"DELETE FROM point_logs WHERE (referrer_type='partner' AND {in_sql('referrer_id', partner_ids)}) "
                        "OR remark LIKE :mk"), {"mk": f"%{M}%"})
        db.execute(text(f"DELETE FROM referrals WHERE {in_sql('id', ref_ids)} OR {in_sql('customer_id', cust_ids)} "
                        f"OR {in_sql('referrer_id', partner_ids)}"))
        # 同时清理本测试可能触发但未挂载到业务对象的孤立通知/积分流水
        db.execute(text("DELETE FROM point_logs WHERE remark LIKE :mk"), {"mk": f"%{M}%"})
        db.execute(text("DELETE FROM referrals WHERE remark LIKE :mk"), {"mk": f"%{M}%"})

        # 附件、导入批次、服务节点/日志/服务单
        db.execute(text(f"DELETE FROM attachments WHERE (entity_type='customer' AND {in_sql('entity_id', cust_ids)}) "
                        f"OR {in_sql('id', att_ids)}"))
        db.execute(text(f"DELETE FROM import_raw WHERE {in_sql('batch_id', batch_ids)}"))
        db.execute(text(f"DELETE FROM import_batches WHERE {in_sql('id', batch_ids)}"))
        db.execute(text(f"DELETE FROM service_stage_logs WHERE {in_sql('service_id', svc_ids)}"))
        db.execute(text(f"DELETE FROM service_stages WHERE {in_sql('service_id', svc_ids)}"))
        db.execute(text(f"DELETE FROM services WHERE {in_sql('id', svc_ids)}"))

        # 客户附属数据与客户
        for tbl in ("pool_logs", "customer_aliases", "customer_collaborators", "follow_records", "contacts"):
            db.execute(text(f"DELETE FROM `{tbl}` WHERE {in_sql('customer_id', cust_ids)}"))
        db.execute(text(f"DELETE FROM customers WHERE {in_sql('id', cust_ids)} OR name LIKE :mk"), {"mk": f"{M}%"})

        # 基础数据测试行（硬删清理软删残留）
        db.execute(text(f"DELETE FROM partners WHERE {in_sql('id', partner_ids)} OR name LIKE :mk"), {"mk": f"{M}%"})
        db.execute(text("DELETE FROM departments WHERE name LIKE :mk"), {"mk": f"{M}%"})
        db.execute(text("DELETE FROM dict_items WHERE code=:dc OR label LIKE :mk"),
                   {"dc": DICT_CODE, "mk": f"{M}%"})

        db.commit()
    except SQLAlchemyError as exc:
        if db is not None:
            db.rollback()
        logger.warning("数据库清理出现异常：%s", exc)
        print("cleanup warn:", exc)
    finally:
        if db is not None:
            db.close()

    # 删除物理文件并尝试移除空的客户上传子目录
    for p in physical_files:
        try:
            p.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("删除物理文件失败 %s：%s", p, exc.__class__.__name__)
    cleaned_dirs: set[Path] = set()
    for p in list(physical_files):
        parent = p.parent
        if parent in cleaned_dirs:
            continue
        cleaned_dirs.add(parent)
        try:
            if parent.resolve() != UPLOAD_ROOT.resolve() and UPLOAD_ROOT.resolve() in parent.resolve().parents:
                parent.rmdir()  # 仅在目录为空时成功
        except OSError:
            pass

passed = sum(1 for _, ok_flag in results if ok_flag)
print(f"\n===== 收尾整改自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
