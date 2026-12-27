# -*- coding: utf-8 -*-
"""CRM 遗留风险加固回归自测（运行需后端 8008 已启动、MySQL 3307 已运行）。

覆盖：
1. 附件作废后签名链接立即失效（不物理删除文件）：
   上传 → 签名下载 200 → 删除附件 → 用同一个未过期签名链接再访问断言 403 →
   磁盘物理文件仍存在 → 非附件类资源（uploads 下未登记路径、前端 /static 构建产物）仍 200
2. 台账导出行数上限 EXPORT_ROW_LIMIT：
   超限返回 400 且 detail 含「超过」与当前匹配行数；未超限仍返回 200 xlsx

测试数据统一使用唯一前缀 M（不含「自测」字样，避免与并发测试的清理规则冲突），
结束后自清理业务行、附件物理文件、临时目录与本测试产生的审计日志。
"""
import io
import logging
import sys
import time
from pathlib import Path
from typing import Any, Optional

import requests
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.api.v1 import ledger as ledger_api
from app.api.v1.attachments import UPLOAD_ROOT, sign_upload_relpath
from app.core.database import SessionLocal
from app.models.user import User

logger = logging.getLogger("test_hardening")

BASE = "http://127.0.0.1:8008/api/v1"
ORIGIN = "http://127.0.0.1:8008"
BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
TS = str(int(time.time()))
M = f"ZZHarden{TS}"

results: list[tuple[str, bool]] = []
ids: dict[str, list[int]] = {"customers": [], "attachments": [], "cases": [], "services": []}
physical_files: set[Path] = set()
temp_dirs: set[Path] = set()


