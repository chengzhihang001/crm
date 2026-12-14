# -*- coding: utf-8 -*-
"""用模拟微盘对「微盘归档 / 本地待归档集中重试」做端到端测试（不联网、不写生产 state）。

运行（项目自带的运行时 Python，已装 pydantic 等依赖）：
    cd D:\\日志自动化系统
    .\\runtime\\python\\python.exe tests\\sim_archive_pending.py

全部通过时退出码 0；有用例失败时退出码 1，并打印失败项与明细。
"""
import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

TMP = tempfile.mkdtemp(prefix="wb_arch_test_")
import server  # noqa: E402

# ---------------- 结果收集 ----------------
PASS = []
FAIL = []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("PASS  %s%s" % (name, ("  | " + str(detail)) if detail else ""))
    else:
        FAIL.append((name, detail))
        print("FAIL  %s  | %s" % (name, detail))


def section(title):
    print("\n===== %s =====" % title)


# ---------------- 隔离：state / 兜底目录 / 配置全部指向临时目录 ----------------
server.STATE_PATH = os.path.join(TMP, "state.json")
arch = server.CONFIG.setdefault("archive", {})
arch["enabled"] = True
arch["subfolders"] = ["证据材料", "法律文书"]
arch["spaces"] = {"主表": "A主表法律档案", "待完结": "B待完结法律档案"}
arch["fallback"] = {"enabled": True, "dir": os.path.join(TMP, "待归档")}
arch["pending"] = {"auto_retry": False, "retry_minutes": 60, "warn_days": 7}
arch["cleanup"] = {"delete_source": False}
arch["auto_create_subfolder"] = True
arch.setdefault("filing", {})
arch["filing"]["enabled"] = True
arch["filing"]["include_generated"] = True
arch["index"] = {"enabled": True, "refresh_days": 7}
server.FILING_SETTINGS.output_dir = os.path.join(TMP, "_out")
server._DISK_INDEX_PATH = os.path.join(TMP, "disk_index.json")
CLI_CALLS = []   # 记录每次微盘命令的参数，用于确认「有没有真的去检索微盘」

FALLBACK_DIR = os.path.join(TMP, "待归档")
MAT_DIR = os.path.join(TMP, "材料_张某某")
os.makedirs(MAT_DIR, exist_ok=True)

AUDITS = []
server.audit_write = lambda *a, **k: AUDITS.append(a)
ERRORS = []
server._log_error = lambda scope, exc: ERRORS.append((scope, str(exc)))


# ---------------- 假微盘 ----------------
class FakeDisk:
    def __init__(self):
        self.n = 0
        self.folders = {}   # id -> {name, parent, space}
        self.files = {}     # id -> {name, folder, size, space}
        self.uploads = []   # [(文件名, 子夹id, size)]
        self.created = []   # [(子夹名, 父id)]
        self.fail = ""

    def nid(self, p):
        self.n += 1
        return "%s%d" % (p, self.n)

    def add_folder(self, name, space, parent=""):
        fid = self.nid("fd")
        self.folders[fid] = {"name": name, "parent": parent, "space": space}
        return fid

    def space_of(self, fid):
        return (self.folders.get(fid) or {}).get("space", "")

    def find_child(self, parent, name):
        for fid, f in self.folders.items():
            if f["parent"] == parent and f["name"] == name:
                return fid
        return ""

    def rename_folder(self, fid, name):
        self.folders[fid]["name"] = name

    def remove_folder(self, fid):
        self.folders.pop(fid, None)

    def search(self, kind, kws, spaces):
        out = []
        src = self.folders if kind == "folder" else self.files
        for fid, f in src.items():
            # 不带关键词时返回该空间下的全部条目（目录快照刷新用这种方式拉取）
            if kws and not any(k and k in f["name"] for k in kws):
                continue
            if spaces and not any(s and s in f["space"] for s in spaces):
                continue
            if kind == "folder":
                out.append({"id": fid, "file_name": f["name"], "type": "folder",
                            "folder_id": f["parent"], "space_name": f["space"], "path": ""})
            else:
                out.append({"id": fid, "file_name": f["name"], "type": "file",
                            "folder_id": f["folder"], "file_size": f["size"],
                            "space_name": f["space"]})
        return out


DISK = FakeDisk()


def fake_run_cli(payload, subcmd):
    CLI_CALLS.append((subcmd, payload))
    if subcmd == "disk files search":
        kind = payload.get("search_type") or "file"
        return {"ok": True, "has_more": False, "next_cursor": "",
                "files": DISK.search(kind, payload.get("keywords") or [],
                                     payload.get("space_keywords") or [])}
    if subcmd == "disk folders create":
        if DISK.fail:
            raise RuntimeError(DISK.fail)
        parent = payload.get("folder_id") or ""
        if parent and parent not in DISK.folders:
            raise RuntimeError("wecom-cli 失败: {\"errcode\": 850001, \"errmsg\": \"folder not found\"}")
        name = payload.get("folder_name") or ""
        fid = DISK.add_folder(name, DISK.space_of(parent), parent)
        DISK.created.append((name, parent))
        return {"folder": {"id": fid, "file_name": name}}
    if subcmd == "disk files get":
        node = DISK.folders.get(payload.get("file_id") or "")
        if not node:
            return {"file": {}}
        return {"file": {"id": payload.get("file_id"), "file_name": node["name"],
                         "type": "folder", "folder_id": node["parent"],
                         "space_name": node["space"]}}
    if subcmd == "disk files upload":
        if DISK.fail:
            raise RuntimeError(DISK.fail)
        src = payload.get("file_path") or ""
        name = payload.get("file_name") or os.path.basename(src)
        folder = payload.get("folder_id") or ""
        if not os.path.isfile(src):
            raise RuntimeError("源文件不存在")
        fid = DISK.nid("f")
        size = os.path.getsize(src)
        DISK.files[fid] = {"name": name, "folder": folder, "size": size,
                           "space": DISK.space_of(folder)}
        DISK.uploads.append((name, folder, size))
        return {"file": {"id": fid, "file_name": name, "file_size": size}}
    return {}


server.run_cli = fake_run_cli


def reset_caches():
    for attr in ("_LOCATE_CACHE", "_SUB_CACHE", "_FOLDER_FILES_CACHE", "_FOLDER_QUERY_CACHE"):
        getattr(server, attr, {}).clear()


def mkfile(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def rel_files(base):
    out = []
    for root, _d, files in os.walk(base):
        for n in files:
            out.append(os.path.relpath(os.path.join(root, n), base).replace("\\", "/"))
    return sorted(out)


def state_book():
    with server._STATE_LOCK:
        return dict(server._load_state_unlocked().get("archive_fallback") or {})


# ================= 1. 分类规则 =================
section("1 分类规则：材料 → 证据材料 / 法律文书")
classify_cases = {
    "民事起诉状_张某某.docx": "法律文书",
    "张某某身份证.jpg": "法律文书",
    "授权委托书.pdf": "法律文书",
    "送达地址确认书.docx": "法律文书",
    "备查_要素起诉状.pdf": "法律文书",
    "证据01_微信聊天记录.pdf": "证据材料",
    "银行转账回单.pdf": "证据材料",
    "购销合同.pdf": "证据材料",
    "说明.pdf": "证据材料",
}
for n, want in classify_cases.items():
    got = server._FILING_ARCHIVE_SUBFOLDER.get(server.classify_file(n), "法律文书")
    check("立案归档分类 %s → %s" % (n, want), got == want, "实际 %s" % got)

check("进度更新分类 判决书 → 法律文书", server.classify_material("", "判决书.pdf") == "法律文书")
check("进度更新分类 聊天记录 → 证据材料", server.classify_material("", "微信聊天记录.pdf") == "证据材料")
check("进度更新分类 doc_type=judgment 优先", server.classify_material("judgment", "任意.pdf") == "法律文书")


# ================= 2. 归档清单与上传、子夹自动创建、查重 =================
section("2 归档清单 / 上传 / 子文件夹 / 查重")
SPACE = "A主表法律档案"
CASE_NAME = "A20240101合肥某某科技有限公司-张某某"
case_fid = DISK.add_folder(CASE_NAME, SPACE)

mkfile(os.path.join(MAT_DIR, "民事起诉状_张某某.docx"), "起诉状内容-v1")
mkfile(os.path.join(MAT_DIR, "张某某身份证.jpg"), "身份证图片")
mkfile(os.path.join(MAT_DIR, "证据01_购销合同.pdf"), "合同内容-v1")
mkfile(os.path.join(MAT_DIR, "说明.pdf"), "说明内容")

req = {
    "case": {"parties": [{"name": "合肥某某科技有限公司", "role": "原告"},
                         {"name": "张某某", "role": "被告"}]},
    "alias": "张某某", "folder": MAT_DIR, "sheet_name": "主表",
}
reset_caches()
plan = server.filing_archive_plan(req)
check("plan.ok", plan.get("ok") is True, plan.get("error"))
check("plan 识别原告/被告", plan.get("client_name") == "合肥某某科技有限公司"
      and plan.get("debtor_name") == "张某某", "%s/%s" % (plan.get("client_name"), plan.get("debtor_name")))
check("plan 列出 4 份材料", len(plan.get("items") or []) == 4, len(plan.get("items") or []))
check("plan 计数 法律文书 2 / 证据材料 2", plan.get("counts") == {"法律文书": 2, "证据材料": 2},
      plan.get("counts"))
check("plan 定位到唯一案件文件夹", len(plan.get("candidates") or []) == 1
      and plan["candidates"][0]["id"] == case_fid, plan.get("candidates"))

# 程序生成的文书（输出目录）也进清单并归法律文书
mkfile(os.path.join(TMP, "_out", "证据清单_张某某.docx"), "清单内容")
reset_caches()
plan2 = server.filing_archive_plan(req)
gen = [x for x in (plan2.get("items") or []) if x["name"] == "证据清单_张某某.docx"]
check("生成的证据清单进清单且归法律文书",
      len(gen) == 1 and gen[0]["subfolder"] == "法律文书" and gen[0]["kind"] == "文书", gen)
os.remove(os.path.join(TMP, "_out", "证据清单_张某某.docx"))

run_req = dict(req, folder_id=case_fid, space_name=SPACE)
reset_caches()
r1 = server.filing_archive_run(run_req)
check("run 全部上传成功", r1.get("uploaded") == 4 and r1.get("skipped") == 0
      and r1.get("fallback") == 0, r1)
check("run 自动创建两个子文件夹", sorted(x[0] for x in DISK.created) == ["法律文书", "证据材料"], DISK.created)
sub_legal = DISK.find_child(case_fid, "法律文书")
sub_evi = DISK.find_child(case_fid, "证据材料")
legal_names = sorted(f["name"] for f in DISK.files.values() if f["folder"] == sub_legal)
evi_names = sorted(f["name"] for f in DISK.files.values() if f["folder"] == sub_evi)
check("法律文书收到 起诉状/身份证", legal_names == ["张某某身份证.jpg", "民事起诉状_张某某.docx"], legal_names)
check("证据材料收到 合同/说明", evi_names == ["证据01_购销合同.pdf", "说明.pdf"], evi_names)
check("每份上传都写了审计", len(AUDITS) == 4, len(AUDITS))

# 同名同大小 → 跳过
reset_caches()
r2 = server.filing_archive_run(run_req)
check("重复归档全部跳过（同名同大小）", r2.get("skipped") == 4 and r2.get("uploaded") == 0, r2)
check("跳过时没有产生新上传", len(DISK.uploads) == 4, len(DISK.uploads))

# 同名不同大小 → 加序号
mkfile(os.path.join(MAT_DIR, "民事起诉状_张某某.docx"), "起诉状内容-v2-改过")
reset_caches()
r3 = server.filing_archive_run(dict(run_req, only=["民事起诉状_张某某.docx"]))
check("同名不同大小 → 上传带 (2) 序号",
      r3.get("uploaded") == 1 and r3["results"][0]["file_name"] == "民事起诉状_张某某(2).docx",
      r3.get("results"))

# only 过滤
reset_caches()
r3b = server.filing_archive_run(dict(run_req, only=["说明.pdf"]))
check("only 只处理指定文件", len(r3b.get("results") or []) == 1
      and r3b["results"][0]["name"] == "说明.pdf", r3b.get("results"))

# 非法子文件夹名 → 回落法律文书
mkfile(os.path.join(TMP, "随机.pdf"), "随机内容")
reset_caches()
rr = server.archive_one(os.path.join(TMP, "随机.pdf"), "随机.pdf", "主表", case_fid,
                        "非法目录", SPACE, "合肥某某科技有限公司", "张某某")
check("非法子文件夹名回落到法律文书", rr.get("subfolder") == "法律文书", rr)


# ================= 3. 上传失败 → 本地兜底 =================
section("3 上传失败 → 本地「待归档」")
DISK.fail = "模拟网络中断(10054)"
mkfile(os.path.join(TMP, "失败材料.pdf"), "失败材料内容")
src_fail = os.path.join(TMP, "失败材料.pdf")
r4 = server.archive_one(src_fail, "失败材料.pdf", "主表", case_fid, "证据材料", SPACE,
                        "客户甲", "债务人乙", source="自动立案")
DISK.fail = ""
check("上传失败返回 fallback=True", r4.get("fallback") is True, r4)
fb_path = r4.get("path") or ""
check("兜底落在 待归档/日期/客户-债务人/证据材料 下",
      os.path.isfile(fb_path) and fb_path.replace("\\", "/").startswith(
          FALLBACK_DIR.replace("\\", "/") + "/"),
      fb_path)
check("兜底目录层级正确", "/证据材料/失败材料.pdf" in fb_path.replace("\\", "/"), fb_path)
check("兜底后 state 有登记", len(state_book()) == 1, state_book())
check("兜底原因含上传失败", "上传失败" in (r4.get("fallback_reason") or ""), r4.get("fallback_reason"))
lst = server.pending_archive_list()
check("待归档清单出现 1 条", len(lst) == 1 and lst[0]["name"] == "失败材料.pdf", lst)
check("清单带来源/子文件夹/客户", lst[0]["subfolder"] == "证据材料"
      and lst[0]["client"] == "客户甲" and lst[0]["source"] == "自动立案", lst[0])

# 找不到案件文件夹
mkfile(os.path.join(TMP, "无夹.pdf"), "无夹内容")
r5 = server.archive_one(os.path.join(TMP, "无夹.pdf"), "无夹.pdf", "主表", "", "法律文书", "",
                        "客户丙", "债务人丁")
check("无案件文件夹也落本地兜底", r5.get("fallback") is True, r5)
check("兜底原因为未找到案件文件夹", r5.get("fallback_reason") == "未找到案件文件夹",
      r5.get("fallback_reason"))
check("待归档清单累计 2 条", len(server.pending_archive_list()) == 2,
      [x["name"] for x in server.pending_archive_list()])


# ================= 4. 集中重试：成功清理 / 多候选 / 找不到 / busy =================
section("4 集中重试")
# 4.1 成功：客户甲/债务人乙 需要先有案件文件夹
CASE2 = DISK.add_folder("A20240202客户甲-债务人乙", SPACE)
for sub in ("证据材料", "法律文书"):
    DISK.add_folder(sub, SPACE, CASE2)
reset_caches()
ret = server.pending_archive_retry({"keys": [k for k, v in state_book().items()
                                            if "失败材料.pdf" in str(v.get("path", ""))]})
res = (ret.get("results") or [{}])[0]
check("重试成功 status=done", res.get("status") == "done", res)
check("重试成功本地副本已删除", not os.path.isfile(fb_path), fb_path)
check("重试成功 state 登记已撤销", len(state_book()) == 1, list(state_book()))
check("重试后清单只剩 1 条", len(server.pending_archive_list()) == 1,
      [x["name"] for x in server.pending_archive_list()])
check("重试上传到 证据材料", any(f["name"] == "失败材料.pdf" and f["folder"] == DISK.find_child(CASE2, "证据材料")
                             for f in DISK.files.values()), DISK.uploads[-1])
check("重试成功清掉空的案件目录", not os.path.isdir(os.path.join(
    FALLBACK_DIR, time.strftime("%Y%m%d"), "客户甲-债务人乙")), rel_files(FALLBACK_DIR))

# 4.2 多候选 → choose，本地保留
mkfile(os.path.join(TMP, "多候选.pdf"), "多候选内容")
r6 = server.archive_one(os.path.join(TMP, "多候选.pdf"), "多候选.pdf", "主表", "", "法律文书", "",
                        "合肥某某科技有限公司", "张某某")
p6 = r6.get("path")
DISK.add_folder("A20240303合肥某某科技有限公司-张某某", SPACE)
reset_caches()
key6 = [k for k, v in state_book().items() if "多候选.pdf" in str(v.get("path", ""))][0]
ret2 = server.pending_archive_retry({"keys": [key6]})
res2 = (ret2.get("results") or [{}])[0]
check("多候选返回 choose", res2.get("status") == "choose", res2)
check("多候选列出 2 个文件夹", len(res2.get("candidates") or []) == 2, res2.get("candidates"))
check("多候选时本地副本保留", os.path.isfile(p6), p6)
# 指定 folder_id 后应能成功
reset_caches()
ret3 = server.pending_archive_retry({"key": key6, "folder_id": case_fid, "space_name": SPACE})
check("指定案件文件夹后重试成功", (ret3.get("results") or [{}])[0].get("status") == "done", ret3)
check("指定后本地副本删除", not os.path.isfile(p6))

# 4.3 找不到案件文件夹 → nofolder，原因写回
mkfile(os.path.join(TMP, "找不到.pdf"), "找不到内容")
r7 = server.archive_one(os.path.join(TMP, "找不到.pdf"), "找不到.pdf", "主表", "", "法律文书", "",
                        "客户戊", "债务人己")
key7 = [k for k, v in state_book().items() if "找不到.pdf" in str(v.get("path", ""))][0]
reset_caches()
ret4 = server.pending_archive_retry({"keys": [key7]})
res4 = (ret4.get("results") or [{}])[0]
check("无匹配返回 nofolder", res4.get("status") == "nofolder", res4)
check("nofolder 原因写回登记", "仍未找到" in (state_book().get(key7, {}).get("reason") or ""),
      state_book().get(key7))
check("nofolder 本地副本保留", os.path.isfile(r7.get("path") or ""), r7.get("path"))

# 4.4 busy 保护
server._PENDING_RUN["running"] = True
busy = server.pending_archive_retry({})
server._PENDING_RUN["running"] = False
check("并发保护返回 busy", busy.get("busy") is True and busy.get("ok") is False, busy)


# ================= 5. 超期提醒 / 失效登记 / 手工放入的副本 =================
section("5 超期、失效登记、未登记副本")
# 5.1 超期
with server._STATE_LOCK:
    st = server._load_state_unlocked()
    st["archive_fallback"][key7]["time"] = time.time() - 8 * 86400
    server._save_state(st)
item7 = [x for x in server.pending_archive_list() if x["name"] == "找不到.pdf"][0]
check("超过 7 天标记 overdue", item7["overdue"] is True, item7["time"])
check("汇总 overdue 计数为 1", server.pending_archive_summary().get("overdue") == 1,
      server.pending_archive_summary().get("overdue"))

# 5.2 失效登记：文件被人工删掉 → 清单自动撤销登记
os.remove(item7["path"])
before = len(state_book())
lst5 = server.pending_archive_list()
check("磁盘文件已不在 → 撤销登记", len(state_book()) == before - 1
      and "找不到.pdf" not in [x["name"] for x in lst5], lst5)

# 5.3 未登记副本（手工放进待归档）
orphan_rel = "20260101/客户Z-债务人W/证据材料/证据02_转账记录.png"
orphan = os.path.join(FALLBACK_DIR, orphan_rel.replace("/", os.sep))
mkfile(orphan, "手工放入")
lst6 = server.pending_archive_list()
o = [x for x in lst6 if x["name"] == "证据02_转账记录.png"]
check("未登记副本也进清单（orphan=True）", len(o) == 1 and o[0]["orphan"] is True, o)
check("orphan 从目录名解析客户/债务人", o and o[0]["debtor"] == "客户Z-债务人W"
      and o[0]["subfolder"] == "证据材料", o[0] if o else None)
reset_caches()
ret5 = server.pending_archive_retry({"keys": [o[0]["key"]] if o else ["__none__"]})
r5res = (ret5.get("results") or [{}])[0]
check("orphan 找不到文件夹时 nofolder 且文件保留", (r5res.get("status") == "nofolder"
                                                 and os.path.isfile(orphan)), r5res)

# 5.4 orphan 能定位时上传并删除
CASE3 = DISK.add_folder("A20240404客户Z-债务人W", SPACE)
DISK.add_folder("证据材料", SPACE, CASE3)
reset_caches()
ret6 = server.pending_archive_retry({"keys": [o[0]["key"]] if o else ["__none__"]})
r6res = (ret6.get("results") or [{}])[0]
check("orphan 定位成功即上传", (r6res.get("status") == "done"), r6res)
check("orphan 上传后删除本地副本", not os.path.isfile(orphan), orphan)
check("orphan 上传后空目录被清理", not os.path.isdir(os.path.dirname(orphan)))


# ================= 6. 归档成功顺手清理同名旧兜底副本 =================
section("6 上传成功后清理此前残留的同名兜底副本")
mkfile(os.path.join(TMP, "重传.pdf"), "重传-v1")
DISK.fail = "模拟上传失败"
r8 = server.archive_one(os.path.join(TMP, "重传.pdf"), "重传.pdf", "主表", case_fid, "法律文书",
                        SPACE, "客户庚", "债务人辛")
DISK.fail = ""
old_fb = r8.get("path")
check("先落一份兜底副本", r8.get("fallback") is True and os.path.isfile(old_fb), old_fb)
reset_caches()
r9 = server.archive_one(os.path.join(TMP, "重传.pdf"), "重传.pdf", "主表", case_fid, "法律文书",
                        SPACE, "客户庚", "债务人辛")
check("随后上传成功", r9.get("ok") and not r9.get("fallback"), r9)
check("成功时删掉旧兜底副本", not os.path.isfile(old_fb), old_fb)
check("成功时撤销旧登记", "重传.pdf" not in [x["name"] for x in server.pending_archive_list()],
      [x["name"] for x in server.pending_archive_list()])


# ================= 7. 进度更新入口 archive_upload =================
section("7 进度更新入口（uploads 目录内文件）")
UPLOADS = os.path.join(TMP, "uploads")
os.makedirs(UPLOADS, exist_ok=True)
server.UPLOAD_DIR = UPLOADS
mkfile(os.path.join(UPLOADS, "1720000000_回单.pdf"), "回单内容")
rel = os.path.join(UPLOADS, "1720000000_回单.pdf")
try:
    server.archive_upload(rel, "主表", case_fid, "", "", filename="回单.pdf",
                          space_name=SPACE, client="合肥某某科技有限公司", debtor="张某某")
    ok_upload = True
except Exception as e:
    ok_upload = False
    err_upload = str(e)
check("archive_upload 正常上传", ok_upload, "" if ok_upload else err_upload)
up = DISK.uploads[-1] if DISK.uploads else ("", "", 0)
check("按文件名自动分到证据材料", up[1] == DISK.find_child(case_fid, "证据材料"), up)

try:
    server.archive_upload("uploads/../secret.pdf", "主表", case_fid, "", "")
    blocked = False
except Exception as e:
    blocked = "不在上传目录" in str(e)
check("越出 uploads 的路径被拒", blocked)


def wait_index_not_running():
    """等正在进行的后台快照刷新结束（最多 10 秒）。"""
    time.sleep(0.3)
    end = time.time() + 10
    while time.time() < end and server._DISK_INDEX_RUN["running"]:
        time.sleep(0.05)
    return not server._DISK_INDEX_RUN["running"]


def wait_index_idle():
    """等后台的快照刷新线程结束（最多 10 秒）。"""
    time.sleep(0.3)
    end = time.time() + 10
    while time.time() < end:
        if not server._DISK_INDEX_RUN["running"] and not server.disk_index_stale():
            return True
        time.sleep(0.05)
    return not server._DISK_INDEX_RUN["running"]


def folder_searches_since(n):
    return [p for s, p in CLI_CALLS[n:] if s == "disk files search"]


# ================= 8. 微盘目录快照 =================
section("8 微盘目录快照（每周刷新 + 手动刷新）")
# 前面的用例定位时会顺带在后台建快照，这里先清掉，从「从未建立」的状态开始验证
for stale_file in (server._DISK_INDEX_PATH, server._DISK_INDEX_PATH + ".tmp"):
    if os.path.exists(stale_file):
        os.remove(stale_file)
server._DISK_INDEX_STATE = {"loaded": False, "data": None}
check("未建快照时视为需要刷新", server.disk_index_stale() is True)
n = len(CLI_CALLS)
r = server.refresh_disk_index()
n_folders = len(DISK.folders)
check("手动刷新成功", r.get("ok") is True, r)
check("快照收录全部文件夹", r.get("count") == n_folders, (r.get("count"), n_folders))
check("刷新只按空间检索、不带关键词", bool(folder_searches_since(n)) and
      all(not p.get("keywords") for p in folder_searches_since(n)), folder_searches_since(n)[:1])
st = server.disk_index_status()
check("状态里有刷新时间、数量且未过期",
      st["synced_at"] > 0 and st["count"] == n_folders and st["stale"] is False, st)
check("快照文件已落盘", os.path.isfile(server._DISK_INDEX_PATH))
server._DISK_INDEX_RUN["running"] = True
busy = server.refresh_disk_index()
server._DISK_INDEX_RUN["running"] = False
check("刷新中再次刷新返回 busy", busy.get("busy") is True, busy)

# 有效期内：定位直接查快照，不检索微盘
reset_caches()
n = len(CLI_CALLS)
loc = server.locate_case_folder("主表", "合肥某某科技有限公司", "张某某")
check("快照定位命中 2 个候选", len(loc.get("candidates") or []) == 2, loc.get("candidates"))
check("定位结果标记为来自快照", loc.get("from_index") is True, loc)
check("有效期内定位不检索微盘", not folder_searches_since(n), folder_searches_since(n))
reset_caches()
n = len(CLI_CALLS)
plan_idx = server.filing_archive_plan(req)
check("归档清单直接用快照、不检索微盘", plan_idx.get("from_index") is True
      and not folder_searches_since(n), plan_idx.get("from_index"))
reset_caches()
n = len(CLI_CALLS)
missing = server.locate_case_folder("主表", "客户戊", "债务人己")
check("快照里没有的案件会现场检索（真没有才返回 need_folder）",
      bool(folder_searches_since(n)) and missing.get("need_folder") is True, missing)
wait_index_not_running()

# 过期（超过 refresh_days 天）：退回现场检索，并在后台刷新快照
with server._DISK_INDEX_LOCK:
    data = server._load_disk_index()
    data["synced_at"] = time.time() - 8 * 86400
    server._save_disk_index(data)
check("超过 7 天视为过期", server.disk_index_stale() is True)
server._DISK_INDEX_RUN["last_try"] = 0.0   # 模拟「上次刷新已是几天前」，不受失败限频影响
reset_caches()
n = len(CLI_CALLS)
loc = server.locate_case_folder("主表", "合肥某某科技有限公司", "张某某")
check("过期后退回现场检索", loc.get("from_index") is not True
      and bool(folder_searches_since(n)), loc.get("from_index"))
check("过期后后台自动刷新了快照", wait_index_idle() and server.disk_index_stale() is False)

# 刷新间隔按配置判断
server.CONFIG["archive"]["index"]["refresh_days"] = 30
with server._DISK_INDEX_LOCK:
    data = server._load_disk_index()
    data["synced_at"] = time.time() - 8 * 86400
    server._save_disk_index(data)
check("间隔设为 30 天时 8 天不算过期", server.disk_index_stale() is False)
server.CONFIG["archive"]["index"]["refresh_days"] = 0
check("间隔填 0 按 1 天处理", server.disk_index_config()["refresh_days"] == 1
      and server.disk_index_stale() is True)
server.CONFIG["archive"]["index"]["refresh_days"] = 7
server.refresh_disk_index()

# 快照之后才新建的案件文件夹：现场检索仍能找到
NEW = DISK.add_folder("A20240505客户己-债务人庚", SPACE)
reset_caches()
n = len(CLI_CALLS)
server._DISK_INDEX_RUN["last_try"] = 0.0
loc = server.locate_case_folder("主表", "客户己", "债务人庚")
check("快照里没有的新案件文件夹仍能现场检索到",
      len(loc.get("candidates") or []) == 1 and loc["candidates"][0]["id"] == NEW
      and bool(folder_searches_since(n)), loc.get("candidates"))
wait_index_idle()
check("补刷新后新文件夹进入快照",
      any(f["id"] == NEW for f in server._load_disk_index()["spaces"].get(SPACE, [])))

# 关闭快照：直接现场检索
server.CONFIG["archive"]["index"]["enabled"] = False
reset_caches()
n = len(CLI_CALLS)
loc = server.locate_case_folder("主表", "合肥某某科技有限公司", "张某某")
check("关闭快照后直接检索微盘", loc.get("from_index") is not True
      and bool(folder_searches_since(n)))
server.CONFIG["archive"]["index"]["enabled"] = True


# ================= 9. 后台归档队列 =================
section("9 后台归档队列")
def wait_jobs_idle(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if not server.archive_jobs()["active"]:
            return True
        time.sleep(0.05)
    return False


def job_by_id(job_id):
    return next((j for j in server.archive_jobs()["jobs"] if j["id"] == job_id), {})


MAT_Q = os.path.join(TMP, "材料_队列")
mkfile(os.path.join(MAT_Q, "民事起诉状_客户壬.docx"), "起诉状")
mkfile(os.path.join(MAT_Q, "授权委托书.pdf"), "委托书")
mkfile(os.path.join(MAT_Q, "证据01_借条.pdf"), "借条")
CASE_Q = DISK.add_folder("A20240606客户壬-债务人癸", SPACE)
DISK.add_folder("证据材料", SPACE, CASE_Q)
DISK.add_folder("法律文书", SPACE, CASE_Q)
req_q = {"case": {"parties": [{"name": "客户壬", "role": "原告"}, {"name": "债务人癸", "role": "被告"}]},
         "alias": "客户壬", "folder": MAT_Q, "sheet_name": "主表",
         "folder_id": CASE_Q, "space_name": SPACE, "folder_name": "A20240606客户壬-债务人癸"}
server.refresh_disk_index()
reset_caches()
en = server.archive_enqueue(req_q)
check("入队立即返回「排队中」", en.get("ok") is True and en["job"]["state"] == "queued", en)
check("入队即给出总份数，进度不会显示 0 / 0", en["job"].get("total") == 3, en["job"])
check("队列在后台执行完毕", wait_jobs_idle())
jq = job_by_id(en["job"]["id"])
check("任务完成，3 份全部上传", jq.get("state") == "done" and (jq.get("result") or {}).get("uploaded") == 3
      and jq.get("done") == 3, jq.get("result"))
check("进度计数与总份数一致", jq.get("total") == 3 and jq.get("done") == 3, (jq.get("total"), jq.get("done")))
check("任务标题为「客户-债务人」", jq.get("title") == "客户壬-债务人癸", jq.get("title"))

# 多单连续入队：按顺序串行执行，全部完成
mkfile(os.path.join(MAT_Q, "证据02_转账记录.pdf"), "转账")
mkfile(os.path.join(MAT_Q, "证据03_催收记录.pdf"), "催收")
en1 = server.archive_enqueue(dict(req_q, only=["证据02_转账记录.pdf"]))
en2 = server.archive_enqueue(dict(req_q, only=["证据03_催收记录.pdf"]))
check("只重试指定文件时入队份数按过滤后计算",
      en1["job"].get("total") == 1 and en2["job"].get("total") == 1,
      (en1["job"].get("total"), en2["job"].get("total")))
check("两单都执行完毕", wait_jobs_idle())
j1, j2 = job_by_id(en1["job"]["id"]), job_by_id(en2["job"]["id"])
check("两单都已完成且各上传 1 份",
      j1.get("state") == "done" and j2.get("state") == "done"
      and (j1.get("result") or {}).get("uploaded") == 1 and (j2.get("result") or {}).get("uploaded") == 1,
      (j1.get("state"), j2.get("state")))
check("按入队顺序先后完成", j1.get("finished_at", 0) <= j2.get("finished_at", 0))
check("归档记录写入 state.json", any(j.get("id") == en1["job"]["id"]
                                    for j in server._load_state().get("archive_jobs", [])))

# 进度回调：每归档完一份调用一次
calls = []
reset_caches()
rr2 = server.filing_archive_run(dict(req_q, only=["证据02_转账记录.pdf"]),
                                on_item=lambda i, total, res: calls.append((i, total, res["name"])))
check("进度回调每份调用一次", [c[0] for c in calls] == [1] and calls[0][1] == 1, calls)
calls = []
reset_caches()
server.filing_archive_run(dict(req_q, only=["证据01_借条.pdf", "证据02_转账记录.pdf"]),
                          on_item=lambda i, total, res: calls.append((i, total, res["name"])))
check("多份时回调序号 1、2 且总数为 2", [c[0] for c in calls] == [1, 2]
      and all(c[1] == 2 for c in calls), calls)

# 重启恢复：上次没做完的任务标记为已中断，不会自动重传
with server._STATE_LOCK:
    st = server._load_state_unlocked()
    st["archive_jobs"] = [{"id": "aj_old", "title": "旧任务", "state": "running", "total": 3,
                           "done": 1, "created_at": 1, "finished_at": 0, "error": "", "result": None}]
    server._save_state(st)
server._load_archive_jobs()
old = job_by_id("aj_old")
check("重启后未完成的任务标记为已中断", old.get("state") == "interrupted"
      and "中断" in (old.get("error") or ""), old)
check("中断的任务不会重新入队", server._ARCHIVE_QUEUE.empty() and server.archive_jobs()["active"] == 0)


# ================= 10. 上传前核对案件文件夹 =================
section("10 上传前核对案件文件夹（防快照过期后传错位置）")
CASE_X = DISK.add_folder("A20240707客户子-债务人丑", SPACE)
DISK.add_folder("证据材料", SPACE, CASE_X)
mkfile(os.path.join(MAT_Q, "证据09_收据.pdf"), "收据")
req_x = dict(req_q, case={"parties": [{"name": "客户子", "role": "原告"},
                                      {"name": "债务人丑", "role": "被告"}]},
             folder_id=CASE_X, space_name=SPACE, only=["证据09_收据.pdf"],
             folder_name="A20240707客户子-债务人丑")
reset_caches()

# 情况一：文件夹被改名，重新检索仍能唯一确定 → 自动改用新的文件夹上传
DISK.rename_folder(CASE_X, "A20240808客户子-债务人丑")
rx = server.filing_archive_run(req_x)
check("文件夹改名后自动重新定位并上传成功",
      rx.get("uploaded") == 1 and (rx.get("folder") or {}).get("id") == CASE_X
      and not rx.get("folder_invalid"), rx)

# 情况二：文件夹被删除，且没有别的候选 → 不硬传，存入本地待归档
DISK.remove_folder(CASE_X)
reset_caches()
mkfile(os.path.join(MAT_Q, "证据10_收据.pdf"), "收据2")
rx2 = server.filing_archive_run(dict(req_x, only=["证据10_收据.pdf"]))
check("文件夹已删除时不强行上传，转存本地待归档",
      rx2.get("folder_invalid") is True and rx2.get("fallback") == 1
      and rx2.get("need_folder") is True and "未找到" in (rx2.get("invalid_reason") or ""), rx2)

# 情况三：文件夹被删除，但另有一个候选 → 自动改用那个候选上传
CASE_Y = DISK.add_folder("A20240909客户子-债务人丑", SPACE)
DISK.add_folder("证据材料", SPACE, CASE_Y)
reset_caches()
mkfile(os.path.join(MAT_Q, "证据11_收据.pdf"), "收据3")
rx3 = server.filing_archive_run(dict(req_x, only=["证据11_收据.pdf"]))
check("文件夹被删除、另有唯一候选时自动改用它上传",
      rx3.get("uploaded") == 1 and (rx3.get("folder") or {}).get("id") == CASE_Y
      and not rx3.get("folder_invalid"), rx3)

# 情况四：有两个候选分不清 → 不上传，请用户选择
CASE_Z = DISK.add_folder("A20241010客户子-债务人丑", SPACE)
reset_caches()
mkfile(os.path.join(MAT_Q, "证据12_收据.pdf"), "收据4")
rx4 = server.filing_archive_run(dict(req_x, only=["证据12_收据.pdf"]))
check("有多个候选分不清时不上传并提示选择",
      rx4.get("folder_invalid") is True and len(rx4.get("candidates") or []) == 2
      and rx4.get("fallback") == 1 and "选择" in (rx4.get("invalid_reason") or ""), rx4)


# ================= 12. 立案回填（点「完成/归档」触发，只写本地待上传队列） =================
# 台账快照、表头读取全部换成内存假数据：不联网、不碰生产的 sheet_cache/sheets.json
section("12 立案回填：与微盘归档同一触发点，先写本地")
SHEET_TMP = os.path.join(TMP, "sheet_cache")
server.SHEET_CACHE_DIR = SHEET_TMP
server.SHEET_CACHE_PATH = os.path.join(SHEET_TMP, "sheets.json")
server._SHEET_CACHE_STATE.update({"loaded": False, "data": None, "corrupt": False})
server._HEADER_CACHE.clear()
server._NAME_INDEX.clear()
server._SHEET_NAME_CACHE.clear()


def letter(i):
    return server.col_letter(i)


def build_headers(titles):
    # col_letter 从 0 起算（第 0 列是 A），与线上表格的列号一致
    return [{"letter": letter(i), "title": t} for i, t in enumerate(titles)]


TITLES_MAIN = ["签订日期", "客户名称", "合同类型", "债务人名称（材料齐全红色，材料签字绿色，立案后取消颜色）",
               "欠款金额", "简要情况-------各业务经理负责", "累计回款金额", "启动服务日期", "已服务天数",
               "累计催收次数", "是否发律师函", "是否同意立案", "立案进度--------各业务经理填写",
               "案件执行情况----各业务经理负责", "立案法院---小尔同学", "法院联系电话",
               "立案提交日期----小尔同学", "立案通过时间----小意"]
TITLES_PEND = list(TITLES_MAIN)
TITLES_PEND[12] = "立案进度----------各业务经理填写"   # 待完结表：没有「提交立案」这个阶段
H_MAIN, H_PEND = build_headers(TITLES_MAIN), build_headers(TITLES_PEND)
CASE_A = {"court_name": "北京市海淀区人民法院",
          "parties": [{"role": "原告", "name": "客户甲"}, {"role": "被告", "name": "债务人乙"}]}


def make_case(client, debtor, court="合肥市蜀山区人民法院"):
    return {"court_name": court,
            "parties": [{"role": "原告", "name": client}, {"role": "被告", "name": debtor}]}


def make_cache():
    return {"sheets": {
        "主表": {"sheet_id": "s_main", "max_row": 20, "max_col": len(H_MAIN), "headers": H_MAIN,
                 "synced_at": "x", "rows": {
                     "3": {"B": "客户甲", "D": "债务人乙", "E": "50000"},
                     "4": {"B": "客户丙", "D": "债务人丁", "E": "60000", "M": "邮寄立案",
                           "O": "合肥市包河区人民法院", "Q": "2026.11.01"},
                     "5": {"B": "客户戊", "D": "债务人己", "E": "70000", "M": "提交立案",
                           "O": "合肥市蜀山区人民法院", "Q": "2026.12.14"},
                 }},
        "待完结": {"sheet_id": "s_pend", "max_row": 20, "max_col": len(H_PEND), "headers": H_PEND,
                   "synced_at": "x", "rows": {
                       "3": {"B": "客户庚", "D": "债务人辛", "E": "80000"},
                   }},
    }, "dirty": {}}


server._SHEET_CACHE_STATE.update({"loaded": True, "data": make_cache()})
server.CONFIG["business_sheets"] = ["主表", "待完结"]
server.CONFIG["mappings"] = {
    "主表": {"filing_date": "立案提交日期", "court": "立案法院", "filing_progress": "立案进度"},
    "待完结": {"filing_date": "立案提交日期", "court": "立案法院"},
}
server.CONFIG["permissions"] = {"enabled": True, "sheets": {},
                               "columns": {"主表": ["O", "Q"], "待完结": ["O", "Q"]},
                               "owner": {"enabled": False}, "court_search": {"enabled": False}}
server._PROTECT_CACHE.clear()
server.workbook_get = lambda: [
    {"name": "主表", "sheet_id": "s_main", "max_row": 20, "max_col": len(H_MAIN)},
    {"name": "待完结", "sheet_id": "s_pend", "max_row": 20, "max_col": len(H_PEND)}]
server._SHEET_NAME_CACHE.update({"s_main": "主表", "s_pend": "待完结"})
SHEET_NAME_OF = {"s_main": "主表", "s_pend": "待完结"}


def fake_cells_get_csv(sheet, rng):
    """按 A1 范围返回单元格（第 2 行是表头，其余行取本地快照），模拟线上表格读取。"""
    m = re.match(r"^([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$", str(rng or ""))
    if not m or sheet not in SHEET_NAME_OF:
        return ""
    entry = server._SHEET_CACHE_STATE["data"]["sheets"][SHEET_NAME_OF[sheet]]
    titles = {h["letter"]: h["title"] for h in entry["headers"]}
    c1, r1 = m.group(1), int(m.group(2))
    c2, r2 = m.group(3) or c1, int(m.group(4) or r1)
    out = []
    for r in range(r1, r2 + 1):
        vals = []
        # col_index 从 1 起算、col_letter 从 0 起算：按列序号遍历时换算一次
        for n in range(server.col_index(c1), server.col_index(c2) + 1):
            L = server.col_letter(n - 1)
            vals.append(titles.get(L, "") if r == 2 else str((entry["rows"].get(str(r)) or {}).get(L, "")))
        buf = io.StringIO()
        csv.writer(buf).writerow(vals)
        out.append(buf.getvalue().rstrip("\r\n"))
    return "\n".join(out)


server.cells_get_csv = fake_cells_get_csv
server._ensure_local_row = lambda *a, **k: None   # 行已在本地快照中，不触发同步
FILED = "2026-12-14"
server._NAME_INDEX.clear()
server._HEADER_CACHE.clear()


def row_vals(sheet_name, r):
    with server._SHEET_CACHE_LOCK:
        return dict(((server._SHEET_CACHE_STATE["data"]["sheets"][sheet_name]["rows"]).get(str(r))) or {})


def dirty_cells(sheet_name, r):
    return dict(((server._SHEET_CACHE_STATE["data"]["dirty"].get(sheet_name) or {}).get(str(r))) or {})


def reset_ledger_cache():
    with server._SHEET_CACHE_LOCK:
        server._SHEET_CACHE_STATE.update({"loaded": True, "data": make_cache()})
    server._NAME_INDEX.clear()
    server._HEADER_CACHE.clear()


# 12.1 回填建议：三个字段都列出；「立案进度」所在列未开放权限时标为不可写，其余两格照常可写
reset_ledger_cache()
sg = server.filing_ledger_suggest(dict(CASE_A), "", FILED)
check("唯一匹配到主表第 3 行", len(sg["candidates"]) == 1 and sg["candidates"][0]["row"] == 3
      and sg["candidates"][0]["sheet_name"] == "主表", sg["candidates"])
cells = {c["field"]: c for c in sg["candidates"][0]["cells"]}
check("列出立案提交日期 / 立案法院 / 立案进度三项",
      list(cells) == ["filing_date", "court", "filing_progress"], list(cells))
check("提交日期固定为流程结束当天（2026.12.14）", cells["filing_date"]["value"] == "2026.12.14",
      cells["filing_date"])
check("法院全称带「人民法院」", cells["court"]["value"] == "北京市海淀区人民法院", cells["court"])
check("空格子的状态为 empty（可自动写）",
      cells["filing_date"]["state"] == "empty" and cells["court"]["state"] == "empty",
      {k: v["state"] for k, v in cells.items()})
check("「立案进度」列未开放权限：标为不可写并说明原因",
      cells["filing_progress"]["state"] == "error" and "未开放写入" in cells["filing_progress"]["error"],
      cells["filing_progress"])
check("待完结表没有「立案进度」这一项",
      [c["field"] for c in server.filing_ledger_suggest(
          make_case("客户庚", "债务人辛"), "", FILED)["candidates"][0]["cells"]]
      == ["filing_date", "court"])

# 12.2 自动回填：唯一匹配行里为空的格子写入本地待上传队列；未开放的列跳过，不影响其余字段
ap1 = server.filing_ledger_apply({"case": CASE_A, "filed_on": FILED})
check("回填状态 partial（两格写入成功、立案进度被跳过）", ap1["status"] == "partial", ap1)
check("写入 2 格（法院、提交日期），立案进度因未开放被跳过",
      ap1["queued"] == 2 and "未写入：立案进度" in ap1["message"], ap1["message"])
v3 = row_vals("主表", 3)
check("本地第 3 行：O=法院、Q=提交日期、M 未改动",
      v3.get("O") == "北京市海淀区人民法院" and v3.get("Q") == "2026.12.14" and "M" not in v3, v3)
d3 = dirty_cells("主表", 3)
check("待上传队列登记了 2 格并记录原值（均为空）",
      set(d3) == {"O", "Q"} and all(d3[k]["old"] == "" for k in d3), d3)
check("返回的回填建议已把写入的格子标成 same",
      all(c["state"] in ("same", "error") for c in ap1["ledger"]["candidates"][0]["cells"]))
check("只写本地：这一步没有任何线上调用", not [c for c in CLI_CALLS if c[0].startswith("sheet cells")])

# 12.3 重复点按钮：已是最新，不再写入，也不会多出待上传项
ap2 = server.filing_ledger_apply({"case": CASE_A, "filed_on": FILED})
check("再次点击返回 same 且不新增待上传", ap2["status"] == "same" and ap2["queued"] == 0
      and len(dirty_cells("主表", 3)) == 2, ap2)

# 12.4 原值不同：不覆盖，提示人工确认
reset_ledger_cache()
ap3 = server.filing_ledger_apply({"case": make_case("客户丙", "债务人丁"), "filed_on": FILED})
v4 = row_vals("主表", 4)
check("已有不同内容时不覆盖、不写入", ap3["status"] == "confirm" and ap3["queued"] == 0
      and v4.get("M") == "邮寄立案" and v4.get("Q") == "2026.11.01"
      and v4.get("O") == "合肥市包河区人民法院" and not dirty_cells("主表", 4), ap3)

# 12.5 原值相同：无需回填
ap4 = server.filing_ledger_apply({"case": make_case("客户戊", "债务人己"), "filed_on": FILED})
check("台账已是最新时返回 same", ap4["status"] == "same" and ap4["queued"] == 0, ap4)

# 12.6 多候选：不猜、不写
reset_ledger_cache()
with server._SHEET_CACHE_LOCK:
    server._SHEET_CACHE_STATE["data"]["sheets"]["主表"]["rows"]["9"] = {"B": "客户甲", "D": "债务人乙"}
server._NAME_INDEX.clear()
ap5 = server.filing_ledger_apply({"case": CASE_A, "filed_on": FILED})
check("匹配到多行时不自动回填并提示选择",
      ap5["status"] == "choose" and ap5["queued"] == 0 and not dirty_cells("主表", 3)
      and not dirty_cells("主表", 9) and len(ap5["ledger"]["candidates"]) == 2, ap5)

# 12.7 只在待完结表匹配到：照常回填法院与提交日期，不写立案进度
reset_ledger_cache()
ap6 = server.filing_ledger_apply({"case": make_case("客户庚", "债务人辛"), "filed_on": FILED})
vp = row_vals("待完结", 3)
check("待完结表：回填法院与提交日期", ap6["status"] == "done" and ap6["queued"] == 2
      and vp.get("O") == "合肥市蜀山区人民法院" and vp.get("Q") == "2026.12.14", ap6)
check("待完结表：立案进度未被写入", "M" not in vp and "M" not in dirty_cells("待完结", 3), vp)

# 12.8 开放「立案进度」列后：三格都写，立案进度固定写「提交立案」
reset_ledger_cache()
server.CONFIG["permissions"]["columns"]["主表"] = ["M", "O", "Q"]
with server._SHEET_CACHE_LOCK:
    server._SHEET_CACHE_STATE["data"]["sheets"]["主表"]["rows"]["10"] = {"B": "客户壬", "D": "债务人癸"}
server._NAME_INDEX.clear()
ap7 = server.filing_ledger_apply({"case": make_case("客户壬", "债务人癸"), "filed_on": FILED})
v10 = row_vals("主表", 10)
check("开放后写入 3 格", ap7["status"] == "done" and ap7["queued"] == 3, ap7)
check("立案进度写入「提交立案」", v10.get("M") == "提交立案", v10)
check("回填提示列出三项", "立案提交日期" in ap7["message"] and "立案法院" in ap7["message"]
      and "立案进度" in ap7["message"], ap7["message"])
# 再次点击：三格都已是最新
ap7b = server.filing_ledger_apply({"case": make_case("客户壬", "债务人癸"), "filed_on": FILED})
check("三格写入后再次点击不再写入", ap7b["status"] == "same" and len(dirty_cells("主表", 10)) == 3, ap7b)

# 12.9 未匹配到台账行
ap8 = server.filing_ledger_apply({"case": make_case("不存在的客户", "不存在的债务人"), "filed_on": FILED})
check("未匹配到台账行时返回 none 且不写入", ap8["status"] == "none" and ap8["queued"] == 0, ap8)

# 12.9b 三个字段所在列都未开放写入：必须明说「没有可写入的单元格」，不能误报「已是最新」
reset_ledger_cache()
server.CONFIG["permissions"]["columns"]["主表"] = []
with server._SHEET_CACHE_LOCK:
    server._SHEET_CACHE_STATE["data"]["sheets"]["主表"]["rows"]["11"] = {"B": "客户子", "D": "债务人丑"}
server._NAME_INDEX.clear()
ap9 = server.filing_ledger_apply({"case": make_case("客户子", "债务人丑"), "filed_on": FILED})
check("全部列未开放时不写入", ap9["queued"] == 0 and not dirty_cells("主表", 11), ap9)
check("全部列未开放时不能误报「台账已是最新」",
      ap9["status"] != "same" and "已是最新" not in (ap9["message"] or ""), ap9)
check("提示说明是哪几列没写以及原因",
      "未开放" in (ap9["message"] or "") and "立案进度" in ap9["message"]
      and "立案提交日期" in ap9["message"], ap9["message"])
server.CONFIG["permissions"]["columns"]["主表"] = ["O", "Q"]

# 12.10 老配置：主表映射里没有「立案进度」→ 启动时自动补上默认列名
old_cfg_path = os.path.join(TMP, "old_config.json")
with open(old_cfg_path, "w", encoding="utf-8") as f:
    json.dump({"business_sheets": ["主表", "待完结"], "docid": "x",
               "mappings": {"主表": {"filing_date": "立案提交日期"},
                            "待完结": {"filing_date": "立案提交日期"}},
               "permissions": {"enabled": False}}, f, ensure_ascii=False)
_real_cfg_path = server.CONFIG_PATH
server.CONFIG_PATH = old_cfg_path
try:
    up = server._init_config()
finally:
    server.CONFIG_PATH = _real_cfg_path
check("老配置启动时自动补上「立案进度」映射",
      (up.get("mappings") or {}).get("主表", {}).get("filing_progress") == "立案进度",
      (up.get("mappings") or {}).get("主表"))
check("待完结表不会被补「立案进度」映射",
      "filing_progress" not in ((up.get("mappings") or {}).get("待完结") or {}), up.get("mappings"))
check("已有的映射保持不变",
      (up.get("mappings") or {}).get("主表", {}).get("filing_date") == "立案提交日期", up.get("mappings"))

# 12.11 写入接口抽取后行为不变：走真实 HTTP 调 /api/write
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
_thread.start()
PORT = httpd.server_address[1]


def http_post(path, body):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    rq = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=data,
                                headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(rq, timeout=20) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


reset_ledger_cache()
st, body = http_post("/api/write", {
    "sheet_id": "s_main", "sheet_name": "主表", "row": 3,
    "updates": [{"field": "filing_date", "value": "2026.12.14"},
                {"field": "court", "value": "北京市海淀区人民法院"}],
    "match": {"client": "客户甲", "debtor": "债务人乙"}})
check("HTTP /api/write 仍可写入本地待上传队列", st == 200 and body.get("ok") is True
      and body.get("queued") == 2 and row_vals("主表", 3).get("Q") == "2026.12.14", body)
st2, body2 = http_post("/api/write", {
    "sheet_id": "s_main", "sheet_name": "主表", "row": 4,
    "updates": [{"field": "filing_date", "value": "2026.12.14"}],
    "match": {"client": "客户丙", "debtor": "债务人丁"}})
check("HTTP /api/write 覆盖前仍要求确认（行为不变）",
      st2 == 200 and body2.get("ok") is False and body2.get("need_confirm") is True, body2)

# 12.12 「－ 删除所选」接口：只能删材料目录内的文件
DEL_DIR = os.path.join(TMP, "删除测试材料")
os.makedirs(DEL_DIR, exist_ok=True)
del_in = mkfile(os.path.join(DEL_DIR, "证据01_合同.pdf"), "合同")
del_out = mkfile(os.path.join(TMP, "目录外文件.pdf"), "不能删")


def http_post_allow_error(path, body):
    try:
        return http_post(path, body)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


st3, body3 = http_post_allow_error("/api/filing/delete_files",
                                   {"paths": [del_in], "folder": DEL_DIR})
check("HTTP 删除材料目录内文件成功", st3 == 200 and body3.get("deleted") == 1
      and not os.path.exists(del_in), (st3, body3))
st4, body4 = http_post_allow_error("/api/filing/delete_files",
                                   {"paths": [del_out], "folder": DEL_DIR})
check("HTTP 删除目录外文件被拒绝且文件保留",
      st4 == 400 and os.path.isfile(del_out), (st4, body4))
st5, body5 = http_post_allow_error("/api/filing/delete_files", {"paths": [del_out]})
check("HTTP 未带材料目录时拒绝删除", st5 == 400 and os.path.isfile(del_out), (st5, body5))
httpd.shutdown()


# ================= 13. 同一文件重复兜底去重 =================
section("13 本地待归档重复副本去重")
dedup_src = mkfile(os.path.join(TMP, "重复兜底源.pdf"), "内容-v1")
DISK.fail = "第一次模拟上传失败"
dv1 = server.archive_one(dedup_src, "重复材料.pdf", "主表", case_fid, "证据材料", SPACE,
                         "客户重复", "债务人重复", source="自动立案")
dkey = server._fallback_key("客户重复", "债务人重复", "证据材料", "重复材料.pdf")
with server._STATE_LOCK:
    st = server._load_state_unlocked()
    st["archive_fallback"][dkey]["time"] = 123456789.0
    server._save_state(st)
DISK.fail = "第二次模拟上传失败"
dv2 = server.archive_one(dedup_src, "重复材料.pdf", "主表", case_fid, "证据材料", SPACE,
                         "客户重复", "债务人重复", source="自动立案")
ddir = os.path.dirname(dv1["path"])
check("同内容重复兜底复用原路径", dv2.get("path") == dv1.get("path")
      and dv2.get("deduplicated") is True, (dv1.get("path"), dv2.get("path")))
check("同内容不生成 (2) 副本", len([x for x in os.listdir(ddir) if x.endswith(".pdf")]) == 1,
      os.listdir(ddir))
check("重复兜底保留首次时间并更新原因", state_book()[dkey].get("time") == 123456789.0
      and "第二次" in (state_book()[dkey].get("reason") or "")
      and state_book()[dkey].get("last_try", 0) > 0, state_book()[dkey])
mkfile(dedup_src, "内容-v2-确实不同")
DISK.fail = "第三次模拟上传失败"
dv3 = server.archive_one(dedup_src, "重复材料.pdf", "主表", case_fid, "证据材料", SPACE,
                         "客户重复", "债务人重复", source="自动立案")
check("内容不同才保留带序号的新版本", dv3.get("path") != dv1.get("path")
      and os.path.basename(dv3.get("path") or "") == "重复材料(2).pdf", dv3.get("path"))
check("同内容一份加不同内容一份共两个文件", len([x for x in os.listdir(ddir) if x.endswith(".pdf")]) == 2,
      os.listdir(ddir))
mkfile(dedup_src, "内容-v1")
DISK.fail = "第四次模拟上传失败"
dv4 = server.archive_one(dedup_src, "重复材料.pdf", "主表", case_fid, "证据材料", SPACE,
                         "客户重复", "债务人重复", source="自动立案")
check("旧内容再次失败复用已有副本且不生成 (3)", dv4.get("path") == dv1.get("path")
      and len([x for x in os.listdir(ddir) if x.endswith(".pdf")]) == 2,
      (dv4.get("path"), os.listdir(ddir)))
check("多次重复后首次时间仍不漂移", state_book()[dkey].get("time") == 123456789.0,
      state_book()[dkey])
DISK.fail = ""

# 同一文件被多个并发归档请求兜底时，也只能留下一个副本。
conc_results = []
def save_concurrent():
    conc_results.append(server._save_fallback_file(
        dedup_src, "并发重复.pdf", "客户并发", "债务人并发", "法律文书", "模拟失败"))
conc_threads = [threading.Thread(target=save_concurrent) for _ in range(8)]
for t in conc_threads:
    t.start()
for t in conc_threads:
    t.join()
conc_paths = {x.get("path") for x in conc_results}
conc_dir = os.path.dirname(next(iter(conc_paths))) if len(conc_paths) == 1 else ""
check("8 个并发兜底请求复用同一副本", len(conc_results) == 8 and len(conc_paths) == 1,
      conc_paths)
check("并发兜底没有产生 (2)(3)", bool(conc_dir) and len(os.listdir(conc_dir)) == 1,
      os.listdir(conc_dir) if conc_dir else conc_results)


# ================= 汇总输出 =================
section("结果")
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    for n, d in FAIL:
        print("  FAIL %s | %s" % (n, d))
print("临时目录：%s" % TMP)
print("捕获的异常日志 %d 条（预期含上传失败/找不到文件夹）" % len(ERRORS))
for s, e in ERRORS[:6]:
    print("  - %s: %s" % (s, e[:120]))
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAIL else 0)
