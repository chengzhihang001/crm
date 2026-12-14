"""立案主流程模块（半自动，依据官方《人民法院在线服务网操作手册》2024年12月版校准）。

向导流程（手册 §3.3.3.1 民事一审在线立案）：
    ① 选择受理法院和申请人类型（系统按登录地定位省份，手动选法院）；
    ② 勾选立案须知 → 下一步；
    ③ 检索并选择立案案由 → 下一步；
    ④ 选择普通立案 / 要素式立案（本工具默认普通立案）；
    ⑤ 上传诉讼材料（带 * 为必传；平台亦提供"在线制作"诉状能力）；
    ⑥ 预览和提交 → 出现"提交成功"页。

人工介入点（合规设计，不绕过任何安全机制）：
    - 登录（自动填充账号密码后，人工输入图形验证码/微信扫码）；
    - 提交前核对，人工在浏览器中点击"提交"（程序轮询"提交成功"检测）。

UI 无关：通过 FlowHooks 上报阶段与等待人工（工作台：Web 界面 + 后台线程，界面按钮/自动轮询）。
容错策略：任何自动化步骤失败时不中断流程，降级为"人工完成该步骤"。
选择器优先取 settings.selector_map 中按省份校准的配置。
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from playwright.sync_api import BrowserContext, Dialog, Error as PlaywrightError
from playwright.sync_api import Locator, Page

from filing.browser import ActivePage, BrowserManager
from filing.hooks import FlowCancelled, FlowHooks, build_stage_names
from filing.models import (
    Agent,
    CaseInfo,
    IdType,
    Party,
    PartyRole,
    PartyType,
)
from filing.settings import FilingSettings as Settings

logger: logging.Logger = logging.getLogger(__name__)

# 十个标准阶段名（GUI 进度条与此对齐）
STAGE_NAMES: tuple[str, ...] = build_stage_names()

# 提交成功页特征文本（手册 §3.3.3.2 图 3-58）
_SUBMIT_SUCCESS_TEXT: str = "提交成功"
# 等待人工提交时的提醒间隔（秒）：流程以用户关闭浏览器窗口为结束条件，
# 不设硬超时；每满该时长在日志里提醒一次「关窗即结束」
_SUBMIT_REMIND_SECONDS: int = 1800
# 立案登记号的常见格式（如"(2026)粤0104民初1234号"）
_REGISTRATION_PATTERN: re.Pattern[str] = re.compile(r"[（(]\d{4}[）)].{1,15}?(民初|民终|执|行初)")

# 案件类型 → 在线立案「选择案件类型」页的入口卡片文本（源自真实页面快照）
_CASE_TYPE_CARD: dict[str, str] = {
    "民事": "民事一审",
    "行政": "行政一审",
    "刑事": "刑事自诉",
    "赔偿": "国家赔偿",
    "执行": "申请执行",
    "破产": "破产申请审查",
}

# 受理法院所在城市 → 立案省份（法院列表按省份过滤，页面默认显示登录地省份；
# 未覆盖的城市降级人工切换。可按业务所在地按需扩充）
_CITY_PROVINCE: dict[str, str] = {
    "北京市": "北京市", "天津市": "天津市", "上海市": "上海市", "重庆市": "重庆市",
    "合肥市": "安徽省", "芜湖市": "安徽省", "蚌埠市": "安徽省", "淮南市": "安徽省",
    "马鞍山市": "安徽省", "淮北市": "安徽省", "铜陵市": "安徽省", "安庆市": "安徽省",
    "黄山市": "安徽省", "滁州市": "安徽省", "阜阳市": "安徽省", "宿州市": "安徽省",
    "六安市": "安徽省", "亳州市": "安徽省", "池州市": "安徽省", "宣城市": "安徽省",
}

# 常见省级行政区前缀（用于剥离法院全称中的省份/直辖市/自治区名：
# 诉状识别常给出「安徽省长丰县人民法院」这类全称，而站点卡片显示短名）
_PROVINCE_PREFIXES: tuple[str, ...] = (
    "北京市", "天津市", "上海市", "重庆市",
    "河北省", "山西省", "辽宁省", "吉林省", "黑龙江省", "江苏省", "浙江省",
    "安徽省", "福建省", "江西省", "山东省", "河南省", "湖北省", "湖南省",
    "广东省", "海南省", "四川省", "贵州省", "云南省", "陕西省", "甘肃省",
    "青海省", "内蒙古自治区", "广西壮族自治区", "西藏自治区",
    "宁夏回族自治区", "新疆维吾尔自治区",
)


def _strip_province_prefix(name: str) -> str:
    """剥离法院名称开头的省级行政区前缀（无前缀时原样返回）。

    Args:
        name: 法院名称（如「安徽省长丰县人民法院」）。

    Returns:
        剥离省级前缀后的名称（如「长丰县人民法院」）。
    """
    for prefix in _PROVINCE_PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix):]
    return name

# 申请人类型 → 受理法院页选项卡片文本（源自真实页面快照）
_APPLICANT_OPTION: dict[str, str] = {
    "当事人": "本人申请",
    "律师": "为他人或公司等组织申请",
    "代理人": "为他人或公司等组织申请",
    "法定代表人": "为他人或公司等组织申请",
}

# 已知的页面遮挡弹窗：弹窗定位 → 其「关闭」按钮候选定位（源自真实页面快照，
# 站点改版后按钮文案可能变化，故按候选顺序逐个尝试）
# 仅点击关闭类按钮，不勾选「不再提醒」等会改动用户站点设置的选项
_BLOCKING_POPUPS: dict[str, tuple[str, ...]] = {
    ".uni-popup.fd-com-layer-zxla": (
        '.uni-popup.fd-com-layer-zxla uni-button >> text="关闭"',
        '.uni-popup.fd-com-layer-zxla uni-button >> text="我知道了"',
        '.uni-popup.fd-com-layer-zxla uni-button >> text="知道了"',
        '.uni-popup.fd-com-layer-zxla uni-button >> text="确定"',
    ),
}

# 申请人类型选项文案候选：站点可能写作「本人申请」「本人（当事人）申请」等变体
_APPLICANT_OPTION_CANDIDATES: dict[str, tuple[str, ...]] = {
    "当事人": ("本人申请", "本人（当事人）申请", "当事人申请", "本人（自然人）申请", "本人"),
    "律师": ("为他人或公司等组织申请", "为他人或单位申请", "替他人申请", "代理申请", "为他人申请"),
    "代理人": ("为他人或公司等组织申请", "为他人或单位申请", "替他人申请", "代理申请"),
    "法定代表人": ("为他人或公司等组织申请", "为他人或单位申请", "替他人申请", "代理申请"),
}

# 网上立案向导步骤条的标题（依次），用于校验页面是否真正进入目标步骤
_WIZARD_STEPS: tuple[str, ...] = (
    "选择受理法院", "阅读须知", "选择立案案由",
    "上传诉讼材料", "完善案件信息", "预览和提交", "提交成功",
)
# 「要素式立案提示」弹窗的识别特征：弹窗按钮文字均含「要素式立案」（部分案由出现）。
# 注意用不带引号的子串匹配：按钮文字存在「选择/不选择要素式立案」「体验/不体验
# 智能识别要素式立案服务」等多种变体，且可能先后连续弹出
_ELEMENT_PROMPT_SEL: str = "uni-button >> text=要素式立案 >> visible=true"
# 弹窗的否定选项按钮（本工具走普通立案，依次尝试点击首个可见项）
_ELEMENT_NEGATIVE_SELS: tuple[str, ...] = (
    "uni-button >> text=不选择要素式立案",
    "uni-button >> text=不接受要素式立案",
    "uni-button >> text=不体验智能识别要素式立案服务",
)


# 完善案件信息页的最长等待（毫秒）：阶段⑧紧随材料页人工确认之后运行，
# 需要给用户留出在浏览器中点「下一步」翻页的时间
_CASE_INFO_WAIT_MS: int = 120_000
# 代理人表单「被代理人」勾选列表异步生成的最长等待（秒）
_CHECKLIST_WAIT_S: float = 8.0
# 站点默认代理人草稿（按登录人生成）的「代理人类型」默认选项：登录人视为原告的工作人员
_DRAFT_DEFAULT_AGENT_TYPE: str = "当事人的近亲属或工作人员"
# 界面代理人类型 → 添加表单 / 草稿表单「代理人类型」下拉的选项文字（095530 / 095538 快照）
_AGENT_TYPE_OPTIONS: dict[str, str] = {
    "律师": "执业律师",
    "法律服务工作者": "基层法律服务工作者",
}


@dataclass
class FilingResult:
    """立案流程执行结果。

    Attributes:
        success: 流程是否走完（含人工提交）。
        submit_success_detected: 页面是否检测到"提交成功"文本。
        registration_number: 提取到的立案登记号（可能为空，需人工核对）。
        receipt_path: 立案回执截图路径。
        manual_steps: 降级为人工完成的步骤名称列表（用于复盘校准选择器）。
        messages: 过程提示信息。
    """

    success: bool
    submit_success_detected: bool = False
    registration_number: str | None = None
    receipt_path: Path | None = None
    manual_steps: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)


class FilingFlow:
    """半自动立案向导流程执行器（按手册六步向导编排，UI 无关）。

    Attributes:
        settings: 全局配置实例。
        case_info: 校验通过的案件信息。
        browser_manager: 浏览器会话管理器。
        hooks: 流程钩子（阶段上报/人工等待，默认 CLI 终端实现）。
    """

    def __init__(
        self, settings: Settings, case_info: CaseInfo, hooks: FlowHooks | None = None
    ) -> None:
        """初始化流程执行器。

        Args:
            settings: 全局配置实例。
            case_info: 校验通过的案件信息。
            hooks: 流程钩子，缺省使用 CLI 终端实现。
        """
        self.settings: Settings = settings
        self.case_info: CaseInfo = case_info
        self.browser_manager: BrowserManager = BrowserManager(settings)
        self.hooks: FlowHooks = hooks if hooks is not None else FlowHooks()
        # 当前阶段序号（1 起）；用于降级时回显同步界面阶段显示
        self._current_stage: int = 0
        # 已留过展开态快照的选择器字段（避免同一选择器重复留快照）
        self._picker_snapshot_done: set[str] = set()

    # ---- 对外主入口 ----

    def run(self) -> FilingResult:
        """执行完整立案向导流程。

        Returns:
            立案执行结果（含提交成功检测与回执路径）。

        Raises:
            RuntimeError: 人工登录等待超时。
            PlaywrightError: 浏览器无法启动等底层异常（页面级差异降级人工，不抛出）。
        """
        result = FilingResult(success=False)

        # 注入浏览器存活探测：人工等待期间（wait_manual）周期检测窗口是否
        # 被用户关闭，关闭即中止流程，避免工作线程无限阻塞、界面永久锁定
        self.hooks.browser_alive = self.browser_manager.is_connected
        with self.browser_manager.session(load_state=True) as (page, _context):
            # 注册浏览器弹窗与新窗口监听（自动确认对话框、记录留痕）
            self._register_page_watchers(page, _context)
            # 立案向导在新标签页中打开：改用动态页面代理，
            # 后续所有步骤自动跟随最新打开的页面，无需感知切换
            page = ActivePage(_context, page)  # type: ignore[assignment]
            self._active_page = page

            # 阶段1：登录保障（自动填凭据 + 轮询检测）
            self._announce(1)
            self._ensure_login(page)

            # 阶段3：进入"在线立案"模块并选择案件类型入口
            self._announce(3)
            self._open_online_filing(page, result)
            # 阶段4：选择受理法院与申请人类型
            self._announce(4)
            self._select_court_and_applicant(page, result)
            # 阶段5：勾选立案须知 → 下一步
            self._announce(5)
            self._accept_notice(page, result)
            # 阶段6：检索并选择立案案由 → 下一步
            self._announce(6)
            self._select_cause(page, result)
            # 阶段7：选择普通立案方式
            self._announce(7)
            self._choose_normal_filing(page, result)
            # 阶段8：上传诉讼材料
            self._announce(8)
            self._upload_materials(page, result)
            # 阶段8（续）：完善案件信息（标的金额自动填，当事人信息人工补全）
            self._complete_case_info(page, result)

            # 阶段9：等待人工在浏览器核对并点击提交（轮询"提交成功"）
            self._announce(9, "请在浏览器中核对并点击「提交」；办完后续页面后关闭浏览器窗口即结束")
            # 进入预览页时登录态必然有效：先落盘会话，之后用户手动关窗也不会丢登录
            try:
                self.browser_manager.save_session(_context)
            except Exception as error:  # 会话保存失败不影响立案流程
                logger.warning("保存登录会话失败：%s", error)
            self._wait_manual_submit(page, result)

            # 阶段10：抓取提交结果并归档（浏览器已被用户关闭时不再截图）
            self._announce(10)
            if self._browser_alive():
                self._capture_result(page, result)
            if result.submit_success_detected:
                self.hooks.on_submit_success()
                # 再保存一次登录会话（页面可能已刷新登录凭据）
                try:
                    self.browser_manager.save_session(_context)
                except Exception as error:  # 会话保存失败不影响立案结果
                    logger.warning("提交成功后保存登录会话失败：%s", error)
                # 立案成功：浏览器保持打开，由用户办完平台后续页面；关闭窗口即归档
                self._hold_browser_open(_context)

        result.success = True
        self.hooks.on_done(True, "立案流程执行完毕，请在平台「我的立案」中确认后续审核进展。")
        logger.info("立案流程执行完毕：%s", result)
        return result

    # ---- 内部通用辅助 ----

    def _announce(self, index: int, detail: str = "") -> None:
        """播报阶段进度并记录当前阶段序号（供降级时回显同步）。

        Args:
            index: 阶段序号（1 起）。
            detail: 附加说明（显示在界面阶段栏括号内）。
        """
        self._current_stage = index
        self.hooks.on_stage(index, STAGE_NAMES[index - 1], detail)

    def _register_page_watchers(self, page: Page, context: BrowserContext) -> None:
        """注册浏览器对话框与新窗口监听。

        处理策略：
        - JS 原生对话框（alert/confirm/beforeunload）：自动点「确定」避免流程
          卡死，内容写入日志与界面日志区留痕，便于事后核查；
        - 新窗口/新标签页：自动为新页面挂载同样的对话框处理，并在界面提示
          人工留意（当前流程操作目标仍为主页面）。

        Args:
            page: 主页面对象。
            context: 浏览器上下文（用于监听后续新开的页面）。
        """

        def _handle_dialog(dialog: Dialog) -> None:
            """自动接受对话框并记录内容（留痕不盲目）。"""
            logger.info("浏览器对话框已自动确认（%s）：%s", dialog.type, dialog.message)
            self.hooks.log(f"浏览器弹窗已自动点「确定」（{dialog.type}）：{dialog.message[:80]}")
            try:
                dialog.accept()
            except PlaywrightError:
                logger.warning("对话框确认失败（可能已被页面自行关闭）")

        def _on_new_page(new_page: Page) -> None:
            """新开页面自动挂载对话框处理并提示（操作目标已由代理自动跟随）。"""
            logger.info("检测到新窗口/标签页，操作目标已切换：%s", new_page.url)
            self.hooks.log("检测到新窗口/标签页，后续操作已自动跟随新窗口")
            new_page.on("dialog", _handle_dialog)

        page.on("dialog", _handle_dialog)
        context.on("page", _on_new_page)

    def _stage(self, index: int, detail: str = "") -> None:
        """上报阶段变化（GUI 进度条联动）。

        Args:
            index: 阶段序号（1 起）。
            detail: 附加说明。
        """
        self.hooks.on_stage(index, STAGE_NAMES[index - 1], detail)

    def _selector(self, key: str, default: str) -> str:
        """获取选择器：优先取按省份校准的 selector_map 配置。

        Args:
            key: selector_map 键名（见各步骤注释）。
            default: 默认选择器（空串表示未校准、直接降级人工）。

        Returns:
            实际生效的选择器字符串。
        """
        return self.settings.selector_map.get(key, default)

    def _settle(self, page: Page, extra_wait: float = 1.5) -> None:
        """等待当前页面加载稳定：网络空闲 + 「加载中」提示消失。

        向导页面为 uni-app 异步渲染，点击跳转后表单并非立即可见；
        操作或截图前先稳定，避免拿到的还是空壳页面。

        Args:
            page: 当前页面对象（可为动态代理）。
            extra_wait: 稳定判定后再额外等待的秒数。
        """
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except PlaywrightError:
            pass  # SPA 长轮询可能一直不空闲，超时忽略
        try:
            page.wait_for_selector("text=加载中", state="hidden", timeout=8_000)
        except PlaywrightError:
            pass  # 无「加载中」提示或超时，继续
        page.wait_for_timeout(int(extra_wait * 1000))
        self._dismiss_popups(page)

    def _dismiss_popups(self, page: Page) -> None:
        """关闭已知的页面遮挡弹窗（仅点击其「关闭」按钮）。

        部分操作（如选中法院）会触发站点提示弹窗，遮罩层会拦截后续点击；
        此处只处理 _BLOCKING_POPUPS 中已校准的弹窗，未知弹窗保持原样。
        注意：弹窗外层容器尺寸为零（内容为固定定位），可见性须以「关闭」按钮判定。

        Args:
            page: 当前页面对象（可为动态代理）。
        """
        for popup_sel, close_sels in _BLOCKING_POPUPS.items():
            for close_sel in close_sels:
                try:
                    if page.locator(f"{close_sel} >> visible=true").count() == 0:
                        continue
                    page.locator(close_sel).first.click(timeout=3000)
                    logger.info("已关闭遮挡弹窗：%s（按钮：%s）", popup_sel, close_sel)
                    page.wait_for_timeout(500)
                    break
                except PlaywrightError:
                    logger.warning("遮挡弹窗关闭失败：%s（按钮：%s）", popup_sel, close_sel)

    def _current_wizard_step(self, page: Page) -> str:
        """读取向导步骤条中「进行中」步骤的标题。

        步骤条结构：7 个步骤项与 7 个标题按序一一对应，进行中的步骤项带
        uni-steps_active 标记，已完成的步骤项标记会被替换为对勾（无该类名）。

        Args:
            page: 当前页面对象（可为动态代理）。

        Returns:
            进行中的步骤标题；步骤条不存在或读取失败时返回空串。
        """
        try:
            return page.evaluate(
                """
                () => {
                    const items = document.querySelectorAll('.uni-steps__row-line-item');
                    const titles = document.querySelectorAll('.uni-steps__row-title');
                    for (let i = 0; i < items.length; i++) {
                        if (items[i].querySelector('.uni-steps_active')) {
                            return titles[i] ? titles[i].textContent.trim() : '';
                        }
                    }
                    return '';
                }
                """
            )
        except PlaywrightError:
            return ""

    def _wait_wizard_step(self, page: Page, title: str, timeout_ms: int = 15_000) -> bool:
        """等待向导进入指定步骤（以步骤条「进行中」标题为准）。

        Args:
            page: 当前页面对象。
            title: 目标步骤标题（_WIZARD_STEPS 之一）。
            timeout_ms: 最长等待毫秒数。

        Returns:
            True 表示已进入目标步骤；False 表示超时仍未进入。
        """
        waited: int = 0
        while waited <= timeout_ms:
            if self._current_wizard_step(page) == title:
                return True
            page.wait_for_timeout(500)
            waited += 500
        return False

    def _answer_element_filing_prompt(self, page: Page) -> bool:
        """处理「要素式立案提示」弹窗（部分案由点击须知「下一步」后连续弹出）。

        站点对 33/52 类案由提供要素式示范文本，会先后弹出多个确认弹窗
        （如「选择/不选择要素式立案」「体验/不体验智能识别要素式立案服务」）。
        本工具走普通立案（上传自有起诉状），默认点击各弹窗的否定选项，
        可通过 selector_map 的 element_filing_choice 覆盖为其他选项。

        Args:
            page: 当前页面对象。

        Returns:
            True 表示出现过提示并已成功点击选项；False 表示未出现提示。
        """
        override: str = self._selector("element_filing_choice", "")
        handled: bool = False
        for _ in range(4):  # 弹窗可能连续出现多个变体，最多连点 4 次
            if page.locator(_ELEMENT_PROMPT_SEL).count() == 0:
                break
            choice_sel: str = override or next(
                (
                    sel
                    for sel in _ELEMENT_NEGATIVE_SELS
                    if page.locator(f"{sel} >> visible=true").count() > 0
                ),
                "",
            )
            if not choice_sel:
                # 提示在但否定选项尚未渲染，稍候重试
                page.wait_for_timeout(500)
                continue
            try:
                btn = page.locator(choice_sel).first
                label: str = btn.inner_text().strip() or choice_sel
                btn.click(timeout=5000)
            except PlaywrightError:
                logger.warning("要素式立案提示点击选项失败：%s", choice_sel)
                break
            logger.info("已处理要素式立案提示，选择「%s」", label)
            handled = True
            page.wait_for_timeout(800)
        return handled

    def _bring_front(self, page: Page | None) -> None:
        """把浏览器窗口前置，确保人工复核时用户能直接看到页面。

        注意：bring_to_front 必须在工作线程调用（界面线程禁止操作 Playwright）。

        Args:
            page: 当前页面对象（可为动态代理，None 时忽略）。
        """
        if page is None:
            return
        try:
            page.bring_to_front()
        except PlaywrightError as error:
            logger.warning("浏览器窗口前置失败：%s", error)

    def _degrade(
        self,
        result: FilingResult,
        step_name: str,
        prompt: str,
        done_check: Callable[[], bool] | None = None,
    ) -> None:
        """步骤降级：记录人工步骤、保存诊断快照并等待人工完成。

        Args:
            result: 流程结果 accumulator。
            step_name: 步骤名称（用于复盘校准）。
            prompt: 给用户的操作指引。
            done_check: 人工步骤的自动完成探测（返回 True 即自动继续，无需人工
                点击「已完成，继续」）；None 表示只能由人工确认放行。
        """
        result.manual_steps.append(step_name)
        # 回显同步：在界面阶段栏标注当前阶段正等待人工，避免两侧进度显示不一致
        if self._current_stage:
            self.hooks.on_stage(
                self._current_stage,
                STAGE_NAMES[self._current_stage - 1],
                f"等待人工：{step_name}",
            )
        # 降级留痕：自动保存当前页面 HTML + 截图，供事后校准 selector_map
        self._snapshot_current(step_name)
        # 弹窗提醒前先把浏览器窗口前置，方便用户直接复核
        self._bring_front(getattr(self, "_active_page", None))
        self.hooks.done_check = done_check
        try:
            self.hooks.wait_manual(prompt)
        finally:
            self.hooks.done_check = None

    def _snapshot_current(self, tag: str) -> None:
        """保存当前活跃页面的 HTML 与整页截图到诊断目录。

        用途：步骤降级时自动采集真实页面结构，据此校准 selector_map，
        逐步提升自动化率。快照目录：output/diagnostics/。

        Args:
            tag: 快照标识（取步骤名称，用于文件命名）。
        """
        page = getattr(self, "_active_page", None)
        if page is None:
            return
        try:
            # 快照前先等页面稳定，确保拍到已渲染的真实表单
            self._settle(page)
            diag_dir: Path = self.settings.output_dir / "diagnostics"
            diag_dir.mkdir(parents=True, exist_ok=True)
            stamp: str = time.strftime("%H%M%S")
            safe_tag: str = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", tag)[:30]
            html_path: Path = diag_dir / f"{stamp}_{safe_tag}.html"
            html_path.write_text(page.content(), encoding="utf-8")
            shot_path: Path = diag_dir / f"{stamp}_{safe_tag}.png"
            page.screenshot(path=str(shot_path), full_page=True)
            logger.info("已保存降级快照：%s", html_path.name)
            self.hooks.log(f"已保存页面快照：diagnostics/{html_path.name}")
        except PlaywrightError:
            logger.warning("保存降级快照失败（页面可能已关闭）", exc_info=True)

    def _quiet_click(self, page: Page, selector: str, timeout_ms: int) -> bool:
        """静默尝试点击（失败不记日志，用于多方案依次探测）。

        Args:
            page: 当前页面对象。
            selector: 目标选择器。
            timeout_ms: 等待超时（毫秒）。

        Returns:
            是否点击成功。
        """
        try:
            page.locator(selector).first.click(timeout=timeout_ms)
            return True
        except PlaywrightError:
            return False

    def _try_click(self, page: Page, selector: str, timeout_ms: int = 10_000) -> bool:
        """尝试点击指定选择器元素。

        Args:
            page: 当前页面对象。
            selector: 目标选择器（空串直接返回 False）。
            timeout_ms: 等待超时（毫秒）。

        Returns:
            是否点击成功。
        """
        if not selector:
            return False
        try:
            page.locator(selector).first.click(timeout=timeout_ms)
            return True
        except PlaywrightError:
            logger.warning("点击失败：%s", selector, exc_info=True)
            return False

    # ---- 向导各步骤 ----

    def _ensure_login(self, page: Page) -> None:
        """确保登录态可用；优先复用已保存会话，未登录时填充凭据并等待人工验证码/扫码。

        Args:
            page: 当前页面对象。

        Raises:
            RuntimeError: 人工登录等待超时。
        """
        if not self.browser_manager.ensure_logged_in(page, timeout_seconds=300):
            raise RuntimeError("等待人工登录超时（300 秒），立案流程终止")

    def _open_online_filing(self, page: Page, result: FilingResult) -> None:
        """进入左侧导航"在线立案"模块并点击案件类型入口（如民事一审）。

        selector_map 键：online_filing_nav（导航）、filing_case_type（案件类型入口卡片）。
        成功标准：案件类型选择页出现且入口卡片被点击，不满足则诚实降级。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        nav_selector: str = self._selector("online_filing_nav", "text=在线立案")
        card_text: str = _CASE_TYPE_CARD.get(self.case_info.case_type.value, "")
        type_selector: str = self._selector(
            "filing_case_type", f"text={card_text}" if card_text else ""
        )
        if not self._try_click(page, nav_selector):
            self._degrade(
                result, "进入在线立案模块",
                "请人工在左侧导航进入「在线立案」模块，完成后确认。",
            )
            return
        # 等待「选择案件类型」页出现（向导在新标签页打开时由动态代理自动跟随）
        try:
            page.wait_for_selector("text=选择案件类型", timeout=15_000)
        except PlaywrightError:
            logger.warning("未检测到「选择案件类型」页面（可能已人工跳过）")
        if not (type_selector and self._try_click(page, type_selector, timeout_ms=15_000)):
            self._degrade(
                result, "选择案件类型入口",
                f"请人工在「选择案件类型」页点击「{card_text or self.case_info.case_type.value}」"
                "立案入口，完成后确认。",
            )
            return
        logger.info("已进入在线立案模块并点击入口卡片（%s）", card_text)

    def _resolve_city(self) -> str:
        """推断受理法院所在城市（用于点击法院列表的城市页签）。

        兼容带省级前缀的全称写法（如「安徽省合肥市瑶海区人民法院」）。

        Returns:
            城市名称；无法推断时返回空串。
        """
        short_name: str = _strip_province_prefix(self.case_info.court_name)
        for city in _CITY_PROVINCE:
            if city in short_name:
                return city
        return ""

    def _resolve_province(self) -> str:
        """推断受理法院所属省份（用于切换法院列表的省份过滤）。

        优先级：selector_map 显式配置（court_province）> 法院名省级前缀 >
        城市前缀推断表。

        Returns:
            省份名称；无法推断时返回空串（保持页面默认省份）。
        """
        configured: str = self._selector("court_province", "")
        if configured:
            return configured
        # 全称自带省级前缀时直接识别（如「安徽省长丰县人民法院」→ 安徽省）
        raw_name: str = self.case_info.court_name
        for prefix in _PROVINCE_PREFIXES:
            if raw_name.startswith(prefix):
                return prefix
        for city, province in _CITY_PROVINCE.items():
            if city in raw_name:
                return province
        return ""

    def _court_name_candidates(self) -> tuple[str, ...]:
        """由法院全称生成从长到短的候选匹配名（逐级剥离省/市前缀）。

        站点法院卡片常显示不含省份（甚至不含城市）的短名，精确匹配全称
        会失败，因此按候选序列逐级放宽（如「安徽省长丰县人民法院」→
        「长丰县人民法院」）。

        Returns:
            候选名元组（去重、原序）。
        """
        names: list[str] = [self.case_info.court_name]
        stripped: str = _strip_province_prefix(self.case_info.court_name)
        if stripped and stripped not in names:
            names.append(stripped)
        for city in _CITY_PROVINCE:
            if stripped.startswith(city):
                core: str = stripped[len(city):]
                if core and core not in names:
                    names.append(core)
                break
        return tuple(names)

    def _click_court_option(self, page: Page, timeout_ms: int = 3000) -> bool:
        """按候选名序列点选法院卡片：精确匹配优先，逐级放宽为包含匹配。

        Args:
            page: 当前页面对象。
            timeout_ms: 首个选择器的等待超时（毫秒），后续用短超时快速尝试。

        Returns:
            True 表示成功点击到法院卡片。
        """
        candidates: tuple[str, ...] = self._court_name_candidates()
        for index, name in enumerate(candidates):
            # 首个候选保留原超时（兼容列表慢加载），其余快速尝试
            timeout: int = timeout_ms if index == 0 else 1500
            for sel in (f'text="{name}"', f"text={name}"):
                if self._quiet_click(page, sel, timeout):
                    return True
        return False

    def _current_province(self, page: Page) -> str:
        """读取法院列表页当前选中的省份。

        Args:
            page: 当前页面对象（可为动态代理）。

        Returns:
            当前省份文本；读取失败返回空串。
        """
        try:
            return page.locator(
                self._selector("province_current", ".fd-province-box .uni-select__input-text")
            ).first.inner_text(timeout=3000).strip()
        except PlaywrightError:
            return ""

    def _switch_province(self, page: Page, province: str) -> bool:
        """切换法院列表省份（uni-data-select 下拉：触发 → 点选可见项 → 回读校验）。

        注意：页面顶部导航栏另有一个「地区」选择器（uni-picker，含隐藏的
        uni-picker-item 节点），与本控件无关；本控件展开后的选项为
        .uni-select__selector-item，必须限定在 .fd-province-box 内定位。

        Args:
            page: 当前页面对象（可为动态代理）。
            province: 目标省份名称（精确匹配）。

        Returns:
            切换后当前省份是否等于目标省份。
        """
        trigger: str = self._selector("province_dropdown", ".fd-province-box .uni-select__input-box")
        option_sel: str = self._selector(
            "province_option", f'.fd-province-box .uni-select__selector-item >> text="{province}"'
        )
        try:
            # 下拉未展开时才点击触发器（避免再次点击把已展开的下拉收起）
            if page.locator(".fd-province-box .uni-select__selector-item >> visible=true").count() == 0:
                page.locator(trigger).first.click(timeout=5000)
            # 等待目标省份项在展开的下拉中变为可见（列表可滚动，位于可视区外也可）
            page.wait_for_selector(option_sel, state="visible", timeout=6000)
            page.locator(option_sel).first.click(timeout=5000)
        except PlaywrightError:
            logger.warning("省份下拉切换失败：%s", province, exc_info=True)
            return False
        # 回读校验：等控件显示文本更新为目标省份
        deadline: float = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if self._current_province(page) == province:
                logger.info("已切换法院省份：%s", province)
                return True
            page.wait_for_timeout(300)
        logger.warning("省份切换后校验不一致：当前=%s 目标=%s",
                       self._current_province(page) or "未知", province)
        return False

    def _select_applicant_type(self, page: Page) -> bool:
        """选择申请人类型（本人申请 / 为他人或公司等组织申请 等）。

        选法院后站点可能弹出提示框遮挡，且不同账号类型下的选项文案存在变体，
        因此按「配置的精确选择器 → 文案候选」顺序逐个点击，并回读选中态确认。
        必须确认选中成功，避免静默跳过导致以错误身份立案。

        Args:
            page: 当前页面对象（可为动态代理）。

        Returns:
            是否成功选中申请人类型。
        """
        value: str = self.case_info.applicant_type.value
        candidates: list[str] = []
        override: str = self.settings.selector_map.get("applicant_type", "")
        if override:
            candidates.append(override)
        mapped: str = _APPLICANT_OPTION.get(value, "")
        if mapped:
            candidates.append(mapped)
        for text in _APPLICANT_OPTION_CANDIDATES.get(value, ()):
            if text not in candidates:
                candidates.append(text)

        for candidate in candidates:
            # 配置项按原样使用；纯文案候选包成 text="..." 精确匹配
            selector: str = candidate if candidate.startswith((".", "#", "[", "text=")) else f'text="{candidate}"'
            try:
                if page.locator(f"{selector} >> visible=true").count() == 0:
                    logger.debug("申请人类型候选未出现在页面：%s", candidate)
                    continue
                locator = page.locator(selector).first
                locator.click(timeout=4000)
                page.wait_for_timeout(400)
            except PlaywrightError:
                logger.warning("申请人类型选项点击失败：%s", candidate)
                continue
            state: bool | None = self._option_selected(locator)
            if state is False:
                logger.warning("申请人类型选项点击后未呈现选中态：%s", candidate)
                continue
            logger.info(
                "已选择申请人类型：%s（%s）",
                candidate,
                "已确认选中" if state else "未读到选中态标记，按点击成功处理",
            )
            return True
        logger.warning("申请人类型全部候选均未命中：%s", candidates)
        return False

    @staticmethod
    def _option_selected(locator: Locator) -> bool | None:
        """回读单选项是否处于选中态。

        兼容 uni-app 的 `.uni-radio-input-checked` / `.uni-checkbox-input-checked`
        类名、`aria-checked`、以及祖先节点上的 active/selected 标记。

        Args:
            locator: 已点击的选项元素定位器。

        Returns:
            True 选中；False 未选中；None 无任何可判定标记。
        """
        try:
            probe = locator.evaluate(
                "el => {"
                "  const nodes = [el, el.parentElement, el.closest('.uni-radio-group, .uni-radio, uni-view')];"
                "  for (const node of nodes) {"
                "    if (!node) continue;"
                "    const cls = node.className ? String(node.className) : '';"
                "    const aria = node.getAttribute && node.getAttribute('aria-checked');"
                "    if (aria === 'true') return true;"
                "    if (/checked|active|selected/i.test(cls)) return true;"
                "    const box = node.querySelector && node.querySelector('.uni-radio-input, .uni-checkbox-input');"
                "    if (box && /checked/i.test(String(box.className || ''))) return true;"
                "  }"
                "  return null;"
                "}"
            )
        except PlaywrightError:
            return None
        return bool(probe) if probe is not None else None

    def _select_court_and_applicant(self, page: Page, result: FilingResult) -> None:
        """步骤①：选择受理法院（省份切换 + 检索点选）与申请人类型 → 下一步。

        selector_map 键：court_search_input（法院检索框）、court_search_btn（搜索按钮）、
        court_option（候选法院项）、applicant_type（申请人类型选项）、
        province_dropdown / province_option（省份下拉）。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        self._settle(page)
        court_name: str = self.case_info.court_name
        court_input_sel: str = self._selector(
            "court_search_input", ".fd-input-search-box input.uni-input-input"
        )
        search_btn_sel: str = self._selector("court_search_btn", '.fd-input-search-box uni-button >> text="搜索"')
        # 搜索框用最短候选名填充（站点按短名索引，全称可能搜不到）
        search_keyword: str = self._court_name_candidates()[-1]
        try:
            # 法院列表按省份过滤：案件法院与页面默认省份不一致时自动切换
            province: str = self._resolve_province()
            if province and self._current_province(page) != province:
                if not self._switch_province(page, province):
                    self._degrade(
                        result, "选择受理法院与申请人类型",
                        f"请人工将法院省份切换为「{province}」，选择法院「{court_name}」"
                        "与申请人类型后点击「下一步」，完成后确认。",
                    )
                    return
                self._settle(page)
            # 法院列表为「省份 → 城市页签 → 法院卡片」三级：依次尝试
            # ① 当前卡片列表（候选名模糊匹配）→ ② 切城市页签 → ③ 关键字搜索
            found: bool = self._click_court_option(page, 3000)
            city: str = self._resolve_city()
            if not found and city:
                if self._quiet_click(
                    page, f'.fd-city-container .fd-city-item >> text="{city}"', 4000
                ):
                    page.wait_for_timeout(1000)
                    found = self._click_court_option(page, 4000)
                    if found:
                        logger.info("已通过城市页签「%s」定位法院", city)
            if not found:
                box = page.locator(court_input_sel).first
                box.fill(search_keyword)
                page.wait_for_timeout(600)
                if not self._quiet_click(page, search_btn_sel, 4000):
                    box.press("Enter")
                self._settle(page)
                found = self._click_court_option(page, 6000)
                if found:
                    logger.info("已通过关键字搜索「%s」定位法院", search_keyword)
            if not found:
                self._degrade(
                    result, "选择受理法院与申请人类型",
                    f"未自动找到法院「{court_name}」（当前省份：{self._current_province(page) or '未知'}）。"
                    "请人工选择法院与申请人类型后点击「下一步」，完成后确认。",
                )
                return
            logger.info("已选择受理法院：%s", court_name)
            # 选中法院后站点可能弹出提示框遮挡页面：等页面稳定并关闭已知弹窗
            self._settle(page)
            # 申请人类型：必须确认选中，未选中不得进入下一步（否则会以错误身份立案）
            applicant_ok: bool = self._select_applicant_type(page)
            if not applicant_ok:
                # 常见原因是选中法院后弹出的提示框遮挡：关闭弹窗后重试一次
                self._dismiss_popups(page)
                page.wait_for_timeout(800)
                applicant_ok = self._select_applicant_type(page)
            if not applicant_ok:
                self._degrade(
                    result, "选择受理法院与申请人类型",
                    f"已自动选择法院「{court_name}」，但未能选中申请人类型"
                    f"「{self.case_info.applicant_type.value}」。"
                    "请人工在页面上选择申请人类型后点击「下一步」，完成后确认。",
                )
                return
            # 进入下一步（阅读须知）
            page.wait_for_timeout(500)
            clicked: bool = self._try_click(
                page, self._selector("next_btn", "text=下一步"), timeout_ms=8000
            )
            if clicked:
                logger.info("受理法院页已点击「下一步」")
            # 回读校验：未真正进入「阅读须知」说明下一步未生效（多为弹窗拦截），
            # 此时继续执行后续步骤会连环失败，故直接降级并留快照
            if not self._wait_wizard_step(page, "阅读须知", 10_000):
                self._degrade(
                    result, "选择受理法院与申请人类型",
                    f"已选择法院「{court_name}」与申请人类型，但页面未进入「阅读须知」"
                    f"（当前步骤：{self._current_wizard_step(page) or '未知'}）。"
                    "请人工核对后点击「下一步」，完成后确认。",
                )
            return
        except PlaywrightError:
            logger.warning("自动选择法院/申请人类型失败，降级为人工", exc_info=True)
        self._degrade(
            result, "选择受理法院与申请人类型",
            f"请人工选择受理法院「{court_name}」与申请人类型"
            f"「{self.case_info.applicant_type.value}」，完成后确认。",
        )

    def _accept_notice(self, page: Page, result: FilingResult) -> None:
        """步骤②：勾选「已阅读同意立案须知内容」并点击"下一步"。

        selector_map 键：notice_checkbox（须知勾选框文字）、next_btn（下一步按钮）。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        self._settle(page)
        # 勾选框为 uni-label（非原生 input）：点击其文字即可勾选
        notice_sel: str = self._selector(
            "notice_checkbox", 'uni-label.uni-label-pointer >> text="已阅读同意立案须知内容"'
        )
        # 下一步为 uni-button（非原生控件）：未勾选时带 disabled 属性
        next_sel: str = self._selector("next_btn", '.fd-com-btn-container uni-button >> text="下一步"')
        try:
            page.locator(notice_sel).first.click(timeout=8000)
            page.wait_for_timeout(500)
            next_btn = page.locator(next_sel).first
            if next_btn.get_attribute("disabled") is not None:
                # 点击文字未生效时，改点勾选框本体
                page.locator(".uni-checkbox-wrapper >> visible=true").first.click(timeout=3000)
                page.wait_for_timeout(500)
            # 功能性校验：「下一步」解除禁用才说明确实勾选成功
            if next_btn.get_attribute("disabled") is not None:
                self._degrade(
                    result, "勾选立案须知",
                    "未能自动勾选立案须知。请人工勾选「已阅读同意立案须知内容」"
                    "并点击「下一步」，完成后确认。",
                )
                return
            next_btn.click(timeout=8000)
            logger.info("已勾选立案须知并点击「下一步」")
        except PlaywrightError:
            logger.warning("自动勾选须知失败，降级为人工", exc_info=True)
            self._degrade(
                result, "勾选立案须知",
                "请人工勾选「已阅读同意立案须知内容」并点击「下一步」，完成后确认。",
            )
            return
        # 校验页面是否真正翻页：部分案由会先弹出「要素式立案提示」阻断跳转
        self._answer_element_filing_prompt(page)
        # 站点在须知与案由之间设有「请选择立案方式」页（未准备诉状/已准备诉状）：
        # 本工具自行生成并上传起诉状，选择「已准备诉状」
        if not self._wait_wizard_step(page, "选择立案案由", timeout_ms=6_000):
            self._choose_prepared_complaint(page)
        if not self._wait_wizard_step(page, "选择立案案由"):
            current: str = self._current_wizard_step(page) or "未知页面"
            self._degrade(
                result, "勾选立案须知",
                f"点击「下一步」后页面未进入「选择立案案由」（当前停留在「{current}」）。"
                "请人工处理后点击「下一步」，完成后确认。",
            )

    def _choose_prepared_complaint(self, page: Page) -> bool:
        """处理「请选择立案方式」页：点击「已准备诉状」卡片。

        该页位于须知与案由之间：未准备诉状 → 站点辅助在线生成诉状；
        已准备诉状 → 上传自有起诉状并由站点识别回填。本工具自行生成
        起诉状文档，固定选择「已准备诉状」。

        selector_map 键：prepared_complaint_option（已准备诉状卡片）。

        Args:
            page: 当前页面对象。

        Returns:
            True 表示已点击该卡片（或页面已不在本页）；False 表示处理失败。
        """
        prepared_sel: str = self._selector(
            "prepared_complaint_option", '.fd-lafs-container .fd-item:has-text("已准备诉状")'
        )
        for _ in range(10):
            if self._current_wizard_step(page) == "选择立案案由":
                return True
            try:
                card = page.locator(f"{prepared_sel} >> visible=true")
                if card.count() > 0:
                    card.first.click(timeout=5000)
                    logger.info("已选择立案方式：「已准备诉状」")
                    page.wait_for_timeout(800)
                    # 选择后站点可能再弹确认提示，顺手处理
                    self._answer_element_filing_prompt(page)
                    return True
            except PlaywrightError:
                logger.warning("点击「已准备诉状」卡片失败", exc_info=True)
                return False
            page.wait_for_timeout(500)
        return False

    def _select_cause(self, page: Page, result: FilingResult) -> None:
        """步骤⑥：在树形下拉（uni-data-tree）中选择立案案由，点击"下一步"。

        站点案由为多级树且选项异步渲染：点开输入框后，优先直接点选精确匹配
        的案由项；根级仅有分类时，改在弹窗搜索框输入案由过滤后点选。选中后
        输入框 selected-area 文本应变更为案由，以此作为选择成功的依据。

        selector_map 键：cause_input（案由下拉框）、cause_search_input（弹窗
        搜索框）、cause_option（候选案由项）、next_btn（下一步按钮）。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        self._settle(page)
        # 先校验确实位于案由页，避免页面未翻页时误报进入本阶段
        if not self._wait_wizard_step(page, "选择立案案由"):
            current: str = self._current_wizard_step(page) or "未知页面"
            self._degrade(
                result, "选择立案案由",
                f"页面未进入「选择立案案由」（当前停留在「{current}」），请人工处理后确认。",
            )
            return
        cause_text: str = self.case_info.cause_of_action
        cause_input: str = self._selector("cause_input", ".uni-data-tree-input")
        # 选项限定在弹窗内：站点案由为多级树，搜索过滤后再精确点选
        option_sel: str = self._selector(
            "cause_option", f'.uni-data-tree-dialog .fd-item:has-text("{cause_text}")'
        )
        search_sel: str = self._selector(
            "cause_search_input", ".uni-data-tree-dialog .fd-search-input input"
        )
        next_sel: str = self._selector(
            "next_btn", '.fd-com-btn-container uni-button >> text="下一步"'
        )
        try:
            # 点开树形下拉（选项列表此时才异步渲染）
            page.locator(f"{cause_input} >> visible=true").first.click(timeout=8000)
            page.wait_for_timeout(800)
            if page.locator(".uni-data-tree-dialog >> visible=true").count() == 0:
                raise PlaywrightError("案由下拉弹窗未出现")
            clicked: bool = False
            for attempt in range(2):
                opt = page.locator(f"{option_sel} >> visible=true")
                if opt.count() > 0:
                    opt.first.click(timeout=5000)
                    clicked = True
                    break
                if attempt == 0:
                    # 首轮未命中：在弹窗搜索框输入案由过滤（多级树根级只有分类）
                    try:
                        page.locator(f"{search_sel} >> visible=true").first.fill(
                            cause_text, timeout=5000
                        )
                    except PlaywrightError:
                        logger.info("案由弹窗无搜索框，跳过过滤策略")
                page.wait_for_timeout(1000)
            if not clicked:
                raise PlaywrightError(f"案由弹窗中未出现选项「{cause_text}」（已尝试搜索过滤）")
            page.wait_for_timeout(800)
            # 功能性校验：输入框选中区文本应已变为案由
            area = page.locator(f"{cause_input} .selected-area").first
            if cause_text not in (area.inner_text() or ""):
                raise PlaywrightError("点选后下拉框选中区未显示案由（可能误点父级分类）")
            if self._try_click(page, next_sel):
                logger.info("已选择案由并点击「下一步」：%s", cause_text)
                self._answer_element_filing_prompt(page)
                return
        except PlaywrightError:
            logger.warning("自动选择案由失败，降级为人工", exc_info=True)
        self._degrade(
            result, "选择立案案由",
            f"请人工在下拉框中选择案由「{cause_text}」，点击「下一步」，完成后确认。",
        )

    def _complete_case_info(self, page: Page, result: FilingResult) -> None:
        """完善案件信息页：自动填写标的金额；当事人草稿自动补全，失败转人工。

        站点会自行 OCR 上传的起诉状并生成当事人草稿（常缺住址、联系电话等），
        与案件档案同名的草稿自动点开「编辑」补空字段（见 _complete_party_draft）；
        无草稿的当事人自动添加，失败的留快照转人工核对。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        if not self._wait_wizard_step(page, "完善案件信息", timeout_ms=_CASE_INFO_WAIT_MS):
            # 不再静默跳过：留快照供校准，并明确转人工，避免用户误以为步骤已执行
            current: str = self._current_wizard_step(page) or "未知"
            logger.warning(
                "未检测到「完善案件信息」页（步骤条当前：%s），留快照并转人工", current
            )
            self._snapshot_current("完善案件信息_步骤未定位")
            self._degrade(
                result, "完善案件信息",
                f"程序未能自动定位「完善案件信息」页（步骤条当前：{current}）。"
                "请人工填写标的额并核对/补全当事人信息，点击「下一步」进入预览和提交页后确认继续。",
            )
            return
        self._settle(page)
        amount: float = self.case_info.lawsuit_amount
        filled: bool = False
        if amount > 0:
            # 候选定位依次尝试：标的信息区块内的输入框 / 占位文本为"请输入"的输入框
            amount_sels: tuple[str, ...] = (
                'uni-view.uni-section:has-text("标的信息") input >> visible=true',
                'uni-view.uni-section:has-text("标的额") input >> visible=true',
                'input[placeholder="请输入"] >> visible=true',
            )
            for amount_sel in amount_sels:
                try:
                    amount_input = page.locator(amount_sel).first
                    amount_input.click(timeout=4_000)
                    amount_input.fill(f"{amount:g}", timeout=5_000)
                    page.wait_for_timeout(600)
                    # 回读校验：站点为 uni-app 自定义输入组件，可能回弹清空
                    if amount_input.input_value():
                        filled = True
                        logger.info("已自动填写标的金额：%g（定位：%s）", amount, amount_sel)
                        break
                    logger.warning("标的金额写入后被清空（定位：%s），尝试下一定位", amount_sel)
                except PlaywrightError:
                    logger.debug("标的金额定位失败：%s", amount_sel)
            if not filled:
                # 明确告知失败并留快照，便于下次校准定位
                logger.warning("自动填写标的金额失败（全部候选定位均未成功），已留快照")
                self._snapshot_current("完善案件信息_标的额填写失败")
        # 自动添加被告/第三人（原告信息站点已按起诉状 OCR 生成草稿，跳过）。
        # 表单弹窗定位尚未完整校准：先留快照再尝试，失败部分转人工并点名
        self._snapshot_current("完善案件信息_当事人表单")
        party_outcomes: list[str] = []
        role_sections: dict[PartyRole, str] = {
            PartyRole.PLAINTIFF: "原告信息",
            PartyRole.DEFENDANT: "被告信息",
            PartyRole.THIRD_PARTY: "第三人信息",
        }
        # 清理平台按登录人实名生成的多余草稿（选「本人申请」生成自然人原告草稿）：
        # 名称匹配不到案件任何当事人/代理人的待补全卡片 → 自动删除。
        # 注意：代理人区块不在此处处理——站点要求页面上先有当事人，才允许编辑/
        # 添加代理人（页面脚本 editRyxx/addSscyr 会校验并提示"请先添加当事人信息"），
        # 故代理人草稿必须在下方当事人添加完成之后再处理
        known_names: set[str] = {party.name for party in self.case_info.parties} | {
            agent.name for agent in self.case_info.agents
        }
        cleanup_sections: tuple[str, ...] = ("原告信息", "被告信息", "第三人信息")
        for section_title in cleanup_sections:
            try:
                removed, leftover = self._remove_unknown_drafts(
                    page, section_title, known_names
                )
            except PlaywrightError:
                logger.warning("清理草稿卡片异常（%s）", section_title, exc_info=True)
                removed, leftover = 0, 0
            if removed:
                party_outcomes.append(
                    f"{section_title}：已自动删除 {removed} 条平台多余草稿"
                )
            if leftover:
                party_outcomes.append(
                    f"{section_title}：{leftover} 条平台草稿需人工删除"
                )
        for party in self.case_info.parties:
            section_title: str | None = role_sections.get(party.role)
            if section_title is None:
                continue
            # 站点可能已按起诉状 OCR 自动生成当事人草稿（原告几乎必有，被告也可能）：
            # 区块内已出现同名卡片则跳过，避免重复添加；没有的（含多原告漏生成的）自动补
            try:
                already_drafted: bool = (
                    page.locator(
                        f'uni-view.uni-section:has-text("{section_title}")'
                        f':has-text("{party.name}") >> visible=true'
                    ).count()
                    > 0
                )
            except PlaywrightError:
                already_drafted = False
            if already_drafted:
                # 站点 OCR 草稿常缺住址、联系电话等字段：点开「编辑」只补空字段，
                # 不覆盖站点已填内容；失败转人工（卡片保留，由用户核对补全）
                draft_ok: bool = False
                try:
                    draft_ok = self._complete_party_draft(page, section_title, party)
                except PlaywrightError:
                    logger.warning("补全 %s 草稿异常：%s", party.name, exc_info=True)
                party_outcomes.append(
                    f"{section_title}·{party.name}："
                    + ("站点草稿已自动补全" if draft_ok else "站点草稿需人工核对补全")
                )
                logger.info("当事人站点草稿处理完成：%s（补全=%s）", party.name, draft_ok)
                continue
            try:
                party_ok: bool = self._add_party_to_section(page, section_title, party)
            except PlaywrightError:
                logger.warning("添加当事人异常：%s", party.name, exc_info=True)
                party_ok = False
            party_outcomes.append(
                f"{section_title}·{party.name}：{'已自动添加' if party_ok else '需人工添加'}"
            )
            if party_ok:
                page.wait_for_timeout(600)
        # 代理人草稿（选「替他人申请」时站点按登录人生成的「代理人N（待补全）」）：
        # 必须放在当事人添加完成之后处理，否则站点拦截编辑（原因见上方注释）。
        # 该草稿只能补全不能删除，补全逻辑见 _complete_agent_draft
        page.wait_for_timeout(800)
        try:
            removed, leftover = self._remove_unknown_drafts(
                page, "代理人信息", known_names
            )
        except PlaywrightError:
            logger.warning("处理代理人草稿异常", exc_info=True)
            removed, leftover = 0, 0
        if leftover:
            party_outcomes.append(f"代理人信息：{leftover} 条平台草稿需人工补全")
        # 委托诉讼代理人：逐位处理。
        # ① 站点按登录人生成的「代理人N（待补全）」草稿正是该代理人（账户人本人）时，
        #    用界面填写的信息补全草稿（新增会造成同一人重复）；
        # ② 站点已有同名且已补全的代理人则跳过；
        # ③ 其余情况在「代理人信息」区块添加（律师/法律服务工作者/其他）
        first_plaintiff: str = next(
            (
                party.name
                for party in self.case_info.parties
                if party.role is PartyRole.PLAINTIFF
            ),
            "",
        )
        for agent in self.case_info.agents:
            try:
                pending_draft: bool = (
                    page.locator(
                        'uni-view.uni-section:has-text("代理人信息") .fd-wsla-ryxx-box'
                        f':has-text("{agent.name}"):has-text("待补全") >> visible=true'
                    ).count()
                    > 0
                )
            except PlaywrightError:
                pending_draft = False
            if pending_draft:
                logger.info("代理人与站点默认代理人草稿同名，改为补全草稿：%s", agent.name)
                try:
                    agent_ok: bool = self._complete_agent_draft(page, first_plaintiff, agent)
                except PlaywrightError:
                    logger.warning("补全代理人草稿异常：%s", agent.name, exc_info=True)
                    agent_ok = False
                party_outcomes.append(
                    f"代理人信息·{agent.name}："
                    + ("已补全站点默认代理人" if agent_ok else "站点默认代理人草稿需人工补全")
                )
                continue
            try:
                already_drafted: bool = (
                    page.locator(
                        'uni-view.uni-section:has-text("代理人信息")'
                        f':has-text("{agent.name}") >> visible=true'
                    ).count()
                    > 0
                )
            except PlaywrightError:
                already_drafted = False
            if already_drafted:
                party_outcomes.append(f"代理人信息·{agent.name}：站点已自动生成，跳过")
                logger.info("代理人已由站点生成草稿，跳过自动添加：%s", agent.name)
                continue
            try:
                agent_ok: bool = self._add_agent_to_section(page, agent)
            except PlaywrightError:
                logger.warning("添加代理人异常：%s", agent.name, exc_info=True)
                agent_ok = False
            party_outcomes.append(
                f"代理人信息·{agent.name}：{'已自动添加' if agent_ok else '需人工添加'}"
            )
            if agent_ok:
                page.wait_for_timeout(600)
        for outcome in party_outcomes:
            logger.info("当事人填写结果：%s", outcome)
        outcome_text: str = (
            ("；".join(party_outcomes) + "。") if party_outcomes else ""
        )
        # 全部自动化成功（标的额已填 + 当事人/代理人均无「需人工」）时，
        # 自动点击「下一步」进入预览和提交页；提交动作本身仍由人工完成（合规红线）
        manual_needed: bool = (
            (not filled)
            or any("需人工" in outcome for outcome in party_outcomes)
        )
        if manual_needed:
            self._degrade(
                result, "完善案件信息",
                ("已自动填写标的金额。" if filled else "注意：标的金额未能自动填写，请手动填入。")
                + outcome_text
                + "请人工核对/补全当事人信息：可点「引入当事人」或「添加法人/自然人」；"
                  "注意核对主体类型（法人应填统一社会信用代码与法定代表人，勿误用其法定代表人"
                  "作为自然人被告）；自然人性别/年龄可按证件号码核对。完成后点击「下一步」并确认"
                  "（进入「预览和提交」页后程序自动继续，无需再点按钮）。",
                done_check=lambda: self._current_wizard_step(page) == "预览和提交",
            )
            return
        next_sels: tuple[str, ...] = (
            'uni-button.fd-btn-container:has-text("下一步") >> visible=true',
            'uni-button:has-text("下一步") >> visible=true',
            "text=下一步",
        )
        if not any(self._try_click(page, sel, 5_000) for sel in next_sels):
            logger.warning("自动点击「下一步」失败（按钮未定位到），留快照并转人工")
            self._snapshot_current("完善案件信息_自动下一步未命中")
            self._degrade(
                result, "完善案件信息",
                "当事人信息已全部自动填写完成，但程序未能点击「下一步」"
                "（可能站点弹出了校验提示）。请在浏览器中按提示处理后点「下一步」，再确认继续"
                "（进入「预览和提交」页后程序自动继续，无需再点按钮）。",
                done_check=lambda: self._current_wizard_step(page) == "预览和提交",
            )
            return
        if self._wait_wizard_step(page, "预览和提交", timeout_ms=20_000):
            self.hooks.log("已自动完成案件信息填写并进入「预览和提交」页，请人工核对后提交")
            logger.info("已自动点击「下一步」并进入预览和提交页")
        else:
            current_step: str = self._current_wizard_step(page) or "未知"
            logger.warning("点击「下一步」后未进入预览和提交页（当前：%s）", current_step)
            self._snapshot_current("完善案件信息_下一步未翻页")
            self._degrade(
                result, "完善案件信息",
                f"已点击「下一步」但页面停留在「{current_step}」（可能有必填项被站点标红）。"
                "请在浏览器中补全后点击「下一步」，完成确认。",
            )

    def _remove_unknown_drafts(
        self, page: Page, section_title: str, known_names: set[str]
    ) -> tuple[int, int]:
        """删除区块内平台自动生成、且不属于案件当事人的待补全草稿卡片。

        背景：立案身份选「本人申请」时，平台按登录人实名在当事人区块自动生成
        「XX（自然人）（待补全）」草稿卡片；本案原告为法人时该草稿属于多余
        当事人，必须删除，否则提交后会被视为多名原告。

        安全策略（避免误删真实当事人，二者同时满足才删除）：
            - 卡片标题带「待补全」标记；
            - 卡片文本匹配不到案件任何当事人/代理人姓名。

        卡片交互（160459 快照校准）：卡片容器 .fd-wsla-ryxx-box，标题栏
        .fd-wsla-card-title 内含按钮 .fd-sscyr-option-pc；待补全卡片只有
        「编辑」按钮，删除入口通常在编辑表单内（首次进入留快照校准）。

        Args:
            page: 当前页面对象。
            section_title: 区块标题（"原告信息"/"被告信息"/"第三人信息"）。
            known_names: 案件已知当事人与代理人姓名集合。

        Returns:
            (成功删除数, 仍需人工处理的草稿数) 元组。
        """
        section: Locator = page.locator(
            f'uni-view.uni-section:has-text("{section_title}")'
        ).first
        cards: Locator = section.locator(".fd-wsla-ryxx-box")
        total: int = cards.count()
        removed: int = 0
        leftover: int = 0
        snapshot_key: str = f"草稿删除_{section_title}_编辑表单"
        for idx in range(total):
            card: Locator = cards.nth(idx)
            probe: dict[str, object] = card.evaluate(
                """(card, names) => {
                    const title = card.querySelector('.fd-wsla-card-title');
                    const text = card.textContent || '';
                    return {
                        title: title ? title.textContent.trim() : '',
                        hasPending: text.includes('待补全'),
                        known: names.some((n) => n && text.includes(n)),
                    };
                }""",
                sorted(known_names),
            )
            is_target: bool = bool(probe.get("hasPending")) and not bool(
                probe.get("known")
            )
            if not is_target:
                continue
            logger.info(
                "发现平台多余草稿卡片（%s）：%s，尝试自动删除",
                section_title, probe.get("title", "")[:40],
            )
            # 进入编辑表单：多策略点击并逐次校验是否真正进入编辑态
            # （只读详情表无输入框；编辑态会出现 input/select/保存按钮）
            if not self._open_draft_edit_form(page, card):
                logger.warning("草稿卡片「编辑」未能打开编辑表单，转人工")
                if snapshot_key not in self._picker_snapshot_done:
                    self._picker_snapshot_done.add(snapshot_key)
                    self._snapshot_current(snapshot_key)
                leftover += 1
                continue
            if snapshot_key not in self._picker_snapshot_done:
                self._picker_snapshot_done.add(snapshot_key)
                self._snapshot_current(snapshot_key)
            # 代理人草稿特殊处理（2026-11-28 用户实测截图证实）：
            # 替他人立案时，登录人被平台强制登记为本案代理人，该草稿只能补全、
            # 无法删除（编辑表单内无删除按钮）。补全成功则不计入待人工数
            if section_title == "代理人信息":
                plaintiff_name: str = next(
                    (
                        party.name
                        for party in self.case_info.parties
                        if party.role is PartyRole.PLAINTIFF
                    ),
                    "",
                )
                if self._complete_agent_draft(page, plaintiff_name):
                    continue
                leftover += 1
                continue
            # 编辑表单内删除按钮：依次尝试常见位置（校准前多路候选）
            delete_sels: tuple[str, ...] = (
                '.uni-forms-item uni-button:has-text("删除") >> visible=true',
                'uni-popup uni-button:has-text("删除") >> visible=true',
                '.fd-com-form uni-button:has-text("删除") >> visible=true',
                '.uni-forms uni-button:has-text("删除") >> visible=true',
                'uni-button:has-text("删除") >> visible=true',
            )
            deleted: bool = False
            for delete_sel in delete_sels:
                try:
                    btn: Locator = page.locator(delete_sel).first
                    if btn.count() == 0:
                        continue
                    btn.click(timeout=3_000)
                    deleted = True
                    logger.info("已点击删除按钮（定位：%s）", delete_sel)
                    break
                except PlaywrightError:
                    continue
            if not deleted:
                logger.warning("编辑表单内未找到「删除」按钮，转人工")
                self._try_click(page, 'uni-button:has-text("取消") >> visible=true', 2_000)
                leftover += 1
                continue
            page.wait_for_timeout(800)
            # 可能弹出确认框：依次尝试「确定」「确认」
            for confirm_sel in (
                'uni-button:has-text("确定") >> visible=true',
                'uni-button:has-text("确认") >> visible=true',
            ):
                try:
                    confirm_btn: Locator = page.locator(confirm_sel).first
                    if confirm_btn.count() > 0:
                        confirm_btn.click(timeout=2_000)
                        page.wait_for_timeout(800)
                        break
                except PlaywrightError:
                    continue
            # 校验卡片已消失
            try:
                still_there: bool = (
                    section.locator(".fd-wsla-ryxx-box").count() >= total - removed
                )
            except PlaywrightError:
                still_there = False
            if still_there:
                logger.warning("删除草稿后卡片数量未减少，转人工")
                self._try_click(page, 'uni-button:has-text("取消") >> visible=true', 2_000)
                leftover += 1
            else:
                removed += 1
                self.hooks.log(
                    f"已自动删除平台多余草稿（{section_title}）：{probe.get('title', '')[:20]}"
                )
        return removed, leftover

    @staticmethod
    def _draft_edit_form_open(page: Page, card: Locator) -> bool:
        """判断草稿卡片是否已由只读详情表切换为编辑态。

        判定依据（171355 快照校准）：只读详情表内没有 input/select/textarea，
        也没有「保存」按钮；进入编辑态后二者至少出现其一。

        Args:
            page: 当前页面对象。
            card: 草稿卡片定位器。

        Returns:
            已进入编辑态返回 True，否则 False。
        """
        try:
            if card.locator("input, select, textarea").count() > 0:
                return True
            if card.locator('uni-button:has-text("保存")').count() > 0:
                return True
            # 编辑表单可能渲染在卡片容器之外：退而检查全页可见的「保存」按钮
            return page.locator('uni-button:has-text("保存") >> visible=true').count() > 0
        except PlaywrightError:
            return False

    def _open_draft_edit_form(self, page: Page, card: Locator) -> bool:
        """点开草稿卡片的「编辑」，使只读详情表切换为编辑表单。

        背景：实测常规点击「编辑」不报错但表单未展开（原因未明），且
        :text-is 会匹配到按钮内更深一层的 span 导致 0 命中。故按策略逐个尝试，
        每次点击后立即校验编辑态，打开即停止，避免重复点击把表单又切回去。

        Args:
            page: 当前页面对象。
            card: 草稿卡片定位器。

        Returns:
            成功进入编辑态返回 True；全部策略失败返回 False。
        """
        # 按钮本体：类选择器 + Python 侧 has_text（匹配含该文字的按钮元素本身）
        btn: Locator = card.locator(".fd-sscyr-option-pc", has_text="编辑").first
        label: Locator = card.get_by_text("编辑", exact=True).first
        try:
            btn.scroll_into_view_if_needed(timeout=3_000)
        except PlaywrightError:
            pass  # 按钮暂不可见时交由后续策略处理
        page.wait_for_timeout(1_000)

        def _mouse_click_label() -> None:
            """按文字节点的屏幕坐标做一次真实鼠标点击（绕过可交互性校验）。"""
            box: dict[str, float] | None = label.bounding_box()
            if box is None:
                raise PlaywrightError("「编辑」文字节点无尺寸")
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

        attempts: tuple[tuple[str, Callable[[], None]], ...] = (
            ("常规点击按钮", lambda: btn.click(timeout=4_000)),
            ("强制点击文字", lambda: label.click(timeout=3_000, force=True)),
            ("派发 click 事件", lambda: btn.dispatch_event("click", timeout=3_000)),
            (
                "JS 触发标题栏",
                lambda: card.locator(".fd-wsla-card-title").first.evaluate(
                    "el => el.click()"
                ),
            ),
            ("坐标点击文字", _mouse_click_label),
        )
        for name, attempt in attempts:
            error_text: str = ""
            try:
                attempt()
            except PlaywrightError as exc:
                error_text = str(exc).splitlines()[0][:120]
            # 点击后最多等 3 秒确认编辑态
            for _ in range(6):
                page.wait_for_timeout(500)
                if self._draft_edit_form_open(page, card):
                    logger.info("已通过「%s」打开草稿编辑表单", name)
                    return True
            # 未打开：记录站点提示（如"请先添加当事人信息"），便于直接定位被拦原因
            logger.warning(
                "策略「%s」未能打开编辑表单 %s%s",
                name,
                f"（{error_text}）" if error_text else "",
                self._toast_text(page),
            )
        return False

    @staticmethod
    def _toast_text(page: Page) -> str:
        """读取当前页面可见的站点提示文字（uni-toast）。

        Args:
            page: 当前页面对象。

        Returns:
            形如「，站点提示：xxx」的字符串；无提示时为空串。
        """
        try:
            toast: Locator = page.locator("uni-toast >> visible=true").first
            text: str = toast.inner_text(timeout=500).strip()
        except PlaywrightError:
            return ""
        return f"，站点提示：{text[:60]}" if text else ""

    def _complete_agent_draft(
        self, page: Page, plaintiff_name: str, agent: Agent | None = None
    ) -> bool:
        """补全平台生成的代理人草稿（替他人立案时登录人必须登记为代理人）。

        表单结构（173818 编辑态快照校准，内联展开、无独立弹窗）：
            - 被代理人：uni-data-checklist 勾选项列表（按当事人生成，勾选原告）；
            - 代理人类型：必选下拉（uni-data-tree），选项为
              「当事人的近亲属或工作人员」等三项；
            - 姓名/代理人证件类型/证件号码：平台按登录人实名预填且禁用，不动；
            - 单位：选填输入框；
            - 按钮：保存 / 取消。

        取值来源：
            - agent 为 None（界面未填代理人，或与登录人不是同一人）：登录人视为原告
              法定代表人/工作人员，类型固定选「当事人的近亲属或工作人员」，单位填
              原告名称；
            - agent 为界面填写的代理人且与登录人同名：被代理人取其被代理人（未指定
              则为原告），类型按其类型选取（律师→执业律师，法律服务工作者→基层法律
              服务工作者，其他→其「代理人类型」），单位取其执业机构（未填则原告名称）。
              草稿表单若无对应选项则转人工，不冒用其他类型。

        Args:
            page: 当前页面对象。
            plaintiff_name: 原告名称（默认被代理勾选对象与单位取值）。
            agent: 界面填写的同名代理人；非同名场景传 None。

        Returns:
            补全并保存成功返回 True；任何关键步骤失败返回 False（转人工）。
        """
        if not plaintiff_name:
            logger.warning("无原告名称可填，代理人草稿补全跳过")
            return False
        save_sel: str = 'uni-button:has-text("保存") >> visible=true'
        try:
            page.locator(save_sel).first.wait_for(state="visible", timeout=5_000)
        except PlaywrightError:
            logger.warning("代理人编辑表单未展开（未等到保存按钮），转人工")
            return False
        targets: list[str] = (
            list(agent.represented) if agent is not None and agent.represented
            else [plaintiff_name]
        )
        # ① 被代理人（173818 编辑态快照校准）：uni-data-checklist 勾选项列表，
        #    站点按当事人列表生成，按当事人名称全文匹配并回读勾选状态
        if self._check_represented(page, targets):
            logger.info("代理人草稿已勾选被代理人：%s", "、".join(targets))
        else:
            logger.warning("被代理人勾选框未能勾选，继续后续字段")
        # ② 代理人类型（必选下拉，同为 uni-data-tree）
        option: str = _DRAFT_DEFAULT_AGENT_TYPE
        if agent is not None and agent.agent_type != "其他":
            option = _AGENT_TYPE_OPTIONS.get(agent.agent_type, option)
        elif agent is not None:
            option = agent.subtype or option
        if not self._select_picker(page, ("代理人类型",), option):
            logger.warning("代理人草稿表单未能选择「%s」，转人工", option)
            return False
        logger.info("代理人类型已选择：%s", option)
        # ③ 单位（选填）：同名代理人填其执业机构，否则填原告名称
        unit: str = (
            agent.org.strip()
            if agent is not None and agent.org.strip() else plaintiff_name
        )
        try:
            unit_field: Locator = self._field_exact(page, "单位")
            unit_field.fill(unit, timeout=4_000)
            logger.info("代理人草稿已填写「单位」：%s", unit)
        except PlaywrightError:
            logger.warning("代理人草稿「单位」填写失败（选填，跳过）")
        # ④ 保存
        try:
            page.locator(save_sel).first.click(timeout=4_000)
            page.wait_for_timeout(1_000)
        except PlaywrightError:
            logger.warning("代理人草稿保存按钮点击失败，转人工")
            return False
        # ⑤ 校验：页面上不再有「待补全」草稿卡片
        try:
            still_pending: int = page.get_by_text("待补全").count()
        except PlaywrightError:
            still_pending = 1
        if still_pending == 0:
            logger.info("代理人草稿补全并保存成功")
            self.hooks.log(f"代理人草稿已自动补全（被代理人={'、'.join(targets)}，类型={option}）")
            return True
        logger.warning("保存后仍存在「待补全」卡片（%d 处），转人工核对", still_pending)
        return False

    def _add_party_to_section(self, page: Page, section_title: str, party: Party) -> bool:
        """在指定当事人区块添加并填写一位当事人（表单自动填写）。

        三张表单各自对应一个区块按钮，字段定位策略：
            - 自然人（「添加自然人」，124204 快照，已实测）：按标签关键字定位输入框；
            - 法人（「添加法人」，133846 快照，已实测）：同上；
            - 其他组织（「添加其他组织」，095506 / 095518 快照，尚未实测）：标签相近的
              字段多，按标签全文精确定位（_field_exact）。
        任何一步失败由调用方降级为人工，并留快照供校准。

        Args:
            page: 当前页面对象。
            section_title: 区块标题（"被告信息"/"第三人信息"）。
            party: 待添加的当事人数据。

        Returns:
            True 表示按钮点击、表单填写（至少名称+证件）、确认均成功。
        """
        button_label: str = {
            PartyType.LEGAL: "添加法人",
            PartyType.NATURAL: "添加自然人",
        }.get(party.party_type, "添加其他组织")
        # 按钮定位（源自页面快照校准）：区块内 uni-view.fd-sscyr-add-btn，文本含按钮名
        section_sel: str = f'uni-view.uni-section:has-text("{section_title}")'
        button_sels: tuple[str, ...] = (
            f'{section_sel} uni-view.fd-sscyr-add-btn:has-text("{button_label}") >> visible=true',
            f'uni-view.fd-sscyr-add-btn:has-text("{button_label}") >> visible=true',
        )
        if not any(self._try_click(page, sel, 4_000) for sel in button_sels):
            logger.warning("未找到「%s %s」按钮", section_title, button_label)
            return False
        page.wait_for_timeout(1_200)
        is_natural: bool = party.party_type == PartyType.NATURAL
        is_organization: bool = party.party_type == PartyType.ORGANIZATION
        # 表单结构（124204 快照 + 离线验证）：字段容器为 div.uni-forms-item（label 文本
        # 嵌 span，input 为 uni-easyinput 原生输入框）。定位：容器类名 + 容器内文本匹配。
        def _field(label_kw: str):
            """按字段标签关键字定位其输入框（uni-forms-item 容器内）。"""
            return page.locator(
                f'.uni-forms-item:has-text("{label_kw}") input >> visible=true'
            ).first

        # 字段映射（124204/133846 快照 + 离线 Playwright 验证）：法人表单名称字段标签为
        # 「名称」，法定代表人标签为「法定代表人/负责人」；平台法人表单无「单位电话」
        # 字段：手机号码取法定代表人手机号（缺省回退单位电话），单位座机填入固定电话。
        legal_fields: list[tuple[str, str]] = [
            ("信用代码", party.id_number),
            ("负责人", party.legal_representative or party.name),
            ("住所地", party.address),
            ("手机号码", party.legal_rep_phone or party.phone),
        ]
        if party.phone.startswith("0"):
            legal_fields.append(("固定电话", party.phone))
        if party.legal_rep_id_number:
            legal_fields.append(("法定代表人证件号码", party.legal_rep_id_number))
        # 自然人表单：证件号码 / 住所地（户籍所在地）/ 联系电话
        natural_fields: list[tuple[str, str]] = [
            ("证件号码", party.id_number),
            ("住所地", party.address),
            ("联系电话", party.phone),
        ]
        # 其他组织表单（095506/095518 快照，页面称「非法人组织」）：统一社会信用代码、
        # 法定代表人/负责人、主要负责人证件号码为选填；手机号码为必填。同一表单内有
        # 「法定代表人/负责人」「主要负责人手机号码/证件号码/固定电话」多个相近标签，
        # 必须按标签全文精确定位（见 _field_exact）
        organization_fields: list[tuple[str, str]] = [
            ("名称", party.name),
            ("住所地（主要办事机构所在地）", party.address),
            ("统一社会信用代码", party.id_number),
            ("法定代表人/负责人", party.legal_representative or party.name),
            ("主要负责人手机号码", party.legal_rep_phone or party.phone),
            ("主要负责人固定电话", party.phone if party.phone.startswith("0") else ""),
            ("主要负责人证件号码", party.legal_rep_id_number),
        ]
        filled_fields: int = 0
        if is_organization:
            # 下方按「至少 2 个字段填写成功」判定表单是否有效（名称 + 住所地/证件等）
            filled_fields = self._fill_exact_fields(page, organization_fields)
        else:
            # 名称/姓名字段关键字（隐藏表单的字段无 input，会被 visible 过滤，不会误命中）
            name_kw: str = "姓名" if is_natural else "名称"
            try:
                name_input = _field(name_kw)
                name_input.fill(party.name, timeout=5_000)
                if party.name in (name_input.input_value(timeout=2_000) or ""):
                    filled_fields += 1
                    logger.info("已填写%s：%s", name_kw, party.name)
            except PlaywrightError:
                logger.warning("名称字段填写失败（%s）", name_kw, exc_info=True)
            for label_kw, value in (natural_fields if is_natural else legal_fields):
                if not value:
                    continue
                try:
                    _field(label_kw).fill(value, timeout=5_000)
                    filled_fields += 1
                except PlaywrightError:
                    logger.debug("「%s」字段填写失败", label_kw)
        # 必选下拉（站点定制 uni-data-tree，无输入框）：逐个点开选择。
        # 标签为候选元组：法人表单实测标签为「证照类型」（必选）；
        # 自然人表单尚未取得快照，兼容「证件类型/证照类型」两种写法。
        # 取值只来自界面填写的当事人信息或证件号的确定规则，不臆测性别/民族等身份信息
        picker_fields: list[tuple[tuple[str, ...], str, bool]]
        if is_organization:
            # 其他组织表单：当事人类型（页面默认「非法人组织」）、国别（默认「中国」）、
            # 证照类型（选项文字带「证」字，仅在填写了信用代码时选择）
            picker_fields = [
                (("当事人类型",), "非法人组织", True),
                (("国别或地区",), party.nationality or "中国", True),
            ]
            if party.id_number:
                # 证照类型在其他组织表单为选填（102253 实测：未选也能保存）
                picker_fields.append((("证照类型",), "统一社会信用代码证", False))
            # 负责人证件号码有值时（程序填写，或站点按信用代码自动带出）尽力选择证件类型；
            # 该项平台为选填，选不上不阻断保存
            if party.legal_rep_id_number or self._legal_rep_id_filled(
                page, "主要负责人证件号码"
            ):
                picker_fields.append((("主要负责人证件类型",), "居民身份证", False))
        elif not is_natural:
            picker_fields = [
                (("证照类型", "证件类型"), "统一社会信用代码", True),
            ]
            # 法定代表人证件号码有值时尽力选择证件类型；该项平台为选填，选不上不阻断保存
            if party.legal_rep_id_number or self._legal_rep_id_filled(page):
                picker_fields.append((("法定代表人证件类型",), "居民身份证", False))
        else:
            # 自然人证件类型按当事人证件类型取值
            picker_fields = [
                (("证件类型", "证照类型"), "居民身份证", party.id_type is IdType.ID_CARD),
                # 性别取自界面（居民身份证由号码推导，也可人工指定），未填写则不选择
                (("性别",), party.gender, False),
            ]
        required_ok: bool = True
        for labels, option, required in picker_fields:
            picker_ok: bool = self._select_picker(page, labels, option) if option else False
            if required and not picker_ok:
                required_ok = False
                logger.warning("必选项「%s」未能选择「%s」", "/".join(labels), option)
        name_required: int = 2  # 至少 名称/姓名 + 另一字段 填写成功才算有效
        if not required_ok:
            # 必选下拉未完成时站点必然拒绝保存，不再徒劳点击，留快照后收起表单
            logger.warning("「%s」必选下拉未完成（%s），留快照供校准", section_title, party.name)
            self._snapshot_current(f"当事人表单_下拉_{section_title}")
            self._cancel_party_form(page)
            return False
        if filled_fields < name_required:
            logger.warning(
                "「%s」表单仅成功填写 %d 个字段（%s），留弹窗快照供校准",
                section_title, filled_fields, party.name,
            )
            self._snapshot_current(f"当事人表单弹窗_{section_title}")
            self._cancel_party_form(page)
            return False
        # 确认保存（快照确认：uni-button「保存」，type=primary）
        for confirm_text in ("保存", "确定", "提交"):
            confirm_sels: tuple[str, ...] = (
                f'uni-popup uni-button:has-text("{confirm_text}") >> visible=true',
                f'uni-button:has-text("{confirm_text}") >> visible=true',
            )
            if any(self._try_click(page, sel, 3_000) for sel in confirm_sels):
                page.wait_for_timeout(1_000)
                # 保存被拒时站点只弹约 1.5 秒的提示：须在留快照（耗时）之前读取
                toast: str = self._toast_text(page)
                # 保存后校验：区块内确实出现该当事人的名称卡片
                try:
                    saved = page.locator(
                        f'{section_sel}:has-text("{party.name}") >> visible=true'
                    ).count() > 0
                except PlaywrightError:
                    saved = False
                if saved:
                    logger.info(
                        "已填写并确认「%s」：%s（%d 个字段）",
                        section_title, party.name, filled_fields,
                    )
                    return True
                logger.warning(
                    "「%s」保存后未检测到 %s 的卡片%s，已收起表单，留快照供校准",
                    section_title, party.name, toast,
                )
                self._snapshot_current(f"当事人表单_{section_title}_保存校验")
                # 收起被拒的表单：残留表单会占住站点的表单锁，
                # 导致后续当事人的表单打不开、下拉定位到旧表单
                self._cancel_party_form(page)
                return False
        logger.warning("「%s」表单未找到确认按钮（%s），留弹窗快照供校准", section_title, party.name)
        self._snapshot_current(f"当事人表单弹窗_{section_title}")
        self._cancel_party_form(page)
        return False

    def _complete_party_draft(self, page: Page, section_title: str, party: Party) -> bool:
        """补全站点按起诉状 OCR 生成的同名当事人草稿（点开「编辑」只补空字段）。

        背景：上传起诉状后站点会自行 OCR 并生成当事人草稿卡片（原告几乎必有），
        但草稿通常只有姓名/证件号码，缺住址、联系电话等字段。旧逻辑直接跳过，
        导致解析出的住址等信息没有机会填入。现改为：打开草稿编辑表单，逐字段
        检查——站点已填的不动，为空且案件档案有值的才补填，然后保存。

        编辑表单结构复用添加表单（uni-forms-item 容器 + 标签关键字定位）；
        打开/保存失败时留快照并收起表单，返回 False 由调用方转人工。

        Args:
            page: 当前页面对象。
            section_title: 区块标题（"原告信息"/"被告信息"/"第三人信息"）。
            party: 与草稿同名的当事人数据（补全字段来源）。

        Returns:
            True 表示无需补全或补全并保存成功；False 表示需人工核对补全。
        """
        card: Locator = page.locator(
            f'uni-view.uni-section:has-text("{section_title}")'
            f' .fd-wsla-ryxx-box:has-text("{party.name}") >> visible=true'
        ).first
        if card.count() == 0:
            logger.info("未找到 %s 的草稿卡片，跳过补全：%s", section_title, party.name)
            return False
        if not self._open_draft_edit_form(page, card):
            logger.warning("%s 草稿「编辑」未能打开，转人工：%s%s",
                           section_title, party.name, self._toast_text(page))
            return False

        # 补填候选字段（与添加表单映射一致；「住所地」关键字同时命中
        # 自然人「住所地」与法人/其他组织的「住所地（主要办事机构所在地）」）
        is_natural: bool = party.party_type == PartyType.NATURAL
        is_organization: bool = party.party_type == PartyType.ORGANIZATION
        candidates: list[tuple[str, str]]
        if is_organization:
            candidates = [
                ("住所地（主要办事机构所在地）", party.address),
                ("主要负责人手机号码", party.legal_rep_phone or party.phone),
            ]
        elif is_natural:
            candidates = [
                ("证件号码", party.id_number),
                ("住所地", party.address),
                ("联系电话", party.phone),
            ]
        else:
            candidates = [
                ("住所地", party.address),
                ("手机号码", party.legal_rep_phone or party.phone),
            ]

        def _field(label_kw: str) -> Locator:
            """按字段标签关键字定位其输入框（uni-forms-item 容器内）。"""
            return page.locator(
                f'.uni-forms-item:has-text("{label_kw}") input >> visible=true'
            ).first

        filled: int = 0
        for label_kw, value in candidates:
            if not value:
                continue
            try:
                field: Locator = _field(label_kw)
                current: str = (field.input_value(timeout=2_000) or "").strip()
                if current:
                    continue  # 站点 OCR 已填，不覆盖
                field.fill(value, timeout=5_000)
                filled += 1
                logger.info("草稿补全「%s」：%s（%s）", label_kw, value[:16], party.name)
            except PlaywrightError:
                # 字段不存在（该类型表单无此栏）或被站点禁用（OCR 已锁定）均属正常
                logger.debug("草稿补全「%s」失败（%s）", label_kw, party.name)
        if filled == 0:
            logger.info("%s 草稿字段已齐，无需补全：%s", section_title, party.name)
            self._cancel_party_form(page)
            return True
        # 确认保存（与添加表单一致：uni-button「保存」，保存后校验表单收起）
        for confirm_text in ("保存", "确定", "提交"):
            confirm_sels: tuple[str, ...] = (
                f'uni-popup uni-button:has-text("{confirm_text}") >> visible=true',
                f'uni-button:has-text("{confirm_text}") >> visible=true',
            )
            if any(self._try_click(page, sel, 3_000) for sel in confirm_sels):
                page.wait_for_timeout(1_000)
                toast: str = self._toast_text(page)
                try:
                    closed: bool = (
                        page.locator('uni-button:has-text("保存") >> visible=true').count() == 0
                    )
                except PlaywrightError:
                    closed = False
                if closed:
                    logger.info("草稿补全并保存成功：%s（%d 个字段）", party.name, filled)
                    return True
                logger.warning("%s 草稿保存未生效%s：%s，转人工", section_title, toast, party.name)
                self._snapshot_current(f"草稿补全_{section_title}_保存校验")
                self._cancel_party_form(page)
                return False
        logger.warning("%s 草稿表单未找到保存按钮（%s），转人工", section_title, party.name)
        self._snapshot_current(f"草稿补全_{section_title}_无保存按钮")
        self._cancel_party_form(page)
        return False

    def _legal_rep_id_filled(self, page: Page, label: str = "法定代表人证件号码") -> bool:
        """判断表单中负责人证件号码输入框当前是否有值。

        站点会在输入信用代码后按企业登记信息自动带出法定代表人证件号码，
        此时案件档案中未必有该字段，须以页面实际状态为准。

        Args:
            page: 当前页面对象。
            label: 字段标签全文（法人表单为「法定代表人证件号码」，
                其他组织表单为「主要负责人证件号码」）。

        Returns:
            True 表示输入框存在且非空；字段不存在或读取失败返回 False。
        """
        try:
            value: str = page.locator(
                f'.uni-forms-item:has-text("{label}") input >> visible=true'
            ).first.input_value(timeout=2_000)
        except PlaywrightError:
            return False
        return bool(value.strip())

    def _add_agent_to_section(self, page: Page, agent: Agent) -> bool:
        """在「代理人信息」区块添加一位委托诉讼代理人（表单自动填写）。

        表单结构（095530 / 095538 / 095546 快照，内联展开、按钮「保存 / 取消」）：
            - 被代理人 *：勾选列表，按页面上已有的当事人生成；未指定时勾选全部原告；
            - 代理人类型 *：必选下拉（律师表单默认「执业律师」，法律服务工作者表单默认
              「基层法律服务工作者」，「添加其他」须按 agent.subtype 手选）；
            - 姓名 *、代理人证件类型 *、代理人证件号码 *、联系电话 *；
            - 代理人执业证号 *：仅律师 / 法律服务工作者表单有；
            - 单位：选填，填执业机构。
        站点要求页面上先有当事人才允许添加代理人。失败时留快照并收起表单。

        Args:
            page: 当前页面对象。
            agent: 代理人数据。

        Returns:
            True 表示按钮点击、表单填写（至少姓名+证件号码）、确认均成功。
        """
        button_label: str = {
            "律师": "添加律师",
            "法律服务工作者": "添加法律服务工作者",
        }.get(agent.agent_type, "添加其他")
        section_sel: str = 'uni-view.uni-section:has-text("代理人信息")'
        button_sels: tuple[str, ...] = (
            f'{section_sel} uni-view.fd-sscyr-add-btn:has-text("{button_label}") >> visible=true',
            f'uni-view.fd-sscyr-add-btn:has-text("{button_label}") >> visible=true',
        )
        if not any(self._try_click(page, sel, 4_000) for sel in button_sels):
            logger.warning("未找到「代理人信息 %s」按钮%s", button_label, self._toast_text(page))
            return False
        page.wait_for_timeout(1_200)
        tag: str = f"代理人表单_{agent.agent_type}"

        # ① 被代理人：未指定时默认代理全部原告
        targets: list[str] = list(agent.represented) or [
            party.name for party in self.case_info.parties
            if party.role is PartyRole.PLAINTIFF
        ]
        if not self._check_represented(page, targets):
            logger.warning("被代理人未能全部勾选（%s），留快照供校准", agent.name)
            self._snapshot_current(f"{tag}_被代理人")
            self._cancel_party_form(page)
            return False
        logger.info("已勾选被代理人：%s", "、".join(targets))
        # ② 代理人类型：律师 /法律服务工作者表单有固定默认值；「其他」按 subtype 手选
        type_option: str = {
            "律师": "执业律师",
            "法律服务工作者": "基层法律服务工作者",
        }.get(agent.agent_type, agent.subtype)
        if not self._select_picker(page, ("代理人类型",), type_option):
            logger.warning("「代理人类型」未能选择「%s」，留快照供校准", type_option)
            self._snapshot_current(f"{tag}_代理人类型")
            self._cancel_party_form(page)
            return False
        # ③ 代理人证件类型
        if not self._select_picker(page, ("代理人证件类型",), agent.id_type):
            logger.warning("「代理人证件类型」未能选择「%s」", agent.id_type)
            self._cancel_party_form(page)
            return False
        # ④ 文本字段（标签全文精确匹配：「单位」等短标签易被其他字段的文案包含）
        text_fields: list[tuple[str, str]] = [
            ("姓名", agent.name),
            ("代理人证件号码", agent.id_number),
            ("单位", agent.org),
            ("联系电话", agent.phone),
        ]
        if agent.agent_type != "其他":
            text_fields.insert(2, ("代理人执业证号", agent.license_number))
        filled_fields: int = self._fill_exact_fields(page, text_fields)
        if filled_fields < 2:
            logger.warning(
                "代理人表单仅成功填写 %d 个字段（%s），留弹窗快照供校准",
                filled_fields, agent.name,
            )
            self._snapshot_current("代理人表单弹窗")
            self._cancel_party_form(page)
            return False
        for confirm_text in ("保存", "确定", "提交"):
            confirm_sels: tuple[str, ...] = (
                f'uni-popup uni-button:has-text("{confirm_text}") >> visible=true',
                f'uni-button:has-text("{confirm_text}") >> visible=true',
            )
            if any(self._try_click(page, sel, 3_000) for sel in confirm_sels):
                page.wait_for_timeout(1_000)
                # 保存被拒时站点只弹约 1.5 秒的提示：须在留快照（耗时）之前读取
                toast: str = self._toast_text(page)
                try:
                    saved: bool = (
                        page.locator(
                            f'{section_sel}:has-text("{agent.name}") >> visible=true'
                        ).count()
                        > 0
                    )
                except PlaywrightError:
                    saved = False
                if saved:
                    logger.info("已填写并确认代理人：%s（%d 个字段）", agent.name, filled_fields)
                    return True
                logger.warning(
                    "代理人保存后未检测到 %s 的卡片%s，已收起表单，留快照供校准",
                    agent.name, toast,
                )
                self._snapshot_current("代理人表单_保存校验")
                # 残留表单会占住站点的表单锁，影响后续添加
                self._cancel_party_form(page)
                return False
        logger.warning("代理人表单未找到确认按钮（%s），留快照供校准", agent.name)
        self._snapshot_current("代理人表单弹窗")
        self._cancel_party_form(page)
        return False

    def _select_picker(
        self, page: Page, labels: Sequence[str], option_text: str
    ) -> bool:
        """选择表单下拉字段（站点定制 uni-data-tree）：点开触发区 → 在弹层内点选选项。

        控件结构（133846 快照及组件样式校准）：字段标签嵌在 .uni-forms-item__label
        的 span 内，触发区为同字段内 .uni-data-tree .input-value；点开后弹层
        .uni-data-tree-dialog 渲染在同一字段的 .uni-data-tree 根节点内（遮罩为
        .uni-data-tree-cover），PC 端不显示标题栏与「确定」按钮，点选即生效。
        标签必须精确匹配：模糊匹配会命中上方当事人卡片表格里的同名文字
        （如"证件类型"），以及"法定代表人证件类型"这类更长标签。

        Args:
            page: 当前页面对象。
            labels: 字段标签候选全文，按顺序取首个带下拉触发区的标签
                （如 ("证照类型", "证件类型")）。
            option_text: 要选择的选项文本（如"统一社会信用代码"/"居民身份证"）。
                弹层内先按全文精确匹配，未命中再退回包含匹配。

        Returns:
            True 表示字段显示值已包含该选项；表单无此字段或选择失败均为 False。
        """
        # 字段容器与内部控件用嵌套定位器关联（"A >> visible=true B" 不能表达该语义）
        field_item: Locator | None = None
        label_kw: str = labels[0]
        for label in labels:
            item_sel: str = (
                '.uni-forms-item:has(.uni-forms-item__label span:text-is("' + label + '"))'
                " >> visible=true"
            )
            candidate: Locator = page.locator(item_sel)
            if candidate.locator(".input-value").count() > 0:
                field_item = candidate
                label_kw = label
                break
        if field_item is None:
            logger.info("表单无「%s」下拉，跳过", "/".join(labels))
            return False
        dialog: Locator = field_item.locator(".uni-data-tree-dialog").first
        # 字段已有默认值且即为目标（如国别「中国」、当事人类型「非法人组织」）时无需点开
        if option_text in self._picker_shown_value(field_item):
            logger.info("「%s」已默认选择「%s」，无需操作", label_kw, option_text)
            return True
        try:
            field_item.locator(".input-value").first.click(timeout=5_000)
            dialog.wait_for(state="visible", timeout=5_000)
        except PlaywrightError:
            logger.warning("打开「%s」下拉失败（弹层未出现）", label_kw)
            self._snapshot_current(f"下拉_{label_kw}_弹层未出现")
            return False
        page.wait_for_timeout(500)
        # 每种下拉首次展开时留一张快照（供校准选项列表的定位）
        if label_kw not in self._picker_snapshot_done:
            self._picker_snapshot_done.add(label_kw)
            self._snapshot_current(f"下拉_{label_kw}")

        def _find_option() -> Locator | None:
            """在弹层内查找可见选项：先全文精确匹配，再退回包含匹配。"""
            for locator in (dialog.get_by_text(option_text, exact=True),
                            dialog.get_by_text(option_text)):
                for index in range(locator.count()):
                    element: Locator = locator.nth(index)
                    try:
                        if element.is_visible():
                            return element
                    except PlaywrightError:
                        continue
            return None

        option_loc: Locator | None = _find_option()
        if option_loc is None:
            logger.warning("「%s」弹层中未找到选项「%s」", label_kw, option_text)
            self._snapshot_current(f"下拉_{label_kw}_未找到选项")
            self._try_click(page, ".uni-data-tree-cover >> visible=true", 2_000)  # 收起
            return False
        try:
            option_loc.click(timeout=4_000)
        except PlaywrightError:
            logger.warning("点选「%s」选项失败（%s）", label_kw, option_text)
            return False
        page.wait_for_timeout(800)
        # 校验：该字段的显示值已不再是占位"请选择"，且包含目标选项文字
        try:
            shown: str = field_item.locator(".selected-area:not(.placeholder)").first.inner_text()
            selected: bool = option_text in shown
        except PlaywrightError:
            selected = False
        if selected:
            logger.info("已选择「%s」：%s", label_kw, option_text)
        else:
            logger.warning("「%s」选择后未检测到值「%s」", label_kw, option_text)
            self._snapshot_current(f"下拉_{label_kw}_选择后")
        return selected

    @staticmethod
    def _picker_shown_value(field_item: Locator) -> str:
        """读取下拉字段当前显示的已选值（占位「请选择」视为未选）。

        Args:
            field_item: 字段容器定位器。

        Returns:
            已选值文本；未选或读取失败返回空串。
        """
        try:
            return field_item.locator(".selected-area:not(.placeholder)").first.inner_text(
                timeout=1_000
            ).strip()
        except PlaywrightError:
            return ""

    @staticmethod
    def _field_exact(page: Page, label: str) -> Locator:
        """按字段标签全文精确定位其输入框（同一表单内有相近标签时使用）。

        如其他组织表单内「法定代表人/负责人」「主要负责人手机号码」等都含「负责人」，
        关键字包含匹配会命中错误字段。

        Args:
            page: 当前页面对象。
            label: 字段标签全文（如「主要负责人手机号码」）。

        Returns:
            该字段内可见的 input 定位器（.first）。
        """
        return page.locator(
            '.uni-forms-item:has(.uni-forms-item__label span:text-is("' + label + '"))'
            " input >> visible=true"
        ).first

    def _fill_exact_fields(self, page: Page, fields: Sequence[tuple[str, str]]) -> int:
        """按标签全文精确填写若干输入框，返回填写成功的字段数。

        Args:
            page: 当前页面对象。
            fields: (标签全文, 值) 列表；值为空的项跳过。

        Returns:
            填写成功的字段数。
        """
        filled: int = 0
        for label, value in fields:
            if not value:
                continue
            try:
                self._field_exact(page, label).fill(value, timeout=5_000)
                filled += 1
            except PlaywrightError:
                logger.warning("「%s」字段填写失败", label)
        return filled

    def _check_represented(self, page: Page, names: Sequence[str]) -> bool:
        """在代理人表单的「被代理人」勾选列表中勾选指定的当事人。

        Args:
            page: 当前页面对象。
            names: 需勾选的当事人名称列表。

        Returns:
            True 表示全部勾选成功；任一未找到或勾选失败返回 False。
        """
        if not names:
            logger.warning("被代理人名单为空，跳过勾选")
            return False
        # 页面上带「被代理人」标签的区块可能有两个：上方只读的「代理人1（待补全）」卡片
        # 与下方的表单（103225 实测），不能取首个；勾选项只存在于表单内，直接按勾选项定位
        boxes: Locator = page.locator(
            '.uni-forms-item:has(.uni-forms-item__label span:text-is("被代理人"))'
            " uni-label.checklist-box >> visible=true"
        )
        # 勾选列表由站点按页面上已有的当事人异步生成，轮询等待其出现
        deadline: float = time.monotonic() + _CHECKLIST_WAIT_S
        total: int = 0
        while time.monotonic() < deadline:
            try:
                total = boxes.count()
            except PlaywrightError:
                total = 0
            if total > 0:
                break
            page.wait_for_timeout(300)
        if total == 0:
            logger.warning("被代理人勾选列表为空（站点要求页面上先有当事人）%s",
                           self._toast_text(page))
            return False
        all_ok: bool = True
        for name in names:
            target: Locator | None = None
            for index in range(total):
                box: Locator = boxes.nth(index)
                try:
                    text: str = box.locator(".checklist-text").inner_text(timeout=500).strip()
                except PlaywrightError:
                    continue
                if text == name:
                    target = box
                    break
            if target is None:
                logger.warning("被代理人勾选列表中未找到「%s」", name)
                all_ok = False
                continue
            if not self._ensure_checked(page, target):
                logger.warning("被代理人「%s」勾选失败", name)
                all_ok = False
        return all_ok

    @staticmethod
    def _ensure_checked(page: Page, target: Locator) -> bool:
        """确保一个勾选项处于选中状态（点击后回读校验，最多尝试 2 次）。

        Args:
            page: 当前页面对象。
            target: 勾选项行定位器（uni-label.checklist-box）。

        Returns:
            已选中返回 True；失败返回 False。
        """

        def _state() -> str:
            """读取勾选项当前状态签名（行 class / 勾选框 class / 原生 checked）。"""
            return str(
                target.evaluate(
                    """(el) => {
                        const box = el.querySelector('.checkbox__inner')
                            || el.querySelector('.uni-checkbox-input');
                        const native = el.querySelector('input[type="checkbox"]');
                        return JSON.stringify([
                            el.className, box ? box.className : '',
                            native ? native.checked : null,
                        ]);
                    }"""
                )
            )

        def _known_checked() -> bool:
            """按组件常见选中类名判断是否已选中。"""
            return bool(
                target.evaluate(
                    """(el) => el.classList.contains('is-checked')
                       || !!el.querySelector(
                           '.checkbox__inner-checked, .uni-checkbox-input-checked')
                       || (() => { const i = el.querySelector('input[type="checkbox"]');
                                   return i ? i.checked : false; })()"""
                )
            )

        try:
            checked: bool = _known_checked()
            # 点击目标逐级回退：整行 → 勾选框图标 → 文字区（不同站点版本的响应元素不同）；
            # 每次点击后若状态已变化即停止，避免二次点击把已勾选项取消
            click_targets: tuple[Locator, ...] = (
                target,
                target.locator(".checkbox__inner").first,
                target.locator(".checklist-content").first,
            )
            for click_target in click_targets:
                if checked:
                    break
                state_before: str = _state()
                try:
                    click_target.click(timeout=3_000)
                except PlaywrightError as error:
                    logger.warning("勾选项点击失败：%s", str(error)[:160])
                    continue
                page.wait_for_timeout(400)
                # 未选中态下点击一次即为选中：已知类名命中，或状态确实发生变化
                checked = _known_checked() or _state() != state_before
                if not checked:
                    page.wait_for_timeout(600)
                    checked = _known_checked() or _state() != state_before
            if not checked:
                logger.warning("勾选项点击后状态未变化（class=%s）", _state()[:160])
        except PlaywrightError:
            return False
        return checked

    def _cancel_party_form(self, page: Page) -> None:
        """收起未完成填写的当事人表单（点「取消」），避免影响下一位当事人的添加。

        多被告/第三人场景下逐个打开表单：前一份表单残留会让后续「添加法人/
        自然人」按钮点在旧表单上。此方法尽力点击「取消」，失败仅记调试日志。

        Args:
            page: 当前页面对象。
        """
        cancel_sels: tuple[str, ...] = (
            'uni-button:has-text("取消") >> visible=true',
            'uni-view:has-text("取消") >> visible=true',
        )
        for sel in cancel_sels:
            try:
                if page.locator(sel).count() > 0:
                    if self._try_click(page, sel, 3_000):
                        page.wait_for_timeout(500)
                        logger.debug("已点「取消」收起当事人表单")
                        return
            except PlaywrightError:
                continue

    def _choose_normal_filing(self, page: Page, result: FilingResult) -> None:
        """步骤⑦：选择"普通立案"方式（要素式立案暂不支持自动填写）。

        真实流程中该选择通常已在须知之后的「请选择立案方式」页完成
        （_choose_prepared_complaint 选择「已准备诉状」）；此处兜底处理
        残留的立案方式选项（普通立案 / 已准备诉状卡片），均不存在则视为无需选择。

        selector_map 键：normal_filing_option、prepared_complaint_option、
        element_filing_choice。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        self._settle(page)
        if self._answer_element_filing_prompt(page):
            if self._wait_wizard_step(page, "选择立案案由"):
                return
            self._degrade(
                result, "选择立案方式",
                "已处理要素式立案提示，但页面未进入「选择立案案由」，请人工处理后确认。",
            )
            return
        prepared_sel: str = self._selector(
            "prepared_complaint_option", '.fd-lafs-container .fd-item:has-text("已准备诉状")'
        )
        option_sel: str = self._selector("normal_filing_option", "text=普通立案")
        try:
            for sel in (option_sel, prepared_sel):
                if page.locator(f"{sel} >> visible=true").count() > 0:
                    page.locator(sel).first.click(timeout=8000)
                    logger.info("已选择立案方式（兜底处理）：%s", sel)
                    return
        except PlaywrightError:
            logger.warning("点击立案方式选项失败，降级为人工", exc_info=True)
            self._degrade(
                result, "选择立案方式",
                "请人工选择「普通立案 / 已准备诉状」方式（要素式立案暂不支持自动填写），完成后确认。",
            )
            return
        logger.info("未出现独立的立案方式选项，无需选择")

    def _dismiss_toast(self, page: Page) -> None:
        """等待站点"上传中/上传成功"提示（uni-toast）消失，长驻提示则移除。

        站点每次上传后会弹出 toast 提示，其半透明遮罩（.uni-mask）会拦截对
        上传磁贴的点击。正常提示几秒内自动消失；个别提示设置了超长 duration
        （data-duration≈永久），此时通过 JS 移除该提示层——仅移除展示性
        遮罩，不涉及验证码/人脸/提交等任何安全机制。

        Args:
            page: 当前页面对象。
        """
        try:
            page.wait_for_selector("uni-toast >> visible=true", state="detached", timeout=6_000)
            return
        except PlaywrightError:
            pass
        try:
            removed: int = page.evaluate(
                "() => { const list = document.querySelectorAll('uni-toast');"
                " const n = list.length; list.forEach((el) => el.remove()); return n; }"
            )
            if removed:
                logger.info("已移除站点的长驻上传提示遮罩（uni-toast ×%d）", removed)
        except PlaywrightError:
            logger.debug("移除上传提示遮罩失败，继续尝试点击", exc_info=True)

    def _upload_materials(self, page: Page, result: FilingResult) -> None:
        """步骤⑧：按类别上传诉讼材料（点"+"磁贴捕获文件选择器后注入文件）。

        站点材料页按类别分区块（uni-view.uni-section）：起诉状 / 当事人身份证明 /
        委托手续和身份材料 / 证据材料 / 其他材料；各区块的上传磁贴为
        .fd-btn-add，点击后动态挂载文件选择框，故用 expect_file_chooser
        捕获后注入文件路径（绕过原生文件对话框）。

        自动上传范围：按《立案材料准备清单》关键字规则把证据目录文件归类
        （起诉状/当事人身份证明/委托手续和身份材料/送达地址确认书/其他材料/证据材料），
        归入哪个类别就上传到哪个栏目区块；起诉状栏用户自带时优先于程序生成的 docx。
        目录中没有对应文件的类别留待人工补传。

        selector_map 键：upload_section_起诉状 / upload_section_证据材料 等
        （类别区块定位，默认按区块标题文本匹配）。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        self._settle(page)
        # 先校验确实位于材料上传页，避免页面未翻页时误报进入本阶段
        if not self._wait_wizard_step(page, "上传诉讼材料"):
            current: str = self._current_wizard_step(page) or "未知页面"
            self._degrade(
                result, "上传诉讼材料",
                f"页面未进入「上传诉讼材料」（当前停留在「{current}」），请人工处理后确认。",
            )
            return
        complaint_path: Path = (
            self.settings.output_dir / f"民事起诉状_{self.case_info.case_number_alias}.docx"
        )
        # 按清单关键字规则归类证据目录文件（界面扫描结果），桶 = 网站上传栏目
        from filing.evidence_classifier import (
            CATEGORY_LABELS,
            classify_file,
        )

        buckets: dict[str, list[Path]] = {key: [] for key in CATEGORY_LABELS}
        for item in self.case_info.evidence:
            buckets[classify_file(item.file_path.name)].append(item.file_path)
        # 起诉状栏固定上传程序生成的标准起诉状 docx（文字版）。
        # 站点会 OCR 上传的起诉状来生成当事人草稿，手写/扫描件容易把受托人、
        # 代理人误识别为原告，生成一张无法删除的「原告（待补全）」草稿并卡住流程。
        if complaint_path.is_file():
            buckets["complaint"] = [complaint_path]
            logger.info("起诉状栏上传程序生成的标准文书：%s", complaint_path.name)
        else:
            logger.warning("未找到生成的起诉状 docx，沿用材料目录中的起诉状文件")
        category_files: dict[str, list[Path]] = {
            label: buckets[key] for key, label in CATEGORY_LABELS.items() if buckets[key]
        }
        uploaded: list[str] = []
        # 站点页面缺失栏目而未能上传的文件（类别 → 文件列表），用于明确点名提示
        skipped_sections: dict[str, list[Path]] = {}
        # 单个文件上传失败（如磁贴被遮挡、文件选择器未弹出），不中断其余文件
        failed_files: list[tuple[str, Path]] = []
        for category, files in category_files.items():
            if not files:
                continue
            section_sel: str = self._selector(
                f"upload_section_{category}", f'uni-view.uni-section:has-text("{category}")'
            )
            plus_sel: str = f"{section_sel} .fd-btn-add"
            if page.locator(f"{plus_sel} >> visible=true").count() == 0:
                logger.warning("未找到类别「%s」的上传磁贴，跳过", category)
                skipped_sections[category] = files
                continue
            done_count: int = 0
            for file_path in files:
                # 站点在上传后弹出"上传成功"提示（uni-toast），其遮罩会拦截下一次
                # 点击：先等它消失，长驻提示则移除，再点下一个上传磁贴
                self._dismiss_toast(page)
                try:
                    # 点击磁贴触发动态文件选择框并注入文件（一次一个，逐个展示）
                    with page.expect_file_chooser(timeout=8_000) as fc_info:
                        page.locator(f"{plus_sel} >> visible=true").first.click(timeout=5000)
                    fc_info.value.set_files([str(file_path)])
                    page.wait_for_timeout(800)
                    done_count += 1
                except PlaywrightError:
                    logger.warning("上传文件失败：%s", file_path.name, exc_info=True)
                    failed_files.append((category, file_path))
            if done_count:
                uploaded.append(f"{category}×{done_count}")
                logger.info("已上传类别「%s」共 %d 个文件", category, done_count)
        # 站点未显示栏目而漏传的文件：明确点名（文件名 + 应去栏目），避免人工遗漏
        skip_hints: list[str] = [
            f"站点未显示「{CATEGORY_LABELS[category]}」栏目，以下 {len(files)} 个文件未自动上传："
            f"{'、'.join(path.name for path in files[:6])}，请人工处理"
            for category, files in skipped_sections.items()
        ]
        # 上传失败的文件同样逐一点名（不中断其余文件，尽力多传）
        skip_hints.extend(
            f"「{CATEGORY_LABELS[category]}」文件上传失败：{path.name}，请人工补传"
            for category, path in failed_files
        )
        # 逐栏目核对页面磁贴数量与预期是否一致（上传成功的磁贴带 fd-file-cursor 类名）
        verify_failed: list[str] = []
        for category, files in category_files.items():
            if category in skipped_sections:
                continue
            verify_section_sel: str = self._selector(
                f"upload_section_{category}", f'uni-view.uni-section:has-text("{category}")'
            )
            count_sel: str = f"{verify_section_sel} .fd-file-container.fd-file-cursor"
            try:
                actual: int = page.locator(count_sel).count()
            except PlaywrightError:
                actual = -1
            if actual < len(files):
                verify_failed.append(
                    f"{CATEGORY_LABELS[category]}（页面 {max(actual, 0)} 个 / 预期 {len(files)} 个）"
                )
        if uploaded and not verify_failed and not skip_hints:
            # 全部上传成功且数量核对一致：自动点「下一步」进入完善案件信息页，
            # 不再打断人工（材料无误时无需确认）
            next_sels: tuple[str, ...] = (
                'uni-button.fd-btn-container:has-text("下一步") >> visible=true',
                'uni-button:has-text("下一步") >> visible=true',
            )
            advanced: bool = False
            # 翻页偶发不生效（站点无响应/校验提示闪现）：最多重试 3 次，重试前清理遮挡
            for _attempt in range(3):
                if any(self._try_click(page, sel, 5_000) for sel in next_sels):
                    advanced = self._wait_wizard_step(
                        page, "完善案件信息", timeout_ms=15_000
                    )
                if advanced:
                    break
                page.wait_for_timeout(3_000)
                self._dismiss_popups(page)
                # 记录站点提示文本（如"请上传XX"），便于诊断翻页被拦原因
                try:
                    toast_text: str = page.locator(".uni-toast, uni-toast").first.inner_text(
                        timeout=1_000
                    )
                    if toast_text.strip():
                        logger.warning("站点提示：%s", toast_text.strip()[:80])
                        self.hooks.log(f"站点提示：{toast_text.strip()[:80]}")
                except PlaywrightError:
                    pass
                logger.warning("上传页自动翻页第 %d 次未生效，重试", _attempt + 1)
            if advanced:
                logger.info("材料全部上传且各栏目数量核对一致，已自动进入「完善案件信息」页")
                return
            # 翻页未生效（站点可能弹出校验提示拦截）：留快照转人工
            self._snapshot_current("上传材料_自动下一步未生效")
            self._degrade(
                result, "补传身份证明材料",
                "材料已全部自动上传并核对一致，但未能自动进入下一页"
                "（可能站点弹出了校验提示）。请在浏览器中按提示处理后点「下一步」，再确认继续"
                "（进入「完善案件信息」页后程序自动继续，无需再点按钮）。",
                done_check=lambda: self._current_wizard_step(page) == "完善案件信息",
            )
            return
        if uploaded or skip_hints:
            # 未自动上传的必传栏目逐一点名，避免人工遗漏
            missing: list[str] = [
                label
                for label in ("当事人身份证明", "委托手续和身份材料", "送达地址确认书")
                if label not in category_files
            ]
            parts: list[str] = []
            if uploaded:
                parts.append(
                    f"已自动上传：{'、'.join(uploaded)}（按文件名归类分栏）。"
                    "请在浏览器中核对材料无误后点「下一步」进入完善案件信息页"
                )
            if skip_hints:
                parts.append("；".join(skip_hints))
            if missing:
                parts.append(f"以下栏目还需补传：{'、'.join(missing)}")
            hint: str = "。".join(parts) + "。完成后点「完成/归档」。"
            self._degrade(result, "补传身份证明材料", hint)
        else:
            self._degrade(
                result, "上传诉讼材料",
                "请人工上传带 * 必传材料：起诉状"
                f"{'（已生成于 ' + str(complaint_path) + '）' if complaint_path.is_file() else '（请先执行材料准备或使用在线制作）'}"
                "、当事人身份证明、证据材料（打包目录见日志），完成后确认。",
            )

    def _wait_manual_submit(self, page: Page, result: FilingResult) -> None:
        """阶段9：轮询检测人工提交后的"提交成功"页。

        用户在浏览器中核对并点击「提交」（如遇短信验证码/人脸核验一并人工完成），
        程序每 1 秒检测一次（间隔短便于在用户关闭浏览器前及时确认提交结果）：
        以向导步骤条「进行中」标题走到第 7 步「提交成功」
        为准（不能直接搜页面全文——步骤条标题本身含"提交成功"，每页都有，
        直接搜全文会在完善案件信息页误判为已提交）。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        # 流程的结束条件是用户关闭浏览器窗口：提交后平台还有若干页面需要人工点击，
        # 程序不介入，只在浏览器关闭时收尾。等待期间尽力识别「提交成功」，
        # 识别到即回填回执与台账建议；没识别到也照常结束，由用户到平台确认。
        snapshot_done: bool = False
        next_remind: float = time.monotonic() + _SUBMIT_REMIND_SECONDS
        while True:
            # 用户点了「中止」：立即结束当前流程
            if self.hooks.is_cancelled():
                raise FlowCancelled("用户中止了立案流程")
            # 用户关闭浏览器窗口：流程正常结束（提交结果以平台「我的立案」为准）
            if not self._browser_alive():
                self.hooks.log("浏览器窗口已关闭，立案流程结束")
                return
            try:
                current_step: str = self._current_wizard_step(page)
                if current_step == _SUBMIT_SUCCESS_TEXT:
                    result.submit_success_detected = True
                    result.messages.append("页面检测到「提交成功」（步骤条已进行到最后一步）")
                    logger.info("人工提交已确认（检测到提交成功页）")
                    return
                # 进入预览和提交页时留一次页面快照（校准「案件名称」等字段用）
                if not snapshot_done and current_step == "预览和提交":
                    snapshot_done = True
                    self._snapshot_current("预览和提交")
                    # 浏览器前置并弹窗提醒人工复核（不阻塞：流程继续轮询提交结果）
                    self._bring_front(page)
                    self.hooks.notify_review(
                        "请核对「预览和提交」页的全部信息；确认无误后请在浏览器中"
                        "点击「提交」（如遇短信验证码/人脸核验请一并人工完成）。"
                        "提交后的后续页面按平台提示操作即可，全部办完后关闭浏览器窗口，流程自动结束。"
                    )
            except PlaywrightError:
                logger.debug("提交状态检测暂时失败，继续轮询")
            if time.monotonic() >= next_remind:
                next_remind += _SUBMIT_REMIND_SECONDS
                self.hooks.log(
                    f"已等待 {_SUBMIT_REMIND_SECONDS // 60} 分钟：提交并办完平台后续页面后，"
                    "关闭浏览器窗口即可结束本单；不再继续请点「中止」",
                )
                logger.info("等待人工提交超过 %d 秒，继续等待", _SUBMIT_REMIND_SECONDS)
            page.wait_for_timeout(1000)

    def _browser_alive(self) -> bool:
        """浏览器是否仍然打开（无探测能力时视为打开，避免误判结束）。"""
        alive: Callable[[], bool] | None = self.hooks.browser_alive
        return True if alive is None else bool(alive())

    def _hold_browser_open(self, context: BrowserContext) -> None:
        """提交成功后保持浏览器打开，由用户办完平台后续页面并自行关闭窗口。

        每 1 秒检测一次浏览器是否已被用户关闭；检测到关闭（或连接异常）
        即返回，由会话上下文管理器完成收尾。等待期间界面阶段栏与日志区
        均提示当前处于「保持浏览器打开」状态。

        Args:
            context: 浏览器上下文（用户关闭窗口后浏览器连接随之断开）。
        """
        self._announce(10, "已提交成功；办完平台后续页面后关闭浏览器窗口，再点「完成/归档」")
        self.hooks.log(
            "√ 提交成功！平台后续页面按提示点完即可；全部办完后关闭浏览器窗口，"
            "再回到本页点「完成/归档」（会同时回填台账并上传微盘），之后即可开始下一单"
        )
        logger.info("立案成功，浏览器保持打开，等待用户关闭窗口")
        while True:
            # 中止请求同样结束等待：否则用户点「中止」后仍要手动关浏览器才能开始下一单
            if self.hooks.is_cancelled():
                break
            if not self._browser_alive():
                break
            try:
                # browser 是 property（非方法），误加括号会抛 TypeError
                browser = context.browser
                if browser is None or not browser.is_connected():
                    break
            except PlaywrightError:
                break
            time.sleep(1)
        self.hooks.log("√ 浏览器已关闭，正在收尾")

    def _capture_result(self, page: Page, result: FilingResult) -> None:
        """提交后截图回执并尝试提取立案登记号。

        Args:
            page: 当前页面对象。
            result: 流程结果 accumulator。
        """
        receipt_path: Path = self.settings.output_dir / (
            f"立案回执_{self.case_info.case_number_alias}.png"
        )
        try:
            page.wait_for_load_state("networkidle", timeout=20_000)
        except PlaywrightError:
            logger.info("提交后页面未进入 networkidle，按当前状态截图")
        try:
            page.screenshot(path=str(receipt_path), full_page=True)
        except PlaywrightError as error:
            # 截图途中浏览器被用户关闭：不影响流程结束
            logger.warning("回执截图失败（浏览器可能已关闭）：%s", error)
            result.messages.append("浏览器已关闭，未截取到回执截图")
            return
        result.receipt_path = receipt_path
        logger.info("立案回执截图已保存：%s", receipt_path)

        try:
            page_text: str = page.content()
        except PlaywrightError:
            return
        matched = _REGISTRATION_PATTERN.search(page_text)
        if matched:
            result.registration_number = matched.group(0)
            result.messages.append(f"疑似立案登记号：{result.registration_number}（请人工核对）")
            logger.info("提取到疑似立案登记号：%s", result.registration_number)
        elif not result.submit_success_detected:
            result.messages.append(
                "未检测到立案登记号，请以回执截图为准，"
                "并稍后在「我的立案」中确认状态（GUI 可点击状态查询）。"
            )
