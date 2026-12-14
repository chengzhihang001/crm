# -*- coding: utf-8 -*-
"""工作台 桌面版入口：后端线程 + pywebview 原生窗口。"""
import os
import socket
import sys
import traceback

import webview

# 内置 Python 运行时使用 ._pth 锁定 sys.path，不会自动加入脚本所在目录；
# 这里显式加入程序目录，保证 server 等本地模块可被导入。
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import server

def _port_busy(port):
    s = socket.socket()
    try:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False
    finally:
        s.close()

class Api:
    """暴露给前端的原生能力（仅桌面窗口可用）。"""

    def pick_folder(self):
        if not webview.windows:
            return ""
        # pywebview 6.x 起 FOLDER_DIALOG 已弃用，优先用新的 FileDialog.FOLDER
        dialog = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        try:
            res = webview.windows[0].create_file_dialog(dialog)
        except Exception:
            return ""
        if not res:
            return ""
        return res[0] if isinstance(res, (list, tuple)) else str(res)

    def pick_file(self):
        """弹出原生「选择文件」对话框，返回单个文件路径（取消返回空串）。"""
        if not webview.windows:
            return ""
        dialog = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
        try:
            res = webview.windows[0].create_file_dialog(dialog)
        except Exception:
            return ""
        if not res:
            return ""
        return res[0] if isinstance(res, (list, tuple)) else str(res)

def _on_closing(window):
    """关闭窗口前检查本地待上传改动，提示并可一键上传。

    Args:
        window: pywebview 窗口对象，用于弹出原生确认框。

    Returns:
        True 允许关闭；False 取消关闭（上传失败且用户选择留在程序时）。
    """
    try:
        # 先解除法院面板窗口的嵌入并关闭，避免子窗口残留导致进程无法退出
        server.COURT.force_close_panel()
    except Exception:
        pass
    try:
        pending = server.local_pending_count()
    except Exception as exc:
        # 读不到待上传状态时不能当成“没有改动”，否则可能带着未上传数据直接退出
        return window.create_confirmation_dialog(
            "无法确认未上传改动",
            "读取本地待上传状态失败：%s\n\n"
            "「确定」：仍要退出（改动可能尚未上传）\n"
            "「取消」：留在程序里处理" % exc)
    if not pending:
        return window.create_confirmation_dialog(
            "确认关闭",
            "确定要关闭「工作台」吗？\n\n如果有文件正在识别或写入，关闭会中断处理。")
    upload = window.create_confirmation_dialog(
        "有未上传的改动",
        "本地表格中还有 %d 处改动未上传到企业微信表格。\n\n"
        "「确定」：先检查并上传，成功后再退出\n"
        "「取消」：留在程序里处理（建议先看「未提交变动」）" % pending)
    if not upload:
        return False
    # 先做一次预检：存在冲突/漂移时不能静默上传，让用户回程序里确认
    try:
        dry = server.local_upload(dry_run=True)
    except Exception as exc:
        return window.create_confirmation_dialog(
            "上传失败", "上传前检查失败：%s\n\n改动已保留在本地。是否仍要退出？" % exc)
    conflicts = dry.get("conflicts") or []
    errors = dry.get("errors") or []
    drift = dry.get("drift_rows") or []
    if conflicts or errors or drift:
        return window.create_confirmation_dialog(
            "需要先处理异常",
            "预检发现 %d 处冲突、%d 处错误、%d 行漂移（有人插删行），无法直接上传。\n\n"
            "「确定」：不处理直接退出（改动保留在本地）\n"
            "「取消」：返回程序处理" % (len(conflicts), len(errors), len(drift)))
    try:
        res = server.local_upload(dry_run=False)
    except Exception as exc:
        return window.create_confirmation_dialog(
            "上传失败", "上传失败：%s\n\n改动已保留在本地。是否仍要退出？" % exc)
    left = int(res.get("pending") or 0)
    written = int(res.get("written") or 0)
    write_errors = res.get("errors") or []
    if left or write_errors:
        return window.create_confirmation_dialog(
            "上传未完全成功",
            "已上传 %d 处，仍有 %d 处未上传%s（已保留在本地）。\n\n"
            "「确定」：仍要退出\n"
            "「取消」：返回程序处理" % (written, left,
                                     "，另有 %d 处失败" % len(write_errors) if write_errors else ""))
    window.create_confirmation_dialog("上传完成", "已上传 %d 处，可以安全退出。" % written)
    return True

def main():
    port = server.CONFIG.get("port", 8757)
    # 已有实例在跑（常见于重复双击）：直接复用，不再报端口占用而闪退
    if _port_busy(port):
        url = "http://127.0.0.1:%d" % port
    else:
        srv, port = server.start_server()
        url = "http://127.0.0.1:%d" % port
    win = webview.create_window(
        "工作台",
        url,
        width=1280,
        height=860,
        min_size=(960, 640),
        js_api=Api(),
    )
    # 关闭前处理未上传改动（确认框与一键上传），替代 confirm_close
    win.events.closing += _on_closing
    print("工作台桌面窗口已启动:", url)
    # private_mode=False + 固定 storage_path：法院平台面板窗口的登录状态可落盘复用
    webview_storage = os.path.join(ROOT_DIR, "court", "webview")
    os.makedirs(webview_storage, exist_ok=True)
    webview.start(
        icon=os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "app.ico"),
        private_mode=False,
        storage_path=webview_storage,
    )

if __name__ == "__main__":
    try:
        main()
    except Exception:
        # pythonw 下没有控制台，异常写到文件便于排查
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "startup_error.log"),
                  "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise
