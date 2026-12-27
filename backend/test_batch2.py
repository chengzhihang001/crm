# -*- coding: utf-8 -*-
"""第二批修复回归自测（运行需后端 8008 已启动、MySQL 3307 已运行）。

覆盖：
1. 报表数据范围：/reports/customers、/reports/services、/reports/sales 按当前用户数据范围过滤
2. 备份模块：按主键查询、服务实例按请求创建、恢复必须 confirm=true、恢复/删除路径校验
3. 自动编号 next_no：多线程并发下编号唯一且连续
"""
import threading
import time
from datetime import datetime
from pathlib import Path

import requests
from sqlalchemy import text

from app.api.common import next_no
from app.core.database import SessionLocal
from app.models.backup import DatabaseBackup
from app.services.backup_service import get_backup_service, DEFAULT_BACKUP_DIR

BASE = "http://127.0.0.1:8008/api/v1"
TS = str(int(time.time()))
M = f"ZZB2{TS}"
results = []
backup_ids = []
ids = {"users": [], "roles": [], "customers": []}


def check(name: str, cond: bool, extra: str = "") -> None:
    """记录并打印一条断言结果。"""
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), "-", name, ("" if cond else f"| {extra}"))


def api(method: str, path: str, tok: str = None, **kw) -> requests.Response:
    """携带 Bearer 令牌调用业务接口。"""
    headers = kw.pop("headers", {})
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return requests.request(method, f"{BASE}{path}", headers=headers, timeout=30, **kw)


def j(r: requests.Response) -> dict:
    """解析 JSON 响应。"""
    return r.json()


r = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin123"}, timeout=15)
tokA = r.json()["data"]["access_token"]

