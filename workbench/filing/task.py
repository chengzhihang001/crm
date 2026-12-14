"""立案任务管理：后台线程、阶段状态机、人工等待与结果留档。

设计要点：
- 与源项目不同，这里没有 Qt/Tk 界面线程，立案流程跑在独立守护线程里，
  由 ``FilingTaskManager`` 维护状态快照，前端通过 HTTP 轮询 ``status()``；
- 人工介入点（补传材料、浏览器内提交）用 ``threading.Event`` 阻塞工作线程，
  前端点「已完成，继续」经 ``ack_manual()`` 放行；
- 登录凭据由调用方从账号库解密后注入内存，只在本次任务的配置副本中存活；
- 所有事件（阶段、日志、等待、结果）都写进内存环形缓冲与每日日志文件，
  失败时把异常摘要返回前端，不让工作线程静默退出。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from filing.complaint_parser import ComplaintParser, ParsedComplaint
from filing.doc_generator import DocGenerator
from filing.browser import IdentityMismatchError
from filing.evidence_classifier import (
    CATEGORY_LABELS,
    SUPPORTED_SUFFIXES,
    classify_file,
)
from filing.flow import STAGE_NAMES, FilingFlow, FilingResult
from filing.hooks import FlowCancelled, FlowHooks
from filing.material_packer import MaterialPacker
from filing.models import Agent, CaseInfo, Party
from filing.settings import FilingSettings
from filing import validators

logger: logging.Logger = logging.getLogger(__name__)

# 内存日志缓冲上限（前端按 seq 增量拉取）
_LOG_BUFFER_SIZE: int = 600
# 历史记录保留条数
_HISTORY_LIMIT: int = 200
# 人工等待轮询间隔（秒）：用于同时探测中止请求与浏览器是否被关闭
_MANUAL_POLL_SECONDS: float = 0.5


class _TaskHooks(FlowHooks):
    """把立案流程的钩子回调转发到任务管理器的状态机。

    Attributes:
        _manager: 所属任务管理器。
    """

    def __init__(self, manager: FilingTaskManager) -> None:
        """初始化钩子。

        Args:
            manager: 任务管理器实例。
        """
        super().__init__()
        self._manager: FilingTaskManager = manager

    def on_stage(self, index: int, name: str, detail: str = "") -> None:
        """阶段变化：更新当前阶段与进度。

        Args:
            index: 阶段序号（1 起）。
            name: 阶段名称。
            detail: 附加说明。
        """
        self._manager._on_stage(index, name, detail)

    def wait_manual(self, message: str) -> None:
        """阻塞等待人工完成操作（由前端确认放行）。

        Args:
            message: 需要人工完成的操作说明。
        """
        self._manager._wait_manual(message)

    def notify_review(self, message: str) -> None:
        """非阻塞提醒：请在浏览器中复核并提交。

        Args:
            message: 复核说明。
        """
        self._manager._on_review(message)

    def log(self, text: str) -> None:
        """过程日志转发。

        Args:
            text: 日志内容。
        """
        self._manager._add_log(text)

    def is_cancelled(self) -> bool:
        """查询是否已请求中止。

        Returns:
            True 表示用户已点击中止。
        """
        return self._manager._abort.is_set()

    def on_submit_success(self) -> None:
        """检测到提交成功。"""
        self._manager._on_submit_success()

    def on_done(self, success: bool, message: str) -> None:
        """流程结束回调。

        Args:
            success: 是否成功。
            message: 结果说明。
        """
        self._manager._add_log(message, level="ok" if success else "warn")


class FilingTaskManager:
    """管理一次立案任务的后台线程与状态。

    Attributes:
        _settings: 立案配置（不含登录凭据）。
        _lock: 状态读写锁。
        _thread: 工作线程。
        _abort: 中止信号。
        _ack_event: 人工等待放行信号。
        _logs: 日志环形缓冲。
    """

    def __init__(self, settings: FilingSettings) -> None:
        """初始化任务管理器。

        Args:
            settings: 立案配置（登录凭据在 start 时注入副本）。
        """
        self._settings: FilingSettings = settings
        settings.ensure_dirs()
        self._lock: threading.Lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._abort: threading.Event = threading.Event()
        self._ack_event: threading.Event = threading.Event()
        self._hooks: _TaskHooks = _TaskHooks(self)
        # 登录成功后的账号入库回调（由 server 注入：写账号库并 DPAPI 加密落盘）
        self.account_saver: Callable[[str, str, str, str], None] | None = None
        # 台账回填建议回调（由 server 注入）：入参为（案件信息、流程结果），
        # 返回候选行与待写字段；返回 None 表示本次不做台账回填。
        self.ledger_suggester: (
            Callable[[CaseInfo, FilingResult], dict[str, Any] | None] | None
        ) = None
        self._logs: deque[dict[str, Any]] = deque(maxlen=_LOG_BUFFER_SIZE)
        self._log_seq: int = 0
        self._history_path: Path = settings.data_dir / "history.json"
        self._state: dict[str, Any] = self._idle_state()
        self._configure_file_logging()

    # ---- 对外接口 ----

    def prepare(self, folder: str, parse_complaint: bool = True) -> dict[str, Any]:
        """扫描案件文件夹、归类材料，并按需解析起诉状。

        Args:
            folder: 本地案件文件夹路径。
            parse_complaint: 是否调用大模型解析文件夹内的起诉状。

        Returns:
            含文件清单、归类统计与解析结果的字典。

        Raises:
            ValueError: 目录不存在或不是文件夹时抛出。
            RuntimeError: 诉状解析失败时（错误信息随返回值给出，不阻断扫描）。
        """
        root: Path = Path(folder).expanduser()
        if not root.is_dir():
            raise ValueError(f"案件文件夹不存在：{root}")
        files: list[dict[str, Any]] = []
        for path in sorted(root.rglob("*"), key=lambda p: str(p)):
            if not path.is_file():
                continue
            if path.name.startswith("."):
                continue
            suffix: str = path.suffix.lower()
            category: str = classify_file(path.name)
            files.append({
                "name": path.name,
                "path": str(path),
                "category": category,
                "label": CATEGORY_LABELS[category],
                "suffix": suffix,
                "supported": suffix in SUPPORTED_SUFFIXES,
                "size": path.stat().st_size,
            })
        counts: dict[str, int] = {}
        for item in files:
            counts[item["label"]] = counts.get(item["label"], 0) + 1
        summary: list[dict[str, Any]] = [
            {"label": label, "count": counts[label]}
            for label in CATEGORY_LABELS.values() if counts.get(label)
        ]
        parsed: ParsedComplaint | None = None
        parse_error: str = ""
        complaint: dict[str, Any] | None = next(
            (item for item in files
             if item["category"] == "complaint"
             and item["suffix"] in (".docx", ".pdf")),
            None,
        )
        if parse_complaint and complaint is not None:
            try:
                self._add_log(f"正在解析诉状：{complaint['name']}")
                parsed = ComplaintParser(self._settings).parse(
                    Path(complaint["path"]),
                    progress_cb=lambda text: self._add_log(f"诉状解析：{text}"),
                )
                self._add_log("诉状解析完成，已回填法院/案由/当事人", level="ok")
            except (ValueError, FileNotFoundError, RuntimeError, OSError) as error:
                parse_error = str(error)
                self._add_log(f"诉状解析失败：{parse_error}", level="warn")
        return {
            "ok": True,
            "folder": str(root),
            "files": files,
            "summary": summary,
            "complaint": complaint,
            "parsed": parsed.model_dump() if parsed is not None else None,
            "parse_error": parse_error,
        }

    def update_settings(self, settings: FilingSettings) -> None:
        """热更新立案配置（设置保存后由服务端调用）。

        运行中的任务在启动时已持有配置副本，不受影响；之后的诉状解析与
        新任务立即使用新配置（例如识别引擎的 Key / 模型改了无需重启程序）。

        Args:
            settings: 新的立案配置（不含登录凭据）。
        """
        settings.ensure_dirs()
        self._settings = settings

    def forget_session(self, account_type: str, account: str) -> bool:
        """删除指定账号的登录会话文件（账号从账号库移除时一并清理）。

        Args:
            account_type: 账号类型（personal/legal/lawyer）。
            account: 登录账号（明文，仅用于计算会话文件名摘要）。

        Returns:
            是否实际删除了会话文件；文件不存在时返回 False。
        """
        from filing.browser import session_state_path

        settings: FilingSettings = self._settings.with_credentials(
            account_type, account, "",
        )
        path = session_state_path(settings)
        if path is None or not path.exists():
            return False
        try:
            path.unlink()
        except OSError as e:
            self._add_log(f"清理登录会话失败：{path.name}（{e}）", level="warn")
            return False
        return True

    def start(
        self,
        case_payload: dict[str, Any],
        account_type: str,
        account: str,
        password: str,
        holder_name: str = "",
        generate_docs: bool = True,
    ) -> dict[str, Any]:
        """启动一次立案流程（后台线程）。

        Args:
            case_payload: 前端提交的案件信息（CaseInfo 结构）。
            account_type: 登录账号类型（personal/legal/lawyer）。
            account: 登录账号。
            password: 登录密码。
            holder_name: 账号的平台实名人（登录后核对登录人用，可空）。
            generate_docs: 是否生成起诉状/证据清单并打包材料。

        Returns:
            含 ok 与当前状态的字典。

        Raises:
            ValueError: 案件信息校验失败或已有任务在运行。
        """
        with self._lock:
            # 「中止中」也视为占用：旧线程可能还卡在人工等待或保持浏览器打开，
            # 此时放行新任务会让两个流程共用同一份状态/日志，旧流程的中止标记还会被清掉
            #
            # 校验与状态占用必须在同一把锁内完成：校验放到锁外时，两个并发请求
            # 会同时通过「无任务在运行」的检查，随后各自启动一个立案流程。
            thread: threading.Thread | None = self._thread
            if self._state["state"] in ("running", "waiting", "aborting") or (
                thread is not None and thread.is_alive()
            ):
                raise ValueError("已有立案任务在运行，请先等待完成或点击中止")
            try:
                case_info: CaseInfo = CaseInfo.model_validate(case_payload)
            except Exception as error:  # pydantic 校验错误需原样展示给用户修正
                raise ValueError(_format_validation_error(error)) from error
            self._abort.clear()
            self._ack_event.clear()
            self._logs.clear()
            self._log_seq = 0
            self._state = {
                **self._idle_state(),
                "state": "running",
                "started_at": time.time(),
                "case": {
                    "alias": case_info.case_number_alias,
                    "court": case_info.court_name,
                    "cause": case_info.cause_of_action,
                    "amount": case_info.lawsuit_amount,
                    "parties": len(case_info.parties),
                },
                "account": account_type,
                "account_masked": _mask_account(account),
            }
        self._add_log(
            f"开始立案：{case_info.court_name} / {case_info.cause_of_action}"
            f" / 标的额 {case_info.lawsuit_amount:g} 元"
        )
        settings: FilingSettings = self._settings.with_credentials(
            account_type, account, password, holder_name,
            applicant_type=case_info.applicant_type.value,
        )
        self._thread = threading.Thread(
            target=self._run,
            args=(settings, case_info, bool(generate_docs)),
            name="filing-task",
            daemon=True,
        )
        self._thread.start()
        return {"ok": True, **self.status(0)}

    def start_login(
        self,
        account_type: str,
        account: str,
        password: str,
        holder_name: str = "",
        remember: bool = True,
    ) -> dict[str, Any]:
        """启动「登录/保存」任务：只完成人工登录并保存会话，不开始立案。

        复刻原工具语义（已经用户确认）：复用已保存会话，未登录才填充凭据
        等待人工验证码；登录成功后把账号存入本机账号库（DPAPI 加密落盘，
        同账号覆盖更新，保留旧备注与证件号码）。

        Args:
            account_type: 账号类型（personal/legal/lawyer）。
            account: 登录账号。
            password: 登录密码。
            holder_name: 户名（入库用，可为空）。
            remember: 是否把账号写入账号库。

        Returns:
            含 ok 与当前状态的字典。

        Raises:
            ValueError: 已有任务在运行。
        """
        with self._lock:
            thread: threading.Thread | None = self._thread
            if self._state["state"] in ("running", "waiting", "aborting") or (
                thread is not None and thread.is_alive()
            ):
                raise ValueError("已有立案任务在运行，请先等待完成或点击中止")
            self._abort.clear()
            self._ack_event.clear()
            self._logs.clear()
            self._log_seq = 0
            self._state = {
                **self._idle_state(),
                "state": "running",
                "started_at": time.time(),
                "account": account_type,
                "account_masked": _mask_account(account),
                "login_only": True,
            }
        self._add_log("开始登录：将打开浏览器，请完成验证码与登录")
        settings: FilingSettings = self._settings.with_credentials(
            account_type, account, password, holder_name
        )
        self._thread = threading.Thread(
            target=self._run_login,
            args=(settings, holder_name, bool(remember)),
            name="filing-login",
            daemon=True,
        )
        self._thread.start()
        return {"ok": True, **self.status(0)}

    def _run_login(
        self, settings: FilingSettings, holder_name: str, remember: bool
    ) -> None:
        """登录任务线程：会话有效即保存；超时或关窗按原工具文案收尾。

        Args:
            settings: 注入了登录凭据的配置副本。
            holder_name: 户名（入库用）。
            remember: 是否把账号写入账号库。
        """
        from filing.browser import BrowserManager

        try:
            manager = BrowserManager(settings)
            with manager.session(load_state=True) as (page, _context):
                if manager.ensure_logged_in(page, timeout_seconds=300, notify=self._add_log):
                    # 登录成功即保存会话（不等关窗：用户手动关窗后无法再导出会话）
                    if manager.state_path is not None:
                        try:
                            manager.save_session(_context)
                        except Exception as error:  # 保存失败不影响登录结果
                            self._add_log(f"登录会话保存失败：{error}", level="warn")
                    # 会话由 session() 上下文在退出时按账号分文件保存
                    if remember and self.account_saver is not None and settings.account:
                        try:
                            self.account_saver(
                                settings.account_type, settings.account,
                                settings.password, holder_name,
                            )
                            self._add_log("账号已存入本机账号库（密码加密保存）", level="ok")
                        except (OSError, ValueError) as error:
                            self._add_log(f"账号入库失败（不影响登录）：{error}", level="warn")
                    self._add_log("登录态有效，会话已保存。", level="ok")
                    self._finish("done")
                else:
                    self._add_log("等待登录超时，请重试。", level="error")
                    self._finish("error", error="等待登录超时")
        except IdentityMismatchError as error:
            self._add_log(str(error), level="error")
            self._finish("error", error=str(error))
        except Exception as error:  # 工作线程兜底：任何异常都要落到状态里
            text: str = str(error)
            if "closed" in text.lower() or "Target" in text:
                logger.warning("浏览器窗口在登录等待中被关闭")
                self._add_log("浏览器窗口被关闭，登录中止；请重新点击「登录/保存」。", level="warn")
                self._finish("cancelled", error="浏览器窗口被关闭")
            else:
                logger.exception("登录任务失败")
                self._add_log(f"登录失败：{error}", level="error")
                self._finish("error", error=text)

    # ---- 材料目录与档案 ----

    def save_profile(self, folder: str, fields: dict[str, Any]) -> dict[str, Any]:
        """把当前表单存档到材料目录对应的档案文件（复刻「💾 保存案件信息」）。

        档案路径：court/filing/case_profiles/<目录路径哈希>.json（与原工具
        data/output/case_profiles 同构，不污染案件文件夹）。

        Args:
            folder: 材料目录路径。
            fields: 表单字段（前端自由结构，原样存取）。

        Returns:
            含 ok 与档案文件名的字典。

        Raises:
            ValueError: 目录不存在时抛出。
        """
        root: Path = Path(folder).expanduser()
        if not root.is_dir():
            raise ValueError("请先在①诉讼材料中选择有效的材料目录")
        profile_path: Path = self._profile_path_for(root)
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "material_dir": str(root.resolve()),
            "fields": fields,
        }
        profile_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._add_log(f"案件信息已保存：{profile_path.name}（下次选择该目录自动载入）", level="ok")
        return {"ok": True, "profile": profile_path.name}

    def load_profile(self, folder: str) -> dict[str, Any]:
        """读取材料目录对应的案件信息档案（选目录时自动载入）。

        Args:
            folder: 材料目录路径。

        Returns:
            含 exists/fields 的字典；无档案时 exists=False。
        """
        profile_path: Path = self._profile_path_for(Path(folder).expanduser())
        if not profile_path.is_file():
            return {"ok": True, "exists": False, "fields": None}
        try:
            payload: dict[str, Any] = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": True, "exists": False, "fields": None}
        return {"ok": True, "exists": True, "fields": payload.get("fields")}

    def _profile_path_for(self, directory: Path) -> Path:
        """计算材料目录对应的档案路径（与原工具同构：目录路径哈希命名）。

        Args:
            directory: 材料目录绝对路径。

        Returns:
            court/filing/case_profiles/<目录路径哈希>.json。
        """
        digest: str = hashlib.sha256(
            str(directory.resolve()).strip().lower().encode("utf-8")
        ).hexdigest()[:16]
        return self._settings.data_dir / "case_profiles" / f"{digest}.json"

    def copy_into_folder(self, folder: str, file_path: str) -> dict[str, Any]:
        """把所选文件复制到材料目录（复刻「＋ 上传材料」补传语义）。

        同名冲突时不覆盖，自动改名「名称_1.后缀」。

        Args:
            folder: 材料目录路径。
            file_path: 所选文件路径。

        Returns:
            含 ok 与最终文件名的字典。

        Raises:
            ValueError: 目录不存在或源文件不存在时抛出。
        """
        root: Path = Path(folder).expanduser()
        if not root.is_dir():
            raise ValueError("请先在①诉讼材料中选择有效的材料目录")
        source: Path = Path(file_path).expanduser()
        if not source.is_file():
            raise ValueError(f"所选文件不存在：{source}")
        target: Path = root / source.name
        stem: str = source.stem
        suffix: str = source.suffix
        counter: int = 1
        while target.exists():
            target = root / f"{stem}_{counter}{suffix}"
            counter += 1
        shutil.copy2(source, target)
        self._add_log(f"已复制到材料目录：{target.name}", level="ok")
        return {"ok": True, "name": target.name}

    def delete_files(self, paths: list[str], folder: str = "") -> dict[str, Any]:
        """从磁盘永久删除所选文件（复刻「－ 删除所选」，前端已二次确认）。

        只能删除当前材料目录内的文件：清单本来就来自材料目录扫描，目录外的路径
        （含 ``..`` 逃逸、符号链接指向目录外）一律拒绝，避免误删其它案件材料。

        Args:
            paths: 文件路径列表（仅文件，不递归）。
            folder: 当前材料目录（①诉讼材料里选择的目录），必填。

        Returns:
            含 ok 与删除数量的字典。

        Raises:
            ValueError: 清单为空、未给出材料目录或路径不在材料目录内时抛出。
            FileNotFoundError: 文件已不存在时抛出。
        """
        root_text: str = str(folder or "").strip()
        root: Path = Path(root_text).expanduser() if root_text else Path("")
        if not root_text or not root.is_dir():
            raise ValueError("请先在①诉讼材料中选择有效的材料目录")
        base: str = os.path.realpath(str(root))
        clean: list[Path] = [Path(p).expanduser() for p in paths if str(p).strip()]
        if not clean:
            raise ValueError("请先在文件清单中勾选要删除的文件")
        # 先整批校验再删除：不允许出现「删了一半才发现有目录外路径」
        targets: list[str] = []
        for path in clean:
            real: str = os.path.realpath(str(path))
            if real == base or not real.startswith(base + os.sep):
                raise ValueError(f"只能删除材料目录内的文件，已拒绝：{path}")
            if not os.path.isfile(real):
                raise FileNotFoundError(f"文件不存在或已被删除：{path}")
            targets.append(real)
        deleted: int = 0
        for real in targets:
            os.remove(real)
            deleted += 1
            self._add_log(f"已从磁盘删除：{os.path.basename(real)}")
        return {"ok": True, "deleted": deleted}

    def status(self, since: int = 0) -> dict[str, Any]:
        """返回当前任务状态快照。

        Args:
            since: 只返回序号大于该值的日志（用于前端增量刷新）。

        Returns:
            状态字典（含阶段、日志增量、人工等待、结果）。
        """
        with self._lock:
            snapshot: dict[str, Any] = json.loads(json.dumps(self._state, default=str))
            snapshot["logs"] = [item for item in self._logs if item["seq"] > since]
            snapshot["log_seq"] = self._log_seq
            snapshot["stages"] = list(STAGE_NAMES)
            snapshot["total_stages"] = len(STAGE_NAMES)
        return snapshot

    def ack_manual(self) -> dict[str, Any]:
        """确认人工操作已完成，放行被阻塞的工作线程。

        Returns:
            含 ok 与当前状态的字典。
        """
        pending: bool = bool(self._state.get("pending"))
        if pending:
            self._add_log("人工操作已确认，流程继续")
            self._ack_event.set()
        return {"ok": True, "pending": pending}

    def abort(self) -> dict[str, Any]:
        """请求中止当前任务（浏览器窗口随后由流程自行关闭）。

        Returns:
            含 ok 与当前状态的字典。
        """
        self._abort.set()
        self._ack_event.set()
        if self._state["state"] in ("running", "waiting"):
            self._state["state"] = "aborting"
            self._add_log("已请求中止，正在收尾…", level="warn")
        return {"ok": True, **self.status(0)}

    def history(self) -> list[dict[str, Any]]:
        """读取最近的立案记录（新→旧）。

        Returns:
            立案记录列表；文件不存在或损坏时返回空列表。
        """
        try:
            data: Any = json.loads(self._history_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return data if isinstance(data, list) else []

    # ---- 工作线程 ----

    def _run(
        self, settings: FilingSettings, case_info: CaseInfo, generate_docs: bool
    ) -> None:
        """工作线程主体：材料准备 → 十阶段流程 → 结果留档。

        Args:
            settings: 注入了登录凭据的配置副本。
            case_info: 校验通过的案件信息。
            generate_docs: 是否生成文书并打包材料。
        """
        result: FilingResult | None = None
        try:
            if generate_docs:
                self._prepare_materials(settings, case_info)
            flow = FilingFlow(settings, case_info, self._hooks)
            result = flow.run()
            # 流程以用户关闭浏览器窗口结束：无论是否识别到「提交成功」都给出台账回填建议，
            # 由用户确认后再写入（未识别到时界面会提示先到平台核实）
            ledger: dict[str, Any] | None = self._build_ledger(case_info, result)
            if ledger is not None:
                ledger["confirmed"] = bool(result.submit_success_detected)
            if result.submit_success_detected:
                self._add_log("本单立案流程已结束；点「完成/归档」后自动回填台账（先存本地，之后统一上传）", level="ok")
                self._finish("done", result=result, ledger=ledger)
            else:
                # 没识别到「提交成功」不等于未提交（提交后的后续页面可能没有步骤条）：
                # 以「已结束」收尾并解锁界面，提交结果由用户到平台「我的立案」确认
                self._add_log(
                    "浏览器已关闭，本单流程结束；未识别到「提交成功」，请到平台「我的立案」确认是否已提交，"
                    "已提交再点「完成/归档」（会同时回填台账）",
                    level="warn",
                )
                self._finish(
                    "ended", result=result, ledger=ledger,
                    error="未识别到「提交成功」，请到平台「我的立案」确认是否已提交",
                )
        except FlowCancelled as error:
            self._add_log(f"流程已中止：{error}", level="warn")
            self._finish("cancelled", result=result, error=str(error))
        except IdentityMismatchError as error:
            # 登录人与所选账号不一致：必须以错误收尾，禁止继续以他人身份提交
            self._add_log(str(error), level="error")
            self._finish("error", result=result, error=str(error))
        except Exception as error:  # 工作线程兜底：任何异常都要落到状态里
            logger.exception("立案流程异常")
            self._add_log(f"流程异常：{error}", level="error")
            self._finish("error", result=result, error=str(error))

    def _prepare_materials(self, settings: FilingSettings, case_info: CaseInfo) -> None:
        """阶段2：生成本地文书、打包材料并做一次字段自检。

        Args:
            settings: 注入了登录凭据的配置副本。
            case_info: 校验通过的案件信息。
        """
        self._hooks.on_stage(2, STAGE_NAMES[1], "生成起诉状并整理材料")
        self._add_log("正在生成起诉状与证据清单…")
        try:
            paths: list[Path] = DocGenerator(settings).generate_all(case_info)
            self._add_log(
                "文书已生成：" + "、".join(path.name for path in paths), level="ok"
            )
        except (OSError, ValueError) as error:
            self._add_log(f"文书生成失败（将在浏览器中人工处理）：{error}", level="warn")
        if case_info.evidence:
            try:
                pack_dir: Path = MaterialPacker(settings).pack(case_info)
                self._add_log(f"材料已打包：{pack_dir}")
            except (OSError, ValueError) as error:
                self._add_log(f"材料打包失败：{error}", level="warn")
        for party in case_info.parties:
            for issue in validators.check_party(_party_entity(party)):
                self._add_log(f"自检提示：{issue.text}", level="warn")
        party_names: list[str] = [party.name for party in case_info.parties]
        for index, agent in enumerate(case_info.agents, start=1):
            for issue in validators.check_agent(_agent_entity(agent), party_names, index):
                self._add_log(f"自检提示：{issue.text}", level="warn")

    def _build_ledger(
        self, case_info: CaseInfo, result: FilingResult
    ) -> dict[str, Any] | None:
        """计算立案成功后的台账回填建议（候选行 + 待写字段）。

        匹配与写入通道复用进度更新的既有实现，本方法只负责调用注入的回调并把
        「已回填 / 需人工确认」等情况写进运行日志，异常不阻断立案结果展示。

        Args:
            case_info: 校验通过的案件信息。
            result: 立案流程结果。

        Returns:
            台账回填建议字典；未注入回调、无需回填或计算失败时返回 None。
        """
        if self.ledger_suggester is None:
            return None
        try:
            ledger: dict[str, Any] | None = self.ledger_suggester(case_info, result)
        except Exception:  # 台账快照不可用等异常不得影响立案结果展示
            logger.warning("台账回填建议计算失败", exc_info=True)
            self._add_log(
                "台账回填建议计算失败，请在「客户台账」同步后手动回填", level="warn"
            )
            return None
        if not ledger:
            return None
        message: str = str(ledger.get("message") or "").strip()
        if ledger.get("skip"):
            self._add_log(message or "台账已存在立案提交日期，无需重复回填", level="ok")
        elif message:
            self._add_log(f"台账回填：{message}", level="warn")
        return ledger

    def _finish(
        self,
        state: str,
        result: FilingResult | None = None,
        error: str = "",
        ledger: dict[str, Any] | None = None,
    ) -> None:
        """收尾：写入最终状态与历史记录。

        Args:
            state: 最终状态（done 已确认提交 / ended 已结束但未确认提交 /
                cancelled 中止 / error 失败）。
            result: 流程结果（可能为 None）。
            error: 错误或中止说明。
            ledger: 台账回填建议（立案成功时计算，随状态快照下发给前端）。
        """
        payload: dict[str, Any] | None = None
        if result is not None:
            payload = {
                "success": result.success,
                "submit_success": result.submit_success_detected,
                "registration_number": result.registration_number or "",
                "receipt": str(result.receipt_path or ""),
                "manual_steps": list(result.manual_steps),
                "messages": list(result.messages),
            }
        with self._lock:
            self._state["state"] = state
            self._state["finished_at"] = time.time()
            self._state["pending"] = None
            self._state["need_review"] = ""
            self._state["result"] = payload
            self._state["error"] = error
            self._state["ledger"] = ledger
            record: dict[str, Any] = {
                "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "started_at": self._state.get("started_at"),
                "state": state,
                "case": self._state.get("case"),
                "account_masked": self._state.get("account_masked", ""),
                "result": payload,
                "ledger": {
                    "skip": bool((ledger or {}).get("skip")),
                    "message": str((ledger or {}).get("message") or ""),
                } if ledger else None,
                "error": error,
            }
        self._append_history(record)
        if state in ("done", "ended"):
            self._add_log("立案任务结束", level="ok")

    # ---- 状态机内部方法（由钩子线程调用） ----

    def _on_stage(self, index: int, name: str, detail: str = "") -> None:
        """更新阶段进度。

        Args:
            index: 阶段序号（1 起）。
            name: 阶段名称。
            detail: 附加说明。
        """
        with self._lock:
            self._state["stage_index"] = index
            self._state["stage_name"] = name
            self._state["stage_detail"] = detail
        self._add_log(f"[{index}/{len(STAGE_NAMES)}] {name}" + (f"：{detail}" if detail else ""))

    def _on_review(self, message: str) -> None:
        """非阻塞人工复核提醒。

        Args:
            message: 复核说明。
        """
        with self._lock:
            self._state["need_review"] = message
        self._add_log(f"【请在浏览器中操作】{message}", level="warn")

    def _on_submit_success(self) -> None:
        """记录提交成功标记。"""
        with self._lock:
            self._state["submit_success"] = True
        self._add_log("检测到「提交成功」页面", level="ok")

    def _wait_manual(self, message: str) -> None:
        """阻塞等待前端确认人工操作完成。

        Args:
            message: 操作说明。

        Raises:
            FlowCancelled: 用户点击中止或浏览器窗口被关闭时抛出。
        """
        with self._lock:
            self._state["state"] = "waiting"
            self._state["pending"] = message
        self._ack_event.clear()
        self._add_log(f"【等待人工】{message}", level="warn")
        # 自动完成探测：页面走出人工步骤（如已点「下一步」进入预览页）即自动继续，
        # 不必再点「已完成，继续」；人工确认按钮仍保留作为兜底
        done_check: Callable[[], bool] | None = self._hooks.done_check
        detected: bool = False
        while True:
            if self._abort.is_set():
                raise FlowCancelled("用户中止了立案流程")
            if done_check is not None:
                try:
                    detected = bool(done_check())
                except Exception:  # 页面关闭/跳转中导致探测失败时按未完成处理
                    detected = False
                if detected:
                    break
            if self._ack_event.wait(_MANUAL_POLL_SECONDS):
                break
            alive: Callable[[], bool] | None = self._hooks.browser_alive
            if alive is not None and not alive():
                raise FlowCancelled("浏览器窗口已被关闭，立案流程中止")
        with self._lock:
            self._state["pending"] = None
            self._state["state"] = "running"
        if self._abort.is_set():
            raise FlowCancelled("用户中止了立案流程")
        if detected:
            self._add_log("检测到页面已离开人工步骤，自动继续", level="ok")

    def _add_log(self, text: str, level: str = "info") -> None:
        """写入内存日志与日志文件。

        Args:
            text: 日志内容（敏感信息由调用方保证已脱敏）。
            level: 级别（info/ok/warn/error），仅影响前端着色。
        """
        line: str = (text or "").strip()
        if not line:
            return
        with self._lock:
            self._log_seq += 1
            self._logs.append({
                "seq": self._log_seq,
                "time": time.strftime("%H:%M:%S"),
                "text": line[:500],
                "level": level,
            })
        log_method: Callable[..., None] = {
            "error": logger.error,
            "warn": logger.warning,
            "ok": logger.info,
        }.get(level, logger.info)
        log_method("%s", line)

    # ---- 内部工具 ----

    @staticmethod
    def _idle_state() -> dict[str, Any]:
        """返回空闲状态模板。

        Returns:
            状态字典。
        """
        return {
            "state": "idle",
            "stage_index": 0,
            "stage_name": "",
            "stage_detail": "",
            "started_at": 0.0,
            "finished_at": 0.0,
            "pending": None,
            "need_review": "",
            "submit_success": False,
            "result": None,
            "error": "",
            "case": None,
            "account": "",
            "account_masked": "",
            "ledger": None,
        }

    def _configure_file_logging(self) -> None:
        """为 filing 日志添加按日滚动的文件处理器（仅一次）。"""
        log_dir: Path = self._settings.data_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        target: Path = log_dir / f"filing_{time.strftime('%Y%m%d')}.log"
        for handler in logger.handlers:
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename) == target:
                return
        self._prune_old_logs(log_dir, keep_days=7)
        handler = logging.FileHandler(target, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        handler.setLevel(logging.INFO)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

    @staticmethod
    def _prune_old_logs(log_dir: Path, keep_days: int = 7) -> None:
        """删除超过 keep_days 的 filing_YYYYMMDD.log，与全局日志保留口径一致。"""
        cutoff = time.time() - max(int(keep_days), 1) * 86400
        try:
            for path in log_dir.glob("filing_*.log"):
                try:
                    if path.is_file() and path.stat().st_mtime < cutoff:
                        path.unlink()
                except OSError:
                    continue
        except OSError:
            pass

    def _append_history(self, record: dict[str, Any]) -> None:
        """把一条立案记录追加到 history.json（失败只记日志）。

        Args:
            record: 记录字典。
        """
        try:
            items: list[dict[str, Any]] = self.history()
            items.insert(0, record)
            del items[_HISTORY_LIMIT:]
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            tmp: Path = self._history_path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(self._history_path)
        except (OSError, ValueError):
            logger.warning("立案记录写入失败", exc_info=True)


def _party_entity(party: Party) -> dict[str, str]:
    """把当事人模型转成自检模块使用的实体字典。

    Args:
        party: 当事人模型实例。

    Returns:
        键与界面表单一致的字典（type 取法人/其他组织）。
    """
    party_type: str = party.party_type.value
    if party_type == "法人/非法人组织":
        party_type = "法人"
    return {
        "role": party.role.value,
        "type": party_type,
        "name": party.name,
        "id_type": party.id_type.value,
        "id_number": party.id_number,
        "phone": party.phone,
        "address": party.address,
        "nationality": party.nationality,
        "legal_rep": party.legal_representative or "",
        "legal_rep_phone": party.legal_rep_phone,
        "legal_rep_id_number": party.legal_rep_id_number,
    }


def _agent_entity(agent: Agent) -> dict[str, str]:
    """把代理人模型转成自检模块使用的实体字典。

    Args:
        agent: 代理人模型实例。

    Returns:
        键与界面表单一致的字典。
    """
    return {
        "agent_type": agent.agent_type,
        "name": agent.name,
        "id_type": agent.id_type,
        "id_number": agent.id_number,
        "license_number": agent.license_number,
        "org": agent.org,
        "phone": agent.phone,
        "address": agent.address,
        "represented": "、".join(agent.represented),
        "subtype": agent.subtype,
    }


def _mask_account(account: str) -> str:
    """账号脱敏展示（保留前 3 位与后 2 位）。

    Args:
        account: 原始账号。

    Returns:
        脱敏后的账号字符串。
    """
    value: str = (account or "").strip()
    if not value:
        return ""
    if len(value) <= 5:
        return "*****"
    return f"{value[:3]}*****{value[-2:]}"


def _format_validation_error(error: Exception) -> str:
    """把 pydantic 校验异常整理成可读的中文提示。

    Args:
        error: 捕获到的异常。

    Returns:
        面向用户的中文错误信息。
    """
    errors: Sequence[Any] | None = getattr(error, "errors", None)
    if callable(errors):
        try:
            details: list[str] = []
            for item in errors():
                location: str = ".".join(str(part) for part in item.get("loc", ()))
                details.append(f"{location or '案件信息'}：{item.get('msg', '取值非法')}")
            if details:
                return "案件信息校验未通过 —— " + "；".join(details[:6])
        except (TypeError, ValueError):
            pass
    return f"案件信息校验未通过：{error}"
