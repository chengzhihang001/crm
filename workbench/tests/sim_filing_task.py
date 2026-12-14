# -*- coding: utf-8 -*-
"""立案任务管理器的安全与并发测试（不启动浏览器、不联网、不写生产数据）。

运行：runtime\\python\\python.exe tests\\sim_filing_task.py

覆盖：
1. 「－ 删除所选」只能删除当前材料目录内的文件，目录外与 .. 逃逸一律拒绝；
2. start / start_login 在并发调用时只能有一个任务被放行（状态检查与状态占用必须原子）。
"""
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import types

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

from filing.models import CaseInfo  # noqa: E402
from filing.settings import FilingSettings  # noqa: E402
from filing.task import FilingTaskManager  # noqa: E402
import filing.task as task_mod  # noqa: E402

PASS = FAIL = 0
LINES = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        LINES.append("PASS  " + name)
    else:
        FAIL += 1
        LINES.append("FAIL  " + name + "  | " + str(detail)[:500])


def section(name):
    LINES.append("===== " + name)


TMP = tempfile.mkdtemp(prefix="wb_filing_task_")
SETTINGS = FilingSettings.build(TMP, {})


def new_manager():
    return FilingTaskManager(SETTINGS)


def delete(mgr, paths, folder):
    """兼容修复前的旧签名（没有 folder 参数时直接调用，用于复现越目录删除）。"""
    try:
        return mgr.delete_files(paths, folder=folder)
    except TypeError:
        return mgr.delete_files(paths)


def case_payload():
    return {
        "case_type": "民事",
        "cause_of_action": "民间借贷纠纷",
        "court_name": "合肥市包河区人民法院",
        "parties": [
            {"role": "原告", "name": "客户甲", "address": "安徽省合肥市蜀山区 1 号",
             "id_number": "11010519491231002X"},
            {"role": "被告", "name": "债务人乙", "address": "安徽省合肥市包河区 2 号",
             "id_number": "110105194912310021"},
        ],
        "claims": ["判令被告归还借款 50000 元"],
        "facts_and_reasons": "被告于 2024 年向原告借款 50000 元，至今未还。",
        "lawsuit_amount": 50000,
        "case_number_alias": "测试案件",
    }


class FakeThread:
    """不真正启动的线程：只记录是否被启动，避免测试打开浏览器。"""

    def __init__(self, target=None, args=(), name=None, daemon=None, **kw):
        self.target = target
        self.args = args
        self.name = name
        self.daemon = daemon
        self.started = False

    def start(self):
        self.started = True

    def is_alive(self):
        return False


def main():
    # ================= 1. 删除所选：目录限制 =================
    section("1 删除所选文件的材料目录限制")
    material = os.path.join(TMP, "案件材料")
    os.makedirs(material, exist_ok=True)
    inside = os.path.join(material, "证据01_合同.pdf")
    outside = os.path.join(TMP, "重要资料.pdf")
    for p, text in ((inside, "合同"), (outside, "不能删")):
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    mgr = new_manager()
    try:
        r = delete(mgr, [inside], material)
        check("材料目录内的文件可以删除", r.get("ok") and not os.path.exists(inside), r)
    except Exception as e:
        check("材料目录内的文件可以删除", False, e)

    try:
        r = delete(mgr, [outside], material)
        check("目录外文件被拒绝删除", False, r)
    except (ValueError, FileNotFoundError, OSError) as e:
        check("目录外文件被拒绝删除", "材料目录" in str(e) or "不在" in str(e), str(e))
    check("目录外文件仍然保留", os.path.isfile(outside))

    escape = os.path.join(material, "..", "重要资料.pdf")
    try:
        r = delete(mgr, [escape], material)
        check(".. 逃逸路径被拒绝", False, r)
    except (ValueError, FileNotFoundError, OSError):
        check(".. 逃逸路径被拒绝", True)
    check(".. 逃逸的目标文件仍然保留", os.path.isfile(outside))

    try:
        r = delete(mgr, [], material)
        check("空清单报错", False, r)
    except ValueError as e:
        check("空清单报错", "勾选" in str(e) or "选择" in str(e), str(e))

    try:
        r = delete(mgr, [outside], "")
        check("未提供材料目录时拒绝删除", False, r)
    except (ValueError, FileNotFoundError, OSError) as e:
        check("未提供材料目录时拒绝删除", True, str(e))
    check("未提供目录时文件仍保留", os.path.isfile(outside))

    # ================= 2. start 并发只能放行一个 =================
    section("2 start 并发占用")
    # 只替换 task 模块看到的 threading 引用，测试自身仍用真实线程
    real_ns = task_mod.threading
    fake_ns = types.SimpleNamespace(Thread=FakeThread, RLock=threading.RLock,
                                    Lock=threading.Lock, Event=threading.Event)
    real_validate = CaseInfo.model_validate
    task_mod.threading = fake_ns

    def slow_validate(cls, payload):
        time.sleep(0.08)   # 放大「检查状态」与「占用状态」之间的窗口
        return real_validate(payload)

    CaseInfo.model_validate = classmethod(slow_validate)
    try:
        mgr = new_manager()
        results = []

        def worker():
            try:
                results.append(bool(mgr.start(case_payload(), "personal", "13800000000", "x").get("ok")))
            except ValueError:
                results.append(False)
            except Exception as e:
                results.append("其他异常:%s" % e)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ok_count = len([r for r in results if r is True])
        check("8 个并发 start 只有 1 个被放行", ok_count == 1, results)
        check("其余并发请求都被「已有任务在运行」拒绝",
              all(r is True or r is False for r in results), results)
    finally:
        CaseInfo.model_validate = real_validate
        task_mod.threading = real_ns

    # ================= 3. start_login 并发只能放行一个 =================
    section("3 start_login 并发占用")
    task_mod.threading = fake_ns
    try:
        mgr = new_manager()
        results = []

        def worker_login():
            try:
                results.append(bool(mgr.start_login("personal", "13800000000", "x").get("ok")))
            except ValueError:
                results.append(False)
            except Exception as e:
                results.append("其他异常:%s" % e)

        # start_login 校验很快，用慢速状态写入制造同样的窗口
        orig_idle = mgr._idle_state

        def slow_idle():
            time.sleep(0.08)
            return orig_idle()

        mgr._idle_state = slow_idle
        threads = [threading.Thread(target=worker_login) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ok_count = len([r for r in results if r is True])
        check("8 个并发 start_login 只有 1 个被放行", ok_count == 1, results)
    finally:
        task_mod.threading = real_ns

    section("结果")
    LINES.append("通过 %d 项，失败 %d 项" % (PASS, FAIL))
    print("\n".join(LINES))
    return FAIL


try:
    rc = main()
except Exception:
    print("\n".join(LINES))
    traceback.print_exc()
    rc = 99
finally:
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if rc else 0)
