# -*- coding: utf-8 -*-
"""鉴权自测：登录鉴权、路由级权限点、数据范围、角色/用户授权闭环。运行需后端 8008 已启动。"""
import time
import requests
from sqlalchemy import text
from app.core.database import SessionLocal

BASE = "http://127.0.0.1:8008/api/v1"
TS = str(int(time.time()))
M = f"ZZAuth{TS}"
results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), "-", name, ("" if cond else f"| {extra}"))


def login(username, password):
    r = requests.post(f"{BASE}/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


def api(method, path, tok=None, **kw):
    headers = kw.pop("headers", {})
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return requests.request(method, f"{BASE}{path}", headers=headers, timeout=15, **kw)


def j(r):
    return r.json()


tokA = login("admin", "admin123")
tokS = login("sales", "sales123")
ids = {"customers": [], "users": [], "roles": []}

try:
    # ===== 1. /me 权限点 =====
    meA = j(api("GET", "/auth/me", tokA))["data"]
    check("管理员 /me 返回 permissions=None（不受限）", meA.get("is_superuser") == 1 and meA.get("permissions") is None, meA)
    meS = j(api("GET", "/auth/me", tokS))["data"]
    check("销售 /me 返回权限点列表", isinstance(meS.get("permissions"), list) and ("customer:view" in meS["permissions"] or "customer:*" in meS["permissions"]), meS)
    check("销售 /me 带角色与数据范围", meS["roles"] and meS["roles"][0].get("data_scope") == "self", meS["roles"])

    # ===== 2. 未登录一律 401，登录/刷新除外 =====
    check("未带 token 访问客户列表 401", api("GET", "/customers").status_code == 401)
    check("未带 token 访问案件列表 401", api("GET", "/cases").status_code == 401)
    check("登录接口公开可访问", requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin123"}).status_code == 200)

    # ===== 3. 销售角色权限守卫 =====
    r = api("GET", "/customers", tokS)
    check("销售可看客户", r.status_code == 200, r.text[:100])
    r = api("POST", "/customers", tokS, json={"name": f"{M}销售客户", "type": "enterprise"})
    check("销售可建客户（customer:write）", r.status_code == 200, r.text[:120])
    sales_cust = j(r)["data"]["id"]
    ids["customers"].append(sales_cust)
    r = api("POST", "/customers", tokA, json={"name": f"{M}管理员客户", "type": "enterprise"})
    admin_cust = j(r)["data"]["id"]
    ids["customers"].append(admin_cust)

    # 数据范围 self：销售仅见自己的客户
    r = api("GET", f"/customers?keyword={M}&page_size=100", tokS)
    names_s = [x["name"] for x in j(r)["data"]["items"]]
    check("数据范围 self：销售仅见自己客户", f"{M}销售客户" in names_s and f"{M}管理员客户" not in names_s, names_s)
    r = api("GET", f"/customers?keyword={M}&page_size=100", tokA)
    names_a = [x["name"] for x in j(r)["data"]["items"]]
    check("管理员数据范围 all 可见全部", f"{M}销售客户" in names_a and f"{M}管理员客户" in names_a, names_a)

    # 模块权限放行/拒绝
    check("销售可看案件", api("GET", "/cases", tokS).status_code == 200)
    check("销售可看服务单", api("GET", "/services", tokS).status_code == 200)
    check("销售可看收款", api("GET", "/payments", tokS).status_code == 200)
    check("销售可看审批", api("GET", "/approvals", tokS).status_code == 200)
    check("销售可看通知", api("GET", "/notifications", tokS).status_code == 200)
    check("销售可看基础数据下拉 options", api("GET", "/basedata/options", tokS).status_code == 200)
    check("首页看板对所有登录用户开放", api("GET", "/reports/dashboard", tokS).status_code == 200)
    check("销售无权改基础数据（403）", api("POST", "/basedata/departments", tokS, json={"name": f"{M}部门"}).status_code == 403)
    check("销售无权看财务报表（403）", api("GET", "/finance/payouts", tokS).status_code == 403)
    check("销售无权看报表（403）", api("GET", "/reports/customers", tokS).status_code == 403)
    check("销售无权管用户（403）", api("GET", "/users", tokS).status_code == 403)
    check("销售无权管角色（403）", api("GET", "/roles", tokS).status_code == 403)
    r = api("GET", "/users", tokS)
    check("403 返回明确无权限提示", r.status_code == 403 and "无权限" in r.text, r.text[:120])

    # ===== 4. 管理员建角色（自动编码）→ 配权限 → 建用户绑角色 → 登录验证 =====
    r = api("POST", "/roles", tokA, json={"name": f"{M}只读客户", "data_scope": "self", "description": "自测角色"})
    check("创建角色成功（自动生成 code）", r.status_code == 200, r.text[:200])
    role_id = j(r)["data"]["id"]
    ids["roles"].append(role_id)
    r = api("GET", "/roles?page_size=200", tokA)
    role_row = [x for x in j(r)["data"]["items"] if x["id"] == role_id][0]
    check("角色列表返回 code/data_scope", bool(role_row.get("code")) and role_row.get("data_scope") == "self", role_row)
    r = api("PUT", f"/roles/{role_id}/permissions", tokA, json={"permissions": ["customer:view"], "data_scope": "self"})
    check("配置角色权限点+数据范围", r.status_code == 200 and j(r)["data"]["permissions"] == ["customer:view"], r.text[:120])

    uname = f"ztest{TS}"
    r = api("POST", "/users", tokA, json={
        "username": uname, "password": "pass1234", "email": f"{uname}@test.com",
        "real_name": f"{M}用户", "role_ids": [role_id], "dept_id": 1, "status": 1, "is_superuser": 0
    })
    check("创建用户并分配角色", r.status_code == 200, r.text[:200])
    uid = j(r)["data"]["id"]
    ids["users"].append(uid)
    users_list = j(api("GET", f"/users?keyword={uname}", tokA))["data"]["items"]
    check("用户列表显示角色与账号类型", users_list and users_list[0]["roles"] and users_list[0]["roles"][0]["id"] == role_id, users_list)

    tokU = login(uname, "pass1234")
    meU = j(api("GET", "/auth/me", tokU))["data"]
    check("新用户 /me 权限点生效", meU.get("permissions") == ["customer:view"], meU.get("permissions"))
    check("只读角色可看客户", api("GET", "/customers", tokU).status_code == 200)
    check("只读角色不可建客户（403）", api("POST", "/customers", tokU, json={"name": f"{M}越权客户", "type": "enterprise"}).status_code == 403)
    check("只读角色不可看案件（403）", api("GET", "/cases", tokU).status_code == 403)
    check("无 referral:view 不可看介绍人接口（403）", api("GET", "/referrals", tokU).status_code == 403)
    check("无 notification:view 不可看通知（403）", api("GET", "/notifications", tokU).status_code == 403)

    # 权限即时生效：清空权限点 → 已签发 token 也立刻无权限
    api("PUT", f"/roles/{role_id}/permissions", tokA, json={"permissions": []})
    meU2 = j(api("GET", "/auth/me", tokU))["data"]
    check("清空角色权限后 /me 返回空列表", meU2.get("permissions") == [], meU2.get("permissions"))
    check("清空权限后客户列表立刻 403（权限实时生效）", api("GET", "/customers", tokU).status_code == 403)
    check("清空权限后首页看板仍可访问", api("GET", "/reports/dashboard", tokU).status_code == 200)

    # 恢复权限并验证部门数据范围
    r = api("PUT", "/roles/2", tokA, json={"data_scope": "dept"})
    # 销售所属部门为空，dept 范围等价仅本人
    r = api("GET", f"/customers?keyword={M}&page_size=100", tokS)
    check("销售角色切 dept 无部门时仅见本人", f"{M}管理员客户" not in [x["name"] for x in j(r)["data"]["items"]])
    api("PUT", "/roles/2", tokA, json={"data_scope": "self"})

    # ===== 5. 介绍人账号：仅 referral:view 权限且门户接口可访问 =====
    r = api("POST", "/roles", tokA, json={"name": f"{M}介绍人", "data_scope": "self"})
    ref_role = j(r)["data"]["id"]
    ids["roles"].append(ref_role)
    api("PUT", f"/roles/{ref_role}/permissions", tokA, json={"permissions": ["referral:view"], "data_scope": "self"})
    runame = f"zref{TS}"
    r = api("POST", "/users", tokA, json={
        "username": runame, "password": "pass1234", "email": f"{runame}@test.com",
        "real_name": f"{M}介绍人", "role_ids": [ref_role], "user_type": "referrer", "status": 1, "is_superuser": 0
    })
    check("创建介绍人账号", r.status_code == 200, r.text[:200])
    r_uid = j(r)["data"]["id"]
    ids["users"].append(r_uid)
    tokR = login(runame, "pass1234")
    meR = j(api("GET", "/auth/me", tokR))["data"]
    check("介绍人账号 /me user_type=referrer", meR.get("user_type") == "referrer", meR.get("user_type"))
    check("介绍人无客户权限（403）", api("GET", "/customers", tokR).status_code == 403)

    # ===== 6. 管理员不受权限点限制 =====
    for p in ("/customers", "/cases", "/services", "/payments", "/finance/payouts",
              "/approvals", "/referrals", "/imports/batches", "/users", "/roles",
              "/operation-logs", "/backups", "/field-defs/defs", "/reports/customers"):
        rr = api("GET", p, tokA)
        check(f"管理员可访问 {p}", rr.status_code == 200, f"{rr.status_code} {rr.text[:100]}")

finally:
    for cid in ids["customers"]:
        try:
            api("DELETE", f"/customers/{cid}", tokA)
        except Exception:
            pass
    db = SessionLocal()
    try:
        for u in ids["users"]:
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
print(f"\n===== 鉴权自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
