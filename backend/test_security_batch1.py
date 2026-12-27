# -*- coding: utf-8 -*-
"""第一批安全修复回归自测（运行需后端 8008 已启动、MySQL 3307 已运行）。

覆盖：
1. JWT 密钥：非默认占位值、已持久化
2. 令牌类型隔离：refresh 不能当 access 用；refresh 单次轮换；登出吊销
3. 登录限流：连续失败 5 次锁定 15 分钟
4. 密码策略：至少 8 位且含字母和数字；新密码不能与旧密码相同
5. 用户/角色管理防提权：非超管不得创建/操作超管、不得授予超出自身的权限与数据范围
6. 禁用用户：已有令牌立即失效（403）
7. 附件：模块权限点、危险后缀拦截、超限 413、静态响应头、link 地址校验
"""
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal

BASE = "http://127.0.0.1:8008/api/v1"
TS = str(int(time.time()))
M = f"ZZSec{TS}"
results = []
created_files = []


def check(name: str, cond: bool, extra: str = "") -> None:
    """记录并打印一条断言结果。

    Args:
        name: 用例名称。
        cond: 断言结果。
        extra: 失败时附加信息。
    """
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), "-", name, ("" if cond else f"| {extra}"))


def login_raw(username: str, password: str) -> requests.Response:
    """调用登录接口并返回原始响应。"""
    return requests.post(f"{BASE}/auth/login", data={"username": username, "password": password}, timeout=15)


def login(username: str, password: str) -> dict:
    """登录并返回 data（含 access_token / refresh_token）。"""
    r = login_raw(username, password)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def api(method: str, path: str, tok: str = None, **kw) -> requests.Response:
    """携带 Bearer 令牌调用业务接口。"""
    headers = kw.pop("headers", {})
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return requests.request(method, f"{BASE}{path}", headers=headers, timeout=20, **kw)


def j(r: requests.Response) -> dict:
    """解析 JSON 响应。"""
    return r.json()


tok_admin_data = login("admin", "admin123")
tokA = tok_admin_data["access_token"]
admin_id = j(api("GET", "/auth/me", tokA))["data"]["id"]
ids = {"users": [], "roles": [], "customers": []}

