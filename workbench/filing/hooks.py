"""流程钩子模块：为立案流程提供 UI 无关的阶段上报与人工等待机制。

- CLI 场景：默认 FlowHooks 用终端 input() 等待人工；
- GUI 场景：子类重写 wait_manual / on_stage，通过线程安全队列驱动界面，
  人工等待用 threading.Event 阻塞工作线程，由界面按钮恢复。
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from filing.browser import pause_for_manual

logger: logging.Logger = logging.getLogger(__name__)


class FlowCancelled(RuntimeError):
    """用户要求中止当前立案流程（如弹窗中选择"重新立案"）时抛出。"""


class FlowHooks:
    """立案流程钩子基类（CLI 默认实现）。

    工作线程中调用，实现方需自行保证线程安全。

    Attributes:
        browser_alive: 浏览器存活探测回调（返回 True 表示浏览器仍打开），
            由立案流程在启动浏览器会话前注入；None 表示无探测能力
            （CLI 场景），人工等待不做浏览器存活检测。
    """

    browser_alive: Callable[[], bool] | None = None
    # 人工步骤的自动完成探测（返回 True 表示页面已走出人工步骤，可自动继续）；
    # 由立案流程在转人工前注入，None 表示该步骤只能靠人工确认放行。
    done_check: Callable[[], bool] | None = None

    def on_stage(self, index: int, name: str, detail: str = "") -> None:
        """阶段变化回调。

        Args:
            index: 阶段序号（1 起，对应 STAGE_NAMES）。
            name: 阶段名称。
            detail: 附加说明。
        """
        logger.info("[阶段 %d] %s %s", index, name, detail)

    def wait_manual(self, message: str) -> None:
        """人工介入等待（阻塞工作线程直至人工完成）。

        CLI 默认实现：终端回车确认。

        Args:
            message: 需要人工完成的操作说明。
        """
        pause_for_manual(message)

    def notify_review(self, message: str) -> None:
        """人工复核通知（不阻塞工作线程，仅提醒界面弹窗）。

        适用场景：流程继续后台轮询、同时需要用户去浏览器复核的点
        （如"预览和提交"页等待人工点击提交）。CLI 默认实现：仅写日志。

        Args:
            message: 复核操作说明。
        """
        logger.info("【人工复核】%s", message)

    def log(self, text: str) -> None:
        """过程日志回调（CLI 默认实现：写日志文件）。

        GUI 子类会把日志转发到界面日志区；基类默认落盘，保证
        CLI 模式下流程中的提示不会丢失。

        Args:
            text: 日志内容。
        """
        logger.info("%s", text)

    def is_cancelled(self) -> bool:
        """查询用户是否已请求中止当前流程（轮询点周期检查）。

        Returns:
            True 表示已请求中止（调用方应抛出 FlowCancelled）。
        """
        return False

    def on_submit_success(self) -> None:
        """检测到「提交成功」回调（不阻塞工作线程，仅提醒界面引导收尾）。

        界面借此关闭残留的复核弹窗，并给出收尾指引：核对立案状态 →
        关闭浏览器窗口 → 点「完成/归档」回填台账并上传微盘 → 开始下一单。
        CLI 默认实现：仅写日志。
        """
        logger.info("【提交成功】请核对立案状态，关闭浏览器窗口后点「完成/归档」")

    def on_done(self, success: bool, message: str) -> None:
        """流程结束回调。

        Args:
            success: 是否成功。
            message: 结果说明。
        """
        logger.info("流程结束（success=%s）：%s", success, message)


def build_stage_names() -> tuple[str, ...]:
    """返回立案流程的十个标准阶段名（与 filing_flow.STAGE_NAMES 一致）。

    Returns:
        阶段名称元组。
    """
    return (
        "登录检测",
        "材料准备",
        "进入在线立案",
        "选择法院与申请人",
        "勾选立案须知",
        "选择立案案由",
        "选择立案方式",
        "上传诉讼材料",
        "等待人工提交",
        "回执归档",
    )
