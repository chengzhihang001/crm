"""前端关键交互冒烟：打开各新页面弹窗/切换页签，检查运行时报错。"""
import sys
import requests
from playwright.sync_api import sync_playwright

API = "http://127.0.0.1:8008/api/v1"
WEB = "http://127.0.0.1:3030"


def main():
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"[console] {page.url} :: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {page.url} :: {e}"))

        page.goto(f"{WEB}/login", wait_until="networkidle")
        page.fill('input[placeholder="请输入用户名"]', "admin")
        page.fill('input[placeholder="请输入密码"]', "admin123")
        page.click("button.login-button")
        page.wait_for_url("**/dashboard", timeout=15000)

        def click_btn(name, exact=True):
            page.get_by_role("button", name=name, exact=exact).first.click()
            page.wait_for_timeout(500)

        def close_dialog():
            dlg = page.locator(".el-dialog:visible, .el-drawer:visible").last
            if dlg.count():
                btn = dlg.get_by_role("button", name="取消", exact=True)
                if btn.count():
                    btn.first.click()
                else:
                    dlg.locator(".el-dialog__headerbtn, .el-drawer__close-btn").first.click()
            page.wait_for_timeout(300)

        # 财务：付款/费用弹窗
        page.goto(f"{WEB}/finance", wait_until="networkidle"); page.wait_for_timeout(500)
        page.get_by_role("tab", name="对外付款").click(); page.wait_for_timeout(500)
        click_btn("新建付款单"); page.wait_for_timeout(400); close_dialog()
        page.get_by_role("tab", name="费用管理").click(); page.wait_for_timeout(500)
        click_btn("新增费用"); page.wait_for_timeout(400); close_dialog()

        # 收款：登记收款 / 回款计划
        page.goto(f"{WEB}/payments", wait_until="networkidle"); page.wait_for_timeout(500)
        click_btn("登记收款"); page.wait_for_timeout(400); close_dialog()
        page.get_by_role("tab", name="回款计划").click(); page.wait_for_timeout(600)
        click_btn("新增回款计划"); page.wait_for_timeout(400); close_dialog()

        # 审批：规则弹窗 / 发起审批
        page.goto(f"{WEB}/approvals", wait_until="networkidle"); page.wait_for_timeout(500)
        page.get_by_role("tab", name="审批规则").click(); page.wait_for_timeout(600)
        click_btn("新增规则"); page.wait_for_timeout(400); close_dialog()
        page.get_by_role("tab", name="我提交的").click(); page.wait_for_timeout(500)
        click_btn("发起审批"); page.wait_for_timeout(400); close_dialog()

        # 介绍人：登记介绍关系 / 积分 / 提成 / 门户
        page.goto(f"{WEB}/referrals", wait_until="networkidle"); page.wait_for_timeout(500)
        click_btn("登记介绍关系"); page.wait_for_timeout(400); close_dialog()
        page.get_by_role("tab", name="积分与等级").click(); page.wait_for_timeout(600)
        click_btn("手工调整积分"); page.wait_for_timeout(400); close_dialog()
        page.get_by_role("tab", name="提成规则").click(); page.wait_for_timeout(600)
        click_btn("新增提成规则"); page.wait_for_timeout(400); close_dialog()
        page.get_by_role("tab", name="提成流水").click(); page.wait_for_timeout(600)
        page.get_by_role("tab", name="介绍人门户预览").click(); page.wait_for_timeout(600)

        # 导入中心：新建批次弹窗 + 样例 + 取消
        page.goto(f"{WEB}/imports", wait_until="networkidle"); page.wait_for_timeout(500)
        click_btn("新建导入批次"); page.wait_for_timeout(400)
        page.get_by_role("button", name="填入样例").click(); page.wait_for_timeout(400)
        close_dialog()

        # 通知中心三个页签
        page.goto(f"{WEB}/notifications", wait_until="networkidle"); page.wait_for_timeout(500)
        for t in ["提醒待办", "反馈收件箱", "站内通知"]:
            page.get_by_role("tab", name=t, exact=False).click(); page.wait_for_timeout(500)

        # 客户详情 / 服务详情 / 案件详情
        r = requests.post(f"{API}/auth/login", data={"username": "admin", "password": "admin123"}, timeout=10).json()
        tok = r["data"]["access_token"]
        h = {"Authorization": f"Bearer {tok}"}
        cust = requests.get(f"{API}/customers?page=1&page_size=1", headers=h).json()["data"]["items"][0]["id"]
        svc = requests.get(f"{API}/services?page=1&page_size=1", headers=h).json()["data"]["items"][0]["id"]
        case = requests.get(f"{API}/cases?page=1&page_size=1", headers=h).json()["data"]["items"][0]["id"]
        page.goto(f"{WEB}/customers/{cust}", wait_until="networkidle"); page.wait_for_timeout(700)
        for t in ["联系人", "服务单", "案件", "关联与协作", "附件"]:
            tab = page.get_by_role("tab", name=t, exact=False)
            if tab.count():
                tab.first.click(); page.wait_for_timeout(400)
        page.goto(f"{WEB}/services/{svc}", wait_until="networkidle"); page.wait_for_timeout(700)
        for t in ["参与人", "毛利核算", "节点进度"]:
            tab = page.get_by_role("tab", name=t, exact=False)
            if tab.count():
                tab.first.click(); page.wait_for_timeout(500)
        page.goto(f"{WEB}/cases/{case}", wait_until="networkidle"); page.wait_for_timeout(700)
        for t in ["当事人", "跟进记录", "案件信息"]:
            tab = page.get_by_role("tab", name=t, exact=False)
            if tab.count():
                tab.first.click(); page.wait_for_timeout(500)

        b.close()

    print(f"交互冒烟错误 {len(errors)} 条")
    for e in errors[:20]:
        print(e)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
