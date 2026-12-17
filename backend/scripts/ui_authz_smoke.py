"""鉴权前端冒烟：角色/用户权限界面、个人中心/改密弹窗、销售账号菜单裁剪与越权路由拦截。"""
from playwright.sync_api import sync_playwright

WEB = "http://127.0.0.1:3030"


def login(page, username, password):
    page.goto(f"{WEB}/login", wait_until="networkidle")
    page.fill('input[placeholder="请输入用户名"]', username)
    page.fill('input[placeholder="请输入密码"]', password)
    page.click("button.login-button")
    page.wait_for_url("**/dashboard", timeout=15000)
    page.wait_for_timeout(600)


def main():
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)

        # ---------- 管理员：角色权限 / 用户授权 / 个人中心 / 修改密码 ----------
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"[admin console] {page.url} :: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[admin pageerror] {page.url} :: {e}"))
        login(page, "admin", "admin123")

        # 角色管理：权限弹窗含完整权限目录与数据范围
        page.goto(f"{WEB}/system/roles", wait_until="networkidle")
        page.wait_for_timeout(700)
        assert page.get_by_text("销售专员").count() > 0, "角色列表缺少销售专员"
        row = page.locator("tr", has_text="销售专员").first
        row.get_by_role("button", name="权限").click()
        page.wait_for_timeout(600)
        dlg = page.locator(".el-dialog:visible").last
        assert dlg.get_by_text("权限设置").count() > 0, "权限弹窗未打开"
        assert dlg.get_by_text("客户与公海").count() > 0, "权限目录缺少客户模块"
        assert dlg.get_by_text("数据范围").count() > 0, "权限弹窗缺少数据范围"
        dlg.get_by_role("button", name="取消").click()
        page.wait_for_timeout(400)

        # 用户管理：新增用户弹窗含角色/部门/账号类型
        page.goto(f"{WEB}/system/users", wait_until="networkidle")
        page.wait_for_timeout(600)
        page.get_by_role("button", name="新增用户").click()
        page.wait_for_timeout(500)
        dlg = page.locator(".el-dialog:visible").last
        assert dlg.get_by_text("角色", exact=True).count() > 0, "用户弹窗缺少角色字段"
        assert dlg.get_by_text("所属部门").count() > 0, "用户弹窗缺少所属部门"
        assert dlg.get_by_text("账号类型").count() > 0, "用户弹窗缺少账号类型"
        dlg.get_by_role("button", name="取消").click()
        page.wait_for_timeout(400)

        # 右上角：个人中心 + 修改密码
        page.locator(".user-dropdown").click()
        page.wait_for_timeout(400)
        page.get_by_text("个人中心").click()
        page.wait_for_timeout(500)
        assert page.locator(".el-dialog:visible").last.get_by_text("个人中心").count() > 0, "个人中心弹窗未打开"
        page.locator(".el-dialog:visible").last.get_by_role("button", name="关闭").click()
        page.wait_for_timeout(400)
        page.locator(".user-dropdown").click()
        page.wait_for_timeout(400)
        page.get_by_text("修改密码").click()
        page.wait_for_timeout(500)
        dlg = page.locator(".el-dialog:visible").last
        assert dlg.get_by_text("旧密码").count() > 0 and dlg.get_by_text("新密码").count() > 0, "修改密码弹窗字段缺失"
        dlg.get_by_role("button", name="取消").click()
        page.wait_for_timeout(300)
        ctx.close()

        # ---------- 销售账号：菜单裁剪 + 越权路由拦截 + 各授权页面正常 ----------
        ctx2 = b.new_context(viewport={"width": 1440, "height": 900})
        page2 = ctx2.new_page()
        failed = []

        def on_resp(resp):
            if resp.status >= 400 and "/api/" in resp.url:
                failed.append(f"{resp.status} {resp.url}")

        page2.on("console", lambda m: errors.append(f"[sales console] {page2.url} :: {m.text}") if m.type == "error" else None)
        page2.on("pageerror", lambda e: errors.append(f"[sales pageerror] {page2.url} :: {e}"))
        page2.on("response", on_resp)
        login(page2, "sales", "sales123")

        side = page2.locator(".sidebar").inner_text()
        for must in ["客户管理", "案件进度", "服务管理", "收款管理", "审批中心", "通知与待办"]:
            assert must in side, f"销售菜单缺少 {must}"
        for forbid in ["财务管理", "报表统计", "系统设置", "基础数据", "业绩统计"]:
            assert forbid not in side, f"销售菜单不应出现 {forbid}"

        # 越权路由直接访问 → 回首页且不产生接口请求错误
        for path in ["/finance", "/reports", "/system/users", "/system/roles", "/basedata"]:
            page2.goto(f"{WEB}{path}", wait_until="networkidle")
            page2.wait_for_timeout(600)
            assert "/dashboard" in page2.url, f"越权路由 {path} 未拦截，当前 {page2.url}"

        # 已授权页面逐个打开
        for path in ["/customers", "/customer-pool", "/pool-transfers", "/cases", "/services",
                     "/opportunities", "/payments", "/approvals", "/referrals", "/imports", "/notifications"]:
            page2.goto(f"{WEB}{path}", wait_until="networkidle")
            page2.wait_for_timeout(800)
            assert path in page2.url, f"授权页面 {path} 被错误拦截到 {page2.url}"

        assert not failed, "销售账号页面出现失败请求：" + "; ".join(failed[:5])
        ctx2.close()
        b.close()

    assert not errors, "前端报错：" + "; ".join(errors[:5])
    print("[OK] 鉴权前端冒烟通过：角色权限弹窗/用户授权弹窗/个人中心/改密弹窗/销售菜单裁剪/越权路由拦截/11 个授权页面零报错")


if __name__ == "__main__":
    main()
