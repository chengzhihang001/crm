"""Playwright 浏览器会话管理模块。

职责：
1. 启动/关闭 Chromium 浏览器（有头模式，配合人工介入）；
2. 登录会话（storage_state）的加载、保存与有效性检测（按账号分文件保存）；
3. 「我的立案」页面跳转与阶段统计解析；
4. 独立浏览器窗口（由用户自行核对与提交）；
5. 提供统一的人工介入暂停交互函数。
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from contextlib import contextmanager
from collections.abc import Callable, Iterator
from pathlib import Path

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    sync_playwright,
)

from filing.settings import FilingSettings as Settings

logger: logging.Logger = logging.getLogger(__name__)

# 手册 §3.3.4 定义的八种立案申请阶段
FILING_STAGES: tuple[str, ...] = (
    "待提交", "待审核", "待补充材料", "审核通过", "审核不通过", "已立案", "不予立案", "全部",
)

# 会话文件名中账号摘要的长度（SHA-256 前 16 位，避免文件名含明文账号）
_SESSION_DIGEST_LENGTH: int = 16


def session_state_path(settings: Settings) -> Path | None:
    """返回当前登录账号专属的会话文件路径。

    每个账号一份 storage state，账号库内各账号互不干扰。未指定账号时返回
    None（不再回退公共会话文件）：多客户场景下，公共会话可能属于上一位
    登录人，沿用会以他人身份办事。

    Args:
        settings: 全局配置实例（account_type / account 为当前登录账号）。

    Returns:
        该账号的会话文件路径；未指定账号时为 None。
    """
    if not settings.account.strip():
        return None
    legacy_path: Path = settings.storage_state_path
    digest: str = hashlib.sha256(
        settings.account.strip().encode("utf-8")
    ).hexdigest()[:_SESSION_DIGEST_LENGTH]
    return legacy_path.parent / "sessions" / f"{settings.account_type}_{digest}.json"


def summarize_filing_stages(body_text: str) -> list[str]:
    """从「我的立案」页面文本解析八阶段统计。

    Args:
        body_text: 页面正文文本。

    Returns:
        形如「待审核: 2」的统计行；未解析到时为空列表。
    """
    found: list[str] = []
    for stage in FILING_STAGES:
        match: re.Match[str] | None = re.search(
            rf"{re.escape(stage)}\D{{0,15}}?(\d+)", body_text
        )
        if match:
            found.append(f"{stage}: {match.group(1)}")
    return found


def open_my_filing(page: Page, settings: Settings) -> bool:
    """点击导航进入「我的立案」页面。

    合规边界：只做页面跳转，不改动任何立案数据。

    Args:
        page: 当前页面对象（须已登录）。
        settings: 全局配置实例（提供 selector_map）。

    Returns:
        True 表示已跳转并等待页面稳定；False 表示未找到入口（已等待 10 秒供人工点击）。
    """
    nav_selector: str = settings.selector_map.get("my_filing_nav", "text=我的立案")
    try:
        page.locator(nav_selector).first.click(timeout=10_000)
        page.wait_for_load_state("networkidle", timeout=20_000)
        return True
    except PlaywrightError:
        logger.warning("自动进入「我的立案」失败，请人工点击后稍候（正在等待 10 秒）")
        page.wait_for_timeout(10_000)
        return False


def pause_for_manual(prompt: str) -> None:
    """人工介入暂停点：在控制台等待用户完成操作并按回车。

    注意：此暂停点为合规设计——验证码、人脸核验等安全机制一律由
    人工完成，脚本不做任何绕过或破解。

    Args:
        prompt: 提示用户需要完成的操作说明。
    """
    logger.warning("[人工介入] %s", prompt)
    input("[人工介入] 操作完成后请按回车键继续 >>> ")


class IdentityMismatchError(RuntimeError):
    """登录人与所选账号不一致：立即中止，避免沿用他人登录态立案。"""


class ActivePage:
    """动态页面代理：始终把操作转发到「最近打开且未关闭」的页面。

    适用场景：人民法院在线服务的立案向导会在【新标签页】中打开，
    主页面句柄随即失效。通过本代理，流程代码无需感知页面切换，
    所有 locator/click/fill 等调用自动落到当前活跃页面。

    注意：本类以鸭子类型模拟 Page 接口（未继承 playwright Page）。
    """

    def __init__(self, context: BrowserContext, fallback: Page) -> None:
        """初始化动态页面代理。

        Args:
            context: 浏览器上下文（页面列表来源）。
            fallback: 上下文中全部页面被关闭时的兜底页面。
        """
        self._context: BrowserContext = context
        self._fallback: Page = fallback

    @property
    def current(self) -> Page:
        """返回当前活跃页面：上下文中最后一个未关闭的页面。"""
        pages: list[Page] = [p for p in self._context.pages if not p.is_closed()]
        return pages[-1] if pages else self._fallback

    def __getattr__(self, name: str):  # noqa: ANN001 - 转发任意 Page 成员
        """把未在代理上定义的属性/方法全部转发到当前活跃页面。"""
        return getattr(self.current, name)


class BrowserManager:
    """浏览器生命周期与会话管理器。

    Attributes:
        settings: 全局配置实例。
    """

    def __init__(self, settings: Settings) -> None:
        """初始化浏览器管理器。

        Args:
            settings: 全局配置实例。

        Raises:
            RuntimeError: 配置为无头模式时抛出（半自动流程必须有人工介入窗口）。
        """
        if settings.headless:
            raise RuntimeError(
                "半自动立案流程必须使用有头浏览器（headless=False），"
                "否则无法进行验证码/人脸核验与提交前人工核对。"
            )
        self.settings: Settings = settings
        self._current_browser: Browser | None = None

    @property
    def state_path(self) -> Path | None:
        """当前账号专属的登录会话文件路径（未指定账号时为 None）。"""
        return session_state_path(self.settings)

    @contextmanager
    def session(self, load_state: bool = True) -> Iterator[tuple[Page, BrowserContext]]:
        """浏览器会话上下文管理器。

        Args:
            load_state: 是否尝试加载已保存的登录会话。

        Yields:
            (Page, BrowserContext) 元组；退出上下文时自动保存会话并关闭浏览器。

        Raises:
            PlaywrightError: 浏览器启动失败（如未安装 chromium）时抛出。
        """
        state_path: Path | None = self.state_path
        context_kwargs: dict[str, object] = {"viewport": {"width": 1440, "height": 900}}
        launch_args: list[str] = []
        with sync_playwright() as playwright:
            browser: Browser = self._launch(playwright, launch_args)
            context: BrowserContext | None = None
            try:
                if state_path is None:
                    logger.warning("未指定登录账号，忽略任何历史会话（避免沿用他人登录态）")
                elif load_state and state_path.is_file():
                    context_kwargs["storage_state"] = str(state_path)
                    logger.info("已加载登录会话：%s", state_path)
                else:
                    logger.info("未发现可用会话，将以未登录状态打开浏览器：%s", state_path)

                context = browser.new_context(**context_kwargs)  # type: ignore[arg-type]
                context.set_default_timeout(self.settings.default_timeout)
                page: Page = context.new_page()
                yield page, context
                # 会话保存（含敏感凭据，按账号分文件存放，已在 .gitignore 中排除）
                # 浏览器已被人工关闭时无法再导出会话，跳过保存
                if browser.is_connected() and state_path is not None:
                    self.save_session(context)
                else:
                    logger.info("浏览器已被关闭，跳过会话保存")
            except PlaywrightError:
                logger.exception("浏览器自动化操作失败")
                raise
            finally:
                # 先摘除浏览器引用：存活探测随即返回 False，避免窗口已死时误判
                self._current_browser = None
                # 浏览器已被用户手动关闭时，close 调用会抛连接已断异常；
                # 吞掉以避免掩盖流程中的原始错误
                if context is not None:
                    try:
                        context.close()
                    except PlaywrightError:
                        logger.debug("关闭浏览器上下文失败（浏览器可能已被关闭）")
                try:
                    browser.close()
                except PlaywrightError:
                    logger.debug("关闭浏览器失败（浏览器可能已被关闭）")

    def _launch(self, playwright: Playwright, launch_args: list[str]) -> Browser:
        """按配置的浏览器通道启动 Chromium 内核浏览器。

        默认使用系统自带 Edge（channel=msedge）：完整版浏览器内置 PDF 查看器，
        「我的立案」等页面的 PDF 文书可直接查看；Playwright 内置 Chromium 为
        Chrome for Testing 构建不含 PDF 查看器，仅作通道启动失败时的回退。

        Args:
            playwright: sync_playwright 上下文实例。
            launch_args: 浏览器启动参数。

        Returns:
            已启动的浏览器实例。
        """
        channel: str = self.settings.browser_channel.strip()
        if channel:
            try:
                browser: Browser = playwright.chromium.launch(
                    headless=False, slow_mo=self.settings.slow_mo,
                    args=launch_args, channel=channel,
                )
                logger.info("已使用浏览器通道 %s 启动（含 PDF 查看器）", channel)
                self._current_browser = browser
                return browser
            except PlaywrightError:
                logger.warning(
                    "浏览器通道 %s 启动失败，回退到 Playwright 内置 Chromium（无 PDF 查看器）",
                    channel, exc_info=True,
                )
        browser = playwright.chromium.launch(
            headless=False, slow_mo=self.settings.slow_mo, args=launch_args,
        )
        self._current_browser = browser
        return browser

    def is_connected(self) -> bool:
        """查询当前浏览器是否仍然存活（供人工等待期间探测窗口被关闭）。

        Returns:
            True 表示浏览器已启动且连接未断开；浏览器尚未启动、会话已结束
            或窗口已被用户关闭时返回 False。
        """
        browser: Browser | None = self._current_browser
        try:
            return browser is not None and browser.is_connected()
        except PlaywrightError:
            return False

    def save_session(self, context: BrowserContext) -> None:
        """把当前登录会话保存到该账号的会话文件。

        Args:
            context: 已登录的浏览器上下文。
        """
        state_path: Path | None = self.state_path
        if state_path is None:
            logger.warning("未指定登录账号，跳过会话保存")
            return
        state_path.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(state_path))
        logger.info("登录会话已保存：%s", state_path)

    def is_logged_in(self, page: Page) -> bool:
        """检测页面是否处于已登录状态。

        判定依据：登录后才显示的头部功能入口（默认「适老服务」）处于【可见】状态。
        注意：登录页的 DOM 中同样包含这些头部节点，只是被隐藏；且页面加载初期
        尚未渲染任何内容。因此既不能按「节点存在」判断，也不能按「无登录入口」
        判断，必须按「正向标记可见」判断。不同省份可通过 settings.selector_map
        的 logged_in_marker 选择器校准。

        Args:
            page: 当前页面对象。

        Returns:
            True 表示已登录；False 表示未登录。
        """
        marker_selector: str = self.settings.selector_map.get("logged_in_marker", "text=适老服务")
        try:
            logged_in: bool = page.locator(f"{marker_selector} >> visible=true").count() > 0
            logger.debug("登录状态检测（正向标记可见）：%s", logged_in)
            return logged_in
        except PlaywrightError:
            logger.warning("登录状态检测失败，按未登录处理")
            return False

    # 账号类型 -> 平台登录页标签文本（手册 §3.1.4~§3.1.6：个人/法人/律师）
    _ACCOUNT_TAB_TEXTS: dict[str, str] = {
        "personal": "个人用户",
        "legal": "法人用户",
        "lawyer": "律师用户",
    }

    def auto_fill_credentials(self, page: Page) -> bool:
        """自动切换账号类型标签并填充账号、密码。

        合规边界：仅填充凭据，不代填图形验证码、不自动点击登录——
        验证码由人工输入后人工点击登录，程序随后轮询检测登录态。

        selector_map 键：login_tab（账号类型标签）、login_account_input、
        login_password_input。

        Args:
            page: 当前页面对象（应位于登录页）。

        Returns:
            是否完成凭据填充（凭据未配置或填充失败返回 False）。
        """
        if not self.settings.account or not self.settings.password:
            logger.info("未配置账号凭据（.env 中 FILING_ACCOUNT/FILING_PASSWORD），跳过自动填充")
            return False
        tab_text: str = self._ACCOUNT_TAB_TEXTS.get(self.settings.account_type, "个人用户")
        try:
            # 切换账号类型标签
            tab_selector: str = self.settings.selector_map.get(
                "login_tab", f"text={tab_text}"
            )
            try:
                page.locator(tab_selector).first.click(timeout=5000)
            except PlaywrightError:
                logger.info("账号类型标签「%s」未找到或已在目标标签，继续填充", tab_text)
            # 填充账号与密码（不触碰验证码与登录按钮）
            page.locator(
                self.settings.selector_map.get("login_account_input", "input[type='text']")
            ).first.fill(self.settings.account)
            page.locator(
                self.settings.selector_map.get(
                    "login_password_input", "input[type='password']"
                )
            ).first.fill(self.settings.password)
            logger.info("已自动填充账号（脱敏：%s）与密码", self._mask_account(self.settings.account))
            return True
        except PlaywrightError:
            logger.warning("凭据自动填充失败，请人工输入账号密码", exc_info=True)
            return False

    @staticmethod
    def _mask_account(account: str) -> str:
        """对账号做脱敏展示（保留前 3 位与后 2 位）。

        Args:
            account: 原始账号（手机号/身份证号/统一社会信用代码）。

        Returns:
            脱敏后的账号字符串。
        """
        if len(account) <= 5:
            return "*****"
        return f"{account[:3]}*****{account[-2:]}"

    # 打开应用入口后，等待已保存会话生效的最长时间（秒）
    SESSION_SETTLE_SECONDS: int = 8

    def wait_session(self, page: Page, max_seconds: int = SESSION_SETTLE_SECONDS) -> bool:
        """等待已保存的登录会话生效。

        先即时检测一次；未登录时等待一次网络空闲（页面渲染完成）再持续轮询，
        避免页面尚在加载时过早下结论，也避免会话有效时仍提示人工输入验证码。

        Args:
            page: 当前页面对象（应已打开应用入口）。
            max_seconds: 最长等待秒数（不含网络空闲等待）。

        Returns:
            True 表示会话有效（已登录）；False 表示超时仍未登录。
        """
        deadline: float = time.monotonic() + max_seconds
        network_settled: bool = False
        while True:
            if self.is_logged_in(page):
                return True
            if not network_settled:
                network_settled = True
                try:
                    page.wait_for_load_state("networkidle", timeout=10_000)
                except PlaywrightError:
                    logger.info("页面网络未在 10 秒内空闲，按已渲染处理并继续检测登录态")
                continue
            if time.monotonic() >= deadline:
                return False
            page.wait_for_timeout(1000)

    def ensure_logged_in(
        self, page: Page, timeout_seconds: int = 300,
        notify: Callable[[str], None] | None = None,
    ) -> bool:
        """确保处于登录态（优先复用已保存会话，必要时才提示人工登录）。

        站点首页固定跳转登录页、不校验已保存凭证，因此有会话文件时直接打开
        应用入口；会话未生效再转到首页（登录页）填充凭据并等待人工验证码。

        合规边界：仅填充账号密码，不代填图形验证码、不自动点击登录。

        Args:
            page: 当前页面对象。
            timeout_seconds: 需要人工登录时的最长等待秒数。
            notify: 面向用户的进度提示回调（界面日志等）；None 表示只写日志。

        Returns:
            True 表示已登录；False 表示等待人工登录超时。
        """

        def speak(message: str) -> None:
            """把面向用户的进度提示投递给调用方（未提供回调时仅写日志）。"""
            logger.info("%s", message)
            if notify is not None:
                notify(message)

        has_session: bool = self.state_path is not None and self.state_path.is_file()
        speak("检测到已保存的登录会话，正在验证…" if has_session else "暂无登录会话，正在打开登录页…")
        page.goto(
            self.settings.app_entry_url if has_session else self.settings.base_url,
            wait_until="domcontentloaded",
        )
        if self.wait_session(page):
            logger.info("登录会话有效，跳过人工登录")
            speak("已检测到登录态，正在读取当前平台登录人…")
            self._report_login_identity(page, speak)
            return True
        if has_session:
            speak("已保存的会话已失效，正在转到登录页…")
            page.goto(self.settings.base_url, wait_until="domcontentloaded")
        if self.auto_fill_credentials(page):
            speak("已自动填充账号密码：请在浏览器中输入图形验证码并点击「登录」")
        else:
            speak("检测到未登录：请在浏览器窗口中完成登录（密码/扫码均可）")
        if not self.wait_for_login(page, timeout_seconds=timeout_seconds):
            return False
        speak("登录成功，正在读取当前平台登录人…")
        self._report_login_identity(page, speak)
        return True

    def _report_login_identity(
        self, page: Page, speak: Callable[[str], None]
    ) -> None:
        """记录当前平台登录人（仅提示与留痕，不阻断流程）。

        与原项目保持一致：登录成功即继续立案，不做身份拦截——「登录人 ≠
        账号库户名」在替他人/代理人立案时本来就正常。这里只把平台页面顶部
        展示的登录人写进日志，便于事后核对"以谁的身份提交"。

        Args:
            page: 已登录的页面对象。
            speak: 面向用户的提示回调。
        """
        name_sel: str = self.settings.selector_map.get(
            "login_user_name", ".fd-pc-first-header .fd-user-name"
        )
        try:
            login_name: str = (
                page.locator(f"{name_sel} >> visible=true").first.inner_text(timeout=5000)
            ).strip()
        except PlaywrightError:
            logger.info("未读到页面顶部登录人区块，跳过登录人记录")
            return
        if not login_name:
            logger.info("页面顶部未显示登录人姓名，跳过登录人记录")
            return
        tail: str = self.settings.account.strip()[-4:]
        speak(f"当前平台登录人：{login_name}（所选账号尾号 {tail}），请自行确认身份无误")

    def verify_logged_identity(
        self, page: Page, notify: Callable[[str], None] | None = None
    ) -> bool | None:
        """核对当前登录人是否就是所选账号（优先读页面顶部登录人区块）。

        判定优先级：
            ① 顶部登录人 `.fd-user-name` 为手机号（含 181*****19 打码）→ 比对末四位；
            ② 顶部登录人为姓名 → 与账号库户名严格比对（避免整页文本里出现
               当事人姓名导致误判为通过）；**代理立案**（律师/代理人/法定代表人）
               登录人本就与原告不同，只记录不拦截；
            ③ 顶部登录人读不到 → 退回「我的」页扫描手机号，仍读不到返回 None。

        Args:
            page: 已登录的页面对象。
            notify: 面向用户的提示回调（界面日志等）。

        Returns:
            True 一致；False 不一致；None 无法确认。
        """
        account: str = self.settings.account.strip()
        if not account:
            return None

        def speak(message: str) -> None:
            """输出核对结论。"""
            logger.info("%s", message)
            if notify is not None:
                notify(message)

        tail: str = account[-4:]
        holder: str = self.settings.account_holder.strip()

        # ① / ② 顶部登录人区块：整页文本会命中当事人姓名，必须只看该节点
        name_sel: str = self.settings.selector_map.get(
            "login_user_name", ".fd-pc-first-header .fd-user-name"
        )
        login_name: str = ""
        try:
            login_name = (
                page.locator(f"{name_sel} >> visible=true").first.inner_text(timeout=5000)
            ).strip()
        except PlaywrightError:
            logger.debug("未读到页面顶部登录人区块：%s", name_sel)
        if login_name:
            masked: list[str] = re.findall(r"1\d{2}\*{4}\d{4}", login_name) or re.findall(
                r"(?<!\d)1[3-9]\d{9}(?!\d)", login_name
            )
            if masked:
                if masked[0].endswith(tail):
                    speak(f"登录人核对通过：顶部登录手机号尾号 {tail}")
                    return True
                speak(
                    f"登录人核对未通过：顶部登录手机号 {masked[0]}，"
                    f"与所选账号尾号 {tail} 不一致"
                )
                return False
            if not holder:
                speak(f"顶部登录人为「{login_name}」，账号库未登记户名，请人工确认身份")
                return None
            if login_name == holder:
                speak(f"登录人核对通过（顶部登录人）：{login_name}")
                return True
            # 代理立案（替他人或单位申请）：登录人本就与原告/户名不同，不按户名拦截
            applicant: str = (self.settings.applicant_type or "").strip()
            if applicant in {"律师", "代理人", "法定代表人"}:
                speak(
                    f"当前登录人为「{login_name}」，代理立案（账号库户名为「{holder}」），"
                    "不按户名比对；请确认其已登记为本案代理人"
                )
                return None
            speak(
                f"登录人核对未通过：顶部登录人为「{login_name}」，"
                f"与所选账号户名「{holder}」不一致"
            )
            return False

        # ③ 退回「我的」页按手机号核对（兼容无顶部登录人区块的页面）
        text: str = ""
        nav: str = self.settings.selector_map.get("my_profile_nav", "text=我的")
        try:
            page.locator(f"{nav} >> visible=true").first.click(timeout=8000)
            page.wait_for_timeout(2500)
            text = page.inner_text("body")
        except PlaywrightError:
            logger.warning("打开「我的」页面失败，改用当前页面文本核对登录人")
            try:
                text = page.inner_text("body")
            except PlaywrightError:
                return None
        phones: list[str] = re.findall(r"1\d{2}\*{4}\d{4}", text) or re.findall(
            r"(?<!\d)1[3-9]\d{9}(?!\d)", text
        )
        if phones:
            if any(phone.endswith(tail) for phone in phones):
                speak(f"登录人核对通过：当前登录手机号尾号 {tail}")
                return True
            speak(
                f"登录人核对未通过：页面显示 {phones[0]}，与所选账号尾号 {tail} 不一致"
            )
            return False
        speak("未能从平台页面读取登录人信息，请在下单前人工确认身份")
        return None

    def wait_for_login(
        self, page: Page, timeout_seconds: int = 300, poll_interval: int = 5
    ) -> bool:
        """轮询等待人工在浏览器窗口中完成登录。

        适用于无人值守场景：无需终端回车确认，检测到登录态即自动继续。
        注意：轮询期间【不主动刷新页面】，避免清空人工正在输入的验证码；
        Playwright 定位器实时查询当前 DOM，登录后的页面跳转会自动反映到
        检测结果中。

        Args:
            page: 当前页面对象。
            timeout_seconds: 最大等待时长（秒），超时返回 False。
            poll_interval: 检测间隔（秒）。

        Returns:
            True 表示登录成功；False 表示超时仍未登录。
        """
        deadline: float = time.monotonic() + timeout_seconds
        next_log_time: float = 0.0
        while time.monotonic() < deadline:
            # 浏览器/页面已被人工关闭时立即终止等待，避免线程空转阻塞界面
            if page.is_closed():
                logger.error("浏览器窗口已被关闭，登录等待终止")
                return False
            if self.is_logged_in(page):
                logger.info("检测到登录成功")
                return True
            now: float = time.monotonic()
            # 日志每 10 秒记录一次，避免日志刷屏
            if now - next_log_time >= 10:
                logger.info(
                    "等待人工登录中（输入验证码请放心操作，页面不会被刷新），剩余 %d 秒…",
                    max(0, int(deadline - now)),
                )
                next_log_time = now
            # 固定间隔检测：Playwright 定位器每次都实时查询当前 DOM，
            # 用户登录后的页面跳转会自动反映到检测结果，无需刷新页面
            page.wait_for_timeout(poll_interval * 1000)
        logger.error("等待登录超时（%d 秒）", timeout_seconds)
        return False