try:
    # ===== 1. 报表数据范围 =====
    r = api("POST", "/roles", tokA, json={"name": f"{M}报表只读", "data_scope": "self"})
    role_id = j(r)["data"]["id"]
    ids["roles"].append(role_id)
    api("PUT", f"/roles/{role_id}/permissions", tokA, json={"permissions": ["report:view"], "data_scope": "self"})
    r = api("POST", "/users", tokA, json={
        "username": f"{M}rpt", "password": "RptA1234", "email": f"{M}rpt@test.com",
        "real_name": f"{M}报表员", "role_ids": [role_id], "status": 1, "is_superuser": 0,
    })
    rpt_uid = j(r)["data"]["id"]
    ids["users"].append(rpt_uid)
    r = requests.post(f"{BASE}/auth/login", data={"username": f"{M}rpt", "password": "RptA1234"}, timeout=15)
    tokR = r.json()["data"]["access_token"]

    admin_cust = j(api("GET", "/reports/customers", tokA))["data"]
    user_cust = api("GET", "/reports/customers", tokR)
    check("报表客户统计：self 范围用户可访问（200）", user_cust.status_code == 200, user_cust.text[:120])
    check("报表客户统计：self 范围用户只统计本人数据（total=0）",
          j(user_cust)["data"]["total_count"] == 0, j(user_cust)["data"].get("total_count"))
    check("报表客户统计：管理员看到全量数据（>0）", admin_cust["total_count"] > 0, admin_cust.get("total_count"))

    admin_srv = j(api("GET", "/reports/services", tokA))["data"]
    user_srv = api("GET", "/reports/services", tokR)
    check("报表服务统计：self 范围用户仅统计本人数据（total=0）",
          user_srv.status_code == 200 and j(user_srv)["data"]["total_count"] == 0,
          f"{user_srv.status_code} {user_srv.text[:120]}")
    check("报表服务统计：管理员统计 >= self 用户",
          admin_srv["total_count"] >= j(user_srv)["data"]["total_count"])

    admin_sal = j(api("GET", "/reports/sales", tokA))["data"]
    user_sal = api("GET", "/reports/sales", tokR)
    check("报表销售统计：self 范围用户仅统计本人数据（total=0）",
          user_sal.status_code == 200 and j(user_sal)["data"]["total_opportunities"] == 0,
          f"{user_sal.status_code} {user_sal.text[:120]}")
    check("报表销售统计：管理员统计 >= self 用户",
          admin_sal["total_opportunities"] >= j(user_sal)["data"]["total_opportunities"])

    # ===== 2. 备份模块 =====
    db = SessionLocal()
    try:
        svc1 = get_backup_service(db)
        svc2 = get_backup_service(db)
        check("备份服务按请求创建实例（非全局单例）", svc1 is not svc2)

        now = datetime.now()
        b_old = DatabaseBackup(backup_no=f"{M}_old", backup_type="full",
                               file_path=str(DEFAULT_BACKUP_DIR / f"{M}_old.sql"), status="success",
                               start_time=now, end_time=now, duration=1, remark="test")
        b_new = DatabaseBackup(backup_no=f"{M}_new", backup_type="full",
                               file_path=str(DEFAULT_BACKUP_DIR / f"{M}_new.sql"), status="success",
                               start_time=now, end_time=now, duration=1, remark="test")
        db.add(b_old)
        db.flush()
        db.add(b_new)
        db.commit()
        old_id, new_id = b_old.id, b_new.id
        backup_ids.extend([old_id, new_id])

        r = api("GET", f"/backups/{old_id}", tokA)
        check("备份详情：非最新一条记录也可按 ID 查询（200）",
              r.status_code == 200 and j(r)["data"]["id"] == old_id, f"{r.status_code} {r.text[:150]}")
        r = api("GET", f"/backups/{new_id}", tokA)
        check("备份详情：最新一条记录可查询（200）", r.status_code == 200 and j(r)["data"]["id"] == new_id)

        r = api("POST", f"/backups/{old_id}/restore", tokA)
        check("恢复备份：未传 confirm 被拒（400）", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
        r = api("POST", f"/backups/{old_id}/restore?confirm=true", tokA)
        check("恢复备份：备份文件不存在时返回 400",
              r.status_code == 400 and "不存在" in r.text, f"{r.status_code} {r.text[:150]}")

        # 路径穿越：记录被篡改为备份目录之外的文件
        evil = DatabaseBackup(backup_no=f"{M}_evil", backup_type="full",
                              file_path=str(Path(__file__).resolve()), status="success",
                              start_time=now, end_time=now, duration=1, remark="test")
        db.add(evil)
        db.commit()
        backup_ids.append(evil.id)
        r = api("POST", f"/backups/{evil.id}/restore?confirm=true", tokA)
        check("恢复备份：备份目录之外的路径被拒（400）",
              r.status_code == 400 and "不合法" in r.text, f"{r.status_code} {r.text[:150]}")

        failed = DatabaseBackup(backup_no=f"{M}_failed", backup_type="full",
                                file_path=str(DEFAULT_BACKUP_DIR / f"{M}_failed.sql"), status="failed",
                                start_time=now, end_time=now, duration=1, remark="test")
        db.add(failed)
        db.commit()
        backup_ids.append(failed.id)
        r = api("POST", f"/backups/{failed.id}/restore?confirm=true", tokA)
        check("恢复备份：失败状态的备份不可恢复（400）", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
    finally:
        db.close()

    # ===== 3. next_no 并发唯一性 =====
    seq_key = f"zz_b2_{TS}"
    period = datetime.now().strftime("%Y%m%d")
    n_threads = 8
    barrier = threading.Barrier(n_threads)
    outputs: list[str] = []
    errors: list[str] = []
    out_lock = threading.Lock()

    def worker() -> None:
        """并发线程：等待栅栏后各自在独立事务内生成编号并提交。"""
        s = SessionLocal()
        try:
            barrier.wait(timeout=10)
            no = next_no(s, seq_key)
            s.commit()
            with out_lock:
                outputs.append(no)
        except Exception as exc:
            with out_lock:
                errors.append(repr(exc))
            s.rollback()
        finally:
            s.close()

    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    expected = [f"ZZ{period}-{i:03d}" for i in range(1, n_threads + 1)]
    check("next_no 并发：无异常", not errors, errors[:2])
    check("next_no 并发：编号无重复", len(outputs) == n_threads and len(set(outputs)) == n_threads,
          f"len={len(outputs)} uniq={len(set(outputs))}")
    check("next_no 并发：编号连续完整", sorted(outputs) == expected, sorted(outputs))

finally:
    for cid in ids["customers"]:
        try:
            api("DELETE", f"/customers/{cid}", tokA)
        except Exception:
            pass
    db = SessionLocal()
    try:
        for bid in backup_ids:
            db.execute(text("DELETE FROM database_backups WHERE id=:i"), {"i": bid})
        for u in ids["users"]:
            db.execute(text("DELETE FROM user_roles WHERE user_id=:i"), {"i": u})
            db.execute(text("DELETE FROM users WHERE id=:i"), {"i": u})
        for rid in ids["roles"]:
            db.execute(text("DELETE FROM roles WHERE id=:i"), {"i": rid})
        db.execute(text("DELETE FROM code_sequences WHERE seq_key=:k"), {"k": f"zz_b2_{TS}"})
        db.commit()
    except Exception as e:
        print("cleanup warn:", e)
        db.rollback()
    finally:
        db.close()

passed = sum(1 for _, ok in results if ok)
print(f"\n===== 第二批修复自测：{passed}/{len(results)} 通过 =====")
if passed != len(results):
    raise SystemExit(1)
