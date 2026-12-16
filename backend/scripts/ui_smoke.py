"""前端全页面冒烟测试（Playwright）：登录后逐页访问，检查 console error / pageerror / 失败请求。"""
import sys
import requests
from playwright.sync_api import sync_playwright

API = "http://127.0.0.1:8008/api/v1"
WEB = "http://127.0.0.1:3030"


def api(path, token=None, **kw):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    r = requests.get(API + path, headers=h, timeout=10, **kw)
    return r.json().get("data")


def main():
    r = requests.post(f"{API}/auth/login", data={"username": "admin", "password": "admin123"}, timeout=10).json()
    token = r["data"]["access_token"]
    cust = (api("/customers?page=1&page_size=1", token) or {}).get("items") or []
    cases = (api("/cases?page=1&page_size=1", token) or {}).get("items") or []
    svcs = (api("/services?page=1&page_size=1", token) or {}).get("items") or []
    cid = cust[0]["id"] if cust else None
    case_id = cases[0]["id"] if cases else None
    svc_id = svcs[0]["id"] if svcs else None

    pages = ["/dashboard", "/cases", "/customers", "/customer-pool", "/pool-transfers", "/basedata",
             "/services", "/opportunities", "/payments", "/finance", "/approvals", "/referrals",
             "/imports", "/notifications", "/reports", "/sales/performance",
             "/system/users", "/system/roles", "/system/logs", "/system/backups", "/system/field-defs"]
    if case_id:
        pages.insert(2, f"/cases/{case_id}")
    if cid:
        pages.insert(4, f"/customers/{cid}")
    if svc_id:
        pages.insert(pages.index("/services") + 1, f"/services/{svc_id}")

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"[console:{m.type}] {page.url} :: {m.text}")
                if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {page.url} :: {e}"))
        page.on("response", lambda resp: errors.append(f"[http {resp.status}] {resp.url}")
                if resp.status >= 400 and "/api/" in resp.url else None)

        # 登录
        page.goto(f"{WEB}/login", wait_until="networkidle", timeout=30000)
        page.fill('input[placeholder="请输入用户名"]', "admin")
        page.fill('input[placeholder="请输入密码"]', "admin123")
        page.click("button.login-button")
        page.wait_for_url("**/dashboard", timeout=15000)
        page.wait_for_timeout(800)

        ok = 0
        for path in pages:
            before = len(errors)
            try:
                page.goto(f"{WEB}{path}", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(700)
                title = page.title()
                txt = page.locator("body").inner_text()[:60].replace("\n", " ")
                n = len(errors) - before
                mark = "OK" if n == 0 else f"ERR({n})"
                print(f"[{mark}] {path} :: {txt}")
                if n == 0:
                    ok += 1
            except Exception as e:
                print(f"[FAIL] {path} :: {e}")
                errors.append(f"[visit] {path} :: {e}")

        # 登录页单独测（不带头）
        page2 = ctx.new_page()
        ctx.clear_cookies()
        browser.close()

    print(f"\n页面通过 {ok}/{len(pages)}，错误 {len(errors)} 条")
    for e in errors[:30]:
        print(e)
    return 0 if not errors and ok == len(pages) else 1


if __name__ == "__main__":
    sys.exit(main())