try:
    # ===== 1. JWT 密钥 =====
    secret_file = Path(__file__).resolve().parent / "_runtime" / ".jwt_secret"
    check("SECRET_KEY 非示例占位值且长度>=32",
          len(settings.SECRET_KEY) >= 32 and "change" not in settings.SECRET_KEY.lower())
    check("SECRET_KEY 已持久化到 _runtime/.jwt_secret",
          secret_file.exists() and secret_file.read_text(encoding="utf-8").strip() == settings.SECRET_KEY)

    # ===== 2. 准备测试角色/用户 =====
    r = api("POST", "/roles", tokA, json={"name": f"{M}只读客户", "data_scope": "self"})
    role_read = j(r)["data"]["id"]
    ids["roles"].append(role_read)
    api("PUT", f"/roles/{role_read}/permissions", tokA, json={"permissions": ["customer:view"], "data_scope": "self"})

    r = api("POST", "/roles", tokA, json={"name": f"{M}全能角色", "data_scope": "all"})
    role_all = j(r)["data"]["id"]
    ids["roles"].append(role_all)
    api("PUT", f"/roles/{role_all}/permissions", tokA, json={"permissions": ["*"], "data_scope": "all"})

    r = api("POST", "/roles", tokA, json={"name": f"{M}受限管理员", "data_scope": "self"})
    role_mgr = j(r)["data"]["id"]
    ids["roles"].append(role_mgr)
    api("PUT", f"/roles/{role_mgr}/permissions", tokA, json={
        "permissions": ["customer:view", "customer:write", "system_user:view", "system_user:write",
                        "system_role:view", "system_role:write"],
        "data_scope": "self",
    })

    def create_user(suffix: str, password: str, role_ids: list) -> int:
        """创建测试用户并返回用户 ID。"""
        uname = f"{M}{suffix}"
        rr = api("POST", "/users", tokA, json={
            "username": uname, "password": password, "email": f"{uname}@test.com",
            "real_name": f"{M}{suffix}", "role_ids": role_ids, "status": 1, "is_superuser": 0,
        })
        assert rr.status_code == 200, rr.text
        uid = j(rr)["data"]["id"]
        ids["users"].append(uid)
        return uid

    uname_ro = f"{M}ro"
    create_user("ro", "Read1234", [role_read])
    uname_mgr = f"{M}mgr"
    create_user("mgr", "Mgrs1234", [role_mgr])

    # ===== 3. 令牌类型隔离 / 刷新轮换 / 登出吊销 =====
    ro_tokens = login(uname_ro, "Read1234")
    r = api("GET", "/customers", ro_tokens["refresh_token"])
    check("refresh 令牌当访问令牌使用被拒（401）", r.status_code == 401, f"{r.status_code} {r.text[:100]}")
    r = api("POST", "/auth/refresh", json={"refresh_token": ro_tokens["access_token"]})
    check("access 令牌不能用于刷新（401）", r.status_code == 401, f"{r.status_code} {r.text[:100]}")
    r = api("POST", "/auth/refresh", json={"refresh_token": ro_tokens["refresh_token"]})
    check("refresh 令牌可正常刷新", r.status_code == 200, r.text[:150])
    new_tokens = j(r)["data"]
    check("刷新后新 access 可用", api("GET", "/customers", new_tokens["access_token"]).status_code == 200)
    r = api("POST", "/auth/refresh", json={"refresh_token": ro_tokens["refresh_token"]})
    check("旧 refresh 令牌刷新后立即失效（401）", r.status_code == 401, f"{r.status_code} {r.text[:100]}")

    # 登出吊销
    logout_tokens = login(uname_ro, "Read1234")
    r = api("POST", "/auth/logout", logout_tokens["access_token"],
            json={"refresh_token": logout_tokens["refresh_token"]})
    check("登出接口成功", r.status_code == 200, r.text[:120])
    check("登出后 access 令牌失效（401）", api("GET", "/customers", logout_tokens["access_token"]).status_code == 401)
    r = api("POST", "/auth/refresh", json={"refresh_token": logout_tokens["refresh_token"]})
    check("登出后 refresh 令牌失效（401）", r.status_code == 401, f"{r.status_code} {r.text[:100]}")

    # ===== 4. 登录限流 =====
    uname_lock = f"{M}lock"
    create_user("lock", "Lock1234", [role_read])
    statuses = [login_raw(uname_lock, "Wrong1234").status_code for _ in range(5)]
    check("连续 5 次密码错误均返回 401", statuses == [401] * 5, statuses)
    r = login_raw(uname_lock, "Lock1234")
    check("达到阈值后正确密码也被锁定（429）", r.status_code == 429, f"{r.status_code} {r.text[:100]}")

    # ===== 5. 密码策略 =====
    r = api("POST", "/users", tokA, json={
        "username": f"{M}weak1", "password": "abc123", "email": f"{M}weak1@test.com",
        "real_name": "弱密码", "role_ids": [role_read], "status": 1, "is_superuser": 0,
    })
    check("创建用户：密码不足 8 位被拒（422）", r.status_code == 422, f"{r.status_code} {r.text[:120]}")
    r = api("POST", "/users", tokA, json={
        "username": f"{M}weak2", "password": "abcdefgh", "email": f"{M}weak2@test.com",
        "real_name": "无数字", "role_ids": [role_read], "status": 1, "is_superuser": 0,
    })
    check("创建用户：密码无数字被拒（422）", r.status_code == 422, f"{r.status_code} {r.text[:120]}")

    uname_pwd = f"{M}pwd"
    create_user("pwd", "PwdA1234", [role_read])
    pwd_tok = login(uname_pwd, "PwdA1234")["access_token"]
    r = api("PUT", "/auth/password", pwd_tok, json={"old_password": "PwdA1234", "new_password": "abcdefgh"})
    check("改密：新密码无数字被拒（422）", r.status_code == 422, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", "/auth/password", pwd_tok, json={"old_password": "PwdA1234", "new_password": "PwdA1234"})
    check("改密：新旧密码相同被拒（400）", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", "/auth/password", pwd_tok, json={"old_password": "PwdA1234", "new_password": "PwdB5678"})
    check("改密：合规新密码修改成功", r.status_code == 200, r.text[:120])
    check("改密后新密码可登录", login_raw(uname_pwd, "PwdB5678").status_code == 200)
    check("改密后旧密码不可登录", login_raw(uname_pwd, "PwdA1234").status_code == 401)

    # ===== 6. 防提权（受限管理员） =====
    mgr_tok = login(uname_mgr, "Mgrs1234")["access_token"]
    r = api("POST", "/users", mgr_tok, json={
        "username": f"{M}evil1", "password": "Evil1234", "email": f"{M}evil1@test.com",
        "real_name": "越权超管", "status": 1, "is_superuser": 1,
    })
    check("非超管创建超管账号被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", f"/users/{admin_id}/reset-password", mgr_tok, json={"new_password": "Hack1234"})
    check("非超管重置超管密码被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", f"/users/{admin_id}/status", mgr_tok, json={"status": 0})
    check("非超管禁用超管被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("DELETE", f"/users/{admin_id}", mgr_tok)
    check("非超管删除超管被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", f"/users/{admin_id}", mgr_tok, json={"real_name": "被篡改"})
    check("非超管修改超管资料被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("POST", "/users", mgr_tok, json={
        "username": f"{M}evil2", "password": "Evil1234", "email": f"{M}evil2@test.com",
        "real_name": "越权角色", "role_ids": [role_all], "status": 1, "is_superuser": 0,
    })
    check("非超管分配权限超出自身的角色被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", f"/roles/{role_mgr}/permissions", mgr_tok, json={"permissions": ["*"]})
    check("非超管授予通配权限点被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", f"/roles/{role_mgr}/permissions", mgr_tok, json={
        "permissions": ["customer:view", "system_user:view"], "data_scope": "all"})
    check("非超管授予超出自身的数据范围被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("POST", "/roles", mgr_tok, json={"name": f"{M}越权角色", "data_scope": "all"})
    check("非超管创建 all 数据范围角色被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("PUT", f"/roles/{role_mgr}/permissions", mgr_tok, json={
        "permissions": ["customer:view", "system_user:view"], "data_scope": "self"})
    check("非超管在自身范围内调整角色权限允许（200）", r.status_code == 200, r.text[:120])

    # ===== 7. 禁用用户立即失效 =====
    uname_dis = f"{M}dis"
    dis_uid = create_user("dis", "DisA1234", [role_read])
    dis_tok = login(uname_dis, "DisA1234")["access_token"]
    check("禁用前该用户可访问客户列表", api("GET", "/customers", dis_tok).status_code == 200)
    r = api("PUT", f"/users/{dis_uid}/status", tokA, json={"status": 0})
    check("管理员禁用用户成功", r.status_code == 200, r.text[:120])
    check("禁用后旧令牌访问业务接口被拒（403）", api("GET", "/customers", dis_tok).status_code == 403)
    check("禁用后旧令牌访问 /auth/me 被拒（403）", api("GET", "/auth/me", dis_tok).status_code == 403)

    # ===== 8. 附件权限与上传安全 =====
    r = api("POST", "/customers", tokA, json={"name": f"{M}附件客户", "type": "enterprise"})
    cust_id = j(r)["data"]["id"]
    ids["customers"].append(cust_id)

    r = api("POST", "/attachments/upload", tokA,
            data={"entity_type": "customer", "entity_id": str(cust_id)},
            files={"file": ("说明材料.txt", b"hello batch1", "text/plain")})
    check("管理员上传 .txt 附件成功", r.status_code == 200, r.text[:150])
    att = j(r)["data"]
    created_files.append(att.get("file_url") or "")
    rr = requests.get("http://127.0.0.1:8008" + att["file_url"], timeout=10)
    check("附件签名地址可访问", rr.status_code == 200 and rr.content == b"hello batch1", rr.status_code)
    check("附件签名响应带 nosniff", rr.headers.get("X-Content-Type-Options") == "nosniff", dict(rr.headers))
    check("非图片/PDF 附件强制下载", "attachment" in (rr.headers.get("Content-Disposition") or ""), dict(rr.headers))

    # 未签名直接请求同一物理路径必须被拒绝（401/403），篡改签名返回 403
    unsigned_path = urlsplit(att["file_url"]).path
    rr_no_sign = requests.get("http://127.0.0.1:8008" + unsigned_path, timeout=10)
    check("不带签名直接请求附件被拒（401/403）", rr_no_sign.status_code in (401, 403), rr_no_sign.status_code)
    tampered_url = att["file_url"].replace("sign=", "sign=0", 1)
    rr_bad_sign = requests.get("http://127.0.0.1:8008" + tampered_url, timeout=10)
    check("篡改附件签名被拒（403）", rr_bad_sign.status_code == 403, f"{rr_bad_sign.status_code} {rr_bad_sign.text[:100]}")

    # 列表接口同样返回可用的签名 URL
    r_list = api("GET", f"/attachments?entity_type=customer&entity_id={cust_id}", tokA)
    list_items = j(r_list).get("data") or []
    list_match = next((x for x in list_items if x["id"] == att["id"]), None)
    rr_list = requests.get("http://127.0.0.1:8008" + (list_match or {}).get("file_url", ""), timeout=10) if list_match else None
    check("附件列表返回签名 URL 可正常下载",
          rr_list is not None and rr_list.status_code == 200 and rr_list.content == b"hello batch1",
          rr_list.status_code if rr_list is not None else r_list.text[:120])

    r = api("POST", "/attachments/upload", tokA,
            data={"entity_type": "customer", "entity_id": str(cust_id)},
            files={"file": ("xss.html", b"<script>alert(1)</script>", "text/html")})
    check("上传 .html 附件被拒（400）", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
    r = api("POST", "/attachments/upload", tokA,
            data={"entity_type": "customer", "entity_id": str(cust_id)},
            files={"file": ("x.svg", b"<svg onload=alert(1)>", "image/svg+xml")})
    check("上传 .svg 附件被拒（400）", r.status_code == 400, f"{r.status_code} {r.text[:120]}")

    r = api("POST", "/attachments/upload", ro_tokens["access_token"],
            data={"entity_type": "customer", "entity_id": str(cust_id)},
            files={"file": ("a.txt", b"readonly user", "text/plain")})
    check("无 customer:write 的用户上传附件被拒（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
    r = api("GET", f"/attachments?entity_type=customer&entity_id={cust_id}", ro_tokens["access_token"])
    check("只读用户查询他人客户附件被数据范围拦截（403）", r.status_code == 403, f"{r.status_code} {r.text[:120]}")

    r = api("POST", "/attachments/link", tokA, json={
        "entity_type": "customer", "entity_id": cust_id, "file_name": "x.txt",
        "file_url": "javascript:alert(1)"})
    check("link 伪造外链地址被拒（400）", r.status_code == 400, f"{r.status_code} {r.text[:120]}")

    # 超限上传：用 TestClient 临时调小 MAX_FILE_SIZE 验证 413（与运行中服务共用密钥与数据库）
    try:
        from fastapi.testclient import TestClient
        from app.main import app as fastapi_app

        old_limit = settings.MAX_FILE_SIZE
        settings.MAX_FILE_SIZE = 16
        try:
            with TestClient(fastapi_app) as client:
                resp = client.post(
                    "/api/v1/attachments/upload",
                    headers={"Authorization": f"Bearer {tokA}"},
                    data={"entity_type": "customer", "entity_id": str(cust_id)},
                    files={"file": ("big.txt", b"x" * 100, "text/plain")},
                )
            check("超过大小限制的上传被拒（413）", resp.status_code == 413, f"{resp.status_code} {resp.text[:120]}")
        finally:
            settings.MAX_FILE_SIZE = old_limit
    except Exception as exc:  # 仅测试辅助逻辑，失败记录为不通过
        check("超过大小限制的上传被拒（413）", False, repr(exc))

finally:
    for cid in ids["customers"]:
        try:
            api("DELETE", f"/customers/{cid}", tokA)
        except Exception:
            pass
    for rel in created_files:
        if rel:
            try:
                # 签名 URL 带 ?exp=...&sign=... 查询串，清理物理文件前需去掉查询串
                clean_rel = urlsplit(rel).path
                (Path(__file__).resolve().parent / "_runtime" / "uploads" /
                 Path(clean_rel.replace("/uploads/", "", 1))).unlink(missing_ok=True)
            except OSError:
                pass
    db = SessionLocal()
    try:
        for u in ids["users"]:
            db.execute(text("DELETE FROM operation_logs WHERE user_id=:i"), {"i": u})
            db.execute(text("DELETE FROM user_roles WHERE user_id=:i"), {"i": u})
            db.execute(text("DELETE FROM users WHERE id=:i"), {"i": u})
        for rid in ids["roles"]:
            db.execute(text("DELETE FROM roles WHERE id=:i"), {"i": rid})
        db.commit()
    except Exception as e:
        print("cleanup warn:", e)
        db.rollback()
    finally:
        db.close()

passed = sum(1 for _, ok in results if ok)
print(f"\n===== 第一批安全修复自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