def check(name: str, cond: bool, extra: Any = "") -> None:
    """记录并打印一条断言结果。

    Args:
        name: 用例名称。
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


def j(resp: requests.Response) -> dict:
    """解析 JSON 响应体。

    Args:
        resp: HTTP 响应。

    Returns:
        dict: 解析后的字典。
    """
    return resp.json()


def admin_user_id() -> int:
    """查询 admin 账号的用户 ID（导出接口的进程内直调需要显式传入）。

    Returns:
        int: 用户 ID；不存在返回 0。
    """
    db = SessionLocal()
    try:
        return int(db.execute(text("SELECT id FROM users WHERE username='admin'")).scalar() or 0)
    finally:
        db.close()


def test_attachment_revoked(tok: str) -> None:
    """验证附件作废后签名链接立即失效且物理文件保留、非附件资源不被误伤。

    Args:
        tok: 管理员访问令牌。
    """
    r = api("POST", "/customers", tok, json={"name": f"{M}附件客户", "type": "enterprise"})
    check("创建附件测试客户成功", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
    cust_id = j(r)["data"]["id"]
    ids["customers"].append(cust_id)

    content = f"hardening attachment payload {TS}".encode("utf-8")
    r = api("POST", "/attachments/upload", tok,
            data={"entity_type": "customer", "entity_id": str(cust_id)},
            files={"file": (f"{M}_att.txt", content, "text/plain")})
    check("附件上传成功（200）", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
    att = j(r)["data"]
    att_id = att["id"]
    ids["attachments"].append(att_id)
    file_path = Path(att["file_path"]) if att.get("file_path") else None
    if file_path is not None:
        physical_files.add(file_path)
    signed_url = att["file_url"]

    rr = requests.get(ORIGIN + signed_url, timeout=10)
    check("删除前：同一签名链接下载 200 且内容一致",
          rr.status_code == 200 and rr.content == content, f"{rr.status_code}")

    r = api("DELETE", f"/attachments/{att_id}", tok)
    check("附件删除接口返回 200", r.status_code == 200, f"{r.status_code} {r.text[:150]}")

    # 关键断言：同一个未过期签名 URL（不重新签名）在删除后必须立即失效
    rr_after = requests.get(ORIGIN + signed_url, timeout=10)
    check("删除后：同一个未过期签名链接访问返回 403",
          rr_after.status_code == 403, f"{rr_after.status_code} {rr_after.text[:150]}")
    check("删除后：403 响应提示附件已作废",
          "作废" in rr_after.text, rr_after.text[:150])

    check("附件作废不物理删除：磁盘文件仍存在",
          file_path is not None and file_path.is_file(), file_path)

    # 放行校验：attachments 表中无记录的 uploads 路径，带合法签名仍应 200
    free_rel = f"_harden/{TS}_free.txt"
    free_file = UPLOAD_ROOT / free_rel
    free_file.parent.mkdir(parents=True, exist_ok=True)
    temp_dirs.add(free_file.parent)
    free_content = f"free non-attachment resource {TS}".encode("utf-8")
    free_file.write_bytes(free_content)
    physical_files.add(free_file)
    exp = int(time.time()) + 3600
    free_url = f"/uploads/{free_rel}?exp={exp}&sign={sign_upload_relpath(free_rel, exp)}"
    rr_free = requests.get(ORIGIN + free_url, timeout=10)
    check("attachments 表无记录的 uploads 路径带合法签名仍 200（放行逻辑未误伤）",
          rr_free.status_code == 200 and rr_free.content == free_content,
          f"{rr_free.status_code} {rr_free.text[:150]}")

    # 放行校验：前端构建产物（/static 静态挂载）不受附件状态校验影响
    static_dir = PROJECT_DIR / "frontend" / "dist" / "static"
    js_files = sorted(static_dir.glob("*.js")) if static_dir.is_dir() else []
    if js_files:
        asset = js_files[0].name
        asset_url = (f"/static/{asset}?exp={exp}"
                     f"&sign={sign_upload_relpath(f'static/{asset}', exp)}")
        rr_asset = requests.get(ORIGIN + asset_url, timeout=15)
        check("前端静态资源 /static/*.js 仍可访问（200）",
              rr_asset.status_code == 200, rr_asset.status_code)
    else:
        print("[跳过] 未找到前端构建产物，静态资源放行用例未执行")


def test_export_limit(tok: str, uid: int) -> None:
    """验证台账导出行数上限：超限 400、未超限 200 xlsx。

    Args:
        tok: 管理员访问令牌。
        uid: 管理员用户 ID（供进程内直调导出函数使用）。
    """
    for idx in (1, 2):
        r = api("POST", "/customers", tok,
                json={"name": f"{M}导出客户{idx}", "type": "enterprise", "status": "intentional"})
        cust_id = j(r)["data"]["id"]
        ids["customers"].append(cust_id)
        api("PUT", f"/customers/{cust_id}", tok, json={"status": "deal"})
        r = api("POST", f"/ledger/from-customer/{cust_id}", tok, json={})
        case_id = j(r)["data"]["id"] if r.status_code == 200 else 0
        if case_id:
            ids["cases"].append(case_id)
        r = api("PUT", f"/ledger/{case_id}", tok, json={"case_no": f"{M}EXP{idx}"})
        check(f"准备导出用例台账行{idx}（写入唯一案号）",
              case_id > 0 and r.status_code == 200, f"{r.status_code} {r.text[:150]}")

    keyword = f"{M}EXP"
    check("导出上限常量 EXPORT_ROW_LIMIT 为 20000",
          ledger_api.EXPORT_ROW_LIMIT == 20000, ledger_api.EXPORT_ROW_LIMIT)

    db = SessionLocal()
    try:
        me = db.query(User).filter(User.id == uid).first()
        expected = ledger_api._count_rows(db, me, 'all', keyword, None,
                                          'filing_submit_date', None, None)
    finally:
        db.close()
    check("准备数据行数 ≥ 2（满足超限场景）", expected >= 2, expected)

    # 未超限：正常导出仍返回 200 xlsx
    r = api("GET", "/ledger/export", tok, params={"view": "all", "keyword": keyword})
    content_type = r.headers.get("content-type", "")
    row_count = 0
    if r.status_code == 200:
        sheet = load_workbook(io.BytesIO(r.content)).active
        row_count = max(len(list(sheet.iter_rows(values_only=True))) - 1, 0)
    check("未超限：/ledger/export 仍返回 200 xlsx 且行数完整",
          r.status_code == 200 and "spreadsheetml" in content_type and row_count == expected,
          f"{r.status_code} {content_type} rows={row_count} expected={expected}")

    # 超限：进程内把上限临时调为 1（运行中的服务进程无法被外部 monkeypatch，故直调函数）
    raised: Optional[HTTPException] = None
    original_limit = ledger_api.EXPORT_ROW_LIMIT
    db = SessionLocal()
    try:
        ledger_api.EXPORT_ROW_LIMIT = 1
        try:
            ledger_api.export_ledger(
                view='all', keyword=keyword, owner=None,
                date_field='filing_submit_date', start_date=None, end_date=None,
                db=db, current_user_id=uid,
            )
        except HTTPException as exc:
            raised = exc
    finally:
        ledger_api.EXPORT_ROW_LIMIT = original_limit
        db.close()

    detail = str(getattr(raised, 'detail', '') or '')
    check("超限：返回 400 且 detail 含「超过」与当前匹配行数",
          raised is not None and getattr(raised, 'status_code', None) == 400
          and '超过' in detail and f"当前匹配 {expected} 行" in detail,
          f"{getattr(raised, 'status_code', None)} {detail}")
    check("超限：detail 提示缩小筛选范围并使用当前上限值",
          '缩小筛选范围' in detail and '超过 1 行' in detail, detail)


def cleanup() -> None:
    """清理测试业务数据、附件物理文件、临时目录与审计日志。"""
    db = None
    try:
        db = SessionLocal()
        matcher = {"m": f"{M}%"}
        db.execute(text("DELETE FROM attachments WHERE entity_type='customer' AND entity_id IN "
                        "(SELECT id FROM customers WHERE name LIKE :m)"), matcher)
        # 审计日志描述通常带业务前缀（如「办案台账修改案件」），故用包含匹配清理
        db.execute(text("DELETE FROM operation_logs WHERE description LIKE :mk"),
                   {"mk": f"%{M}%"})
        db.execute(text("DELETE FROM case_notes WHERE case_id IN "
                        "(SELECT id FROM cases WHERE customer_id IN "
                        "(SELECT id FROM customers WHERE name LIKE :m))"), matcher)
        db.execute(text("DELETE FROM cases WHERE customer_id IN "
                        "(SELECT id FROM customers WHERE name LIKE :m)"), matcher)
        db.execute(text("DELETE FROM service_stages WHERE service_id IN "
                        "(SELECT id FROM services WHERE customer_id IN "
                        "(SELECT id FROM customers WHERE name LIKE :m))"), matcher)
        db.execute(text("DELETE FROM services WHERE customer_id IN "
                        "(SELECT id FROM customers WHERE name LIKE :m)"), matcher)
        db.execute(text("DELETE FROM customers WHERE name LIKE :m"), matcher)
        db.commit()
    except SQLAlchemyError as exc:
        if db is not None:
            db.rollback()
        logger.warning("测试数据清理失败：%s", exc)
        print("cleanup warn:", exc)
    finally:
        if db is not None:
            db.close()

    for path in physical_files:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("删除物理文件失败 %s：%s", path, exc.__class__.__name__)
    for directory in temp_dirs:
        try:
            if directory.resolve() != UPLOAD_ROOT.resolve():
                directory.rmdir()  # 仅在目录为空时成功
        except OSError as exc:
            logger.warning("删除临时目录失败 %s：%s", directory, exc.__class__.__name__)


r_login = requests.post(f"{BASE}/auth/login",
                        data={"username": "admin", "password": "admin123"}, timeout=15)
tokA: str = r_login.json()["data"]["access_token"]
uid_admin = admin_user_id()
check("获取 admin 用户 ID 成功", uid_admin > 0, uid_admin)

try:
    test_attachment_revoked(tokA)
    test_export_limit(tokA, uid_admin)
except (requests.RequestException, ValueError, KeyError, SQLAlchemyError) as exc:
    import traceback
    traceback.print_exc()
    check(f"测试过程无未处理异常（{exc.__class__.__name__}: {exc}）", False, repr(exc))
finally:
    cleanup()

passed = sum(1 for _, ok_flag in results if ok_flag)
print(f"\n===== 遗留风险加固自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
