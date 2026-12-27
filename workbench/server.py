# -*- coding: utf-8 -*-
"""
工作台 桌面版 - 后端服务
流程：批量拖图 -> 识别(API优先/RapidOCR兜底) -> 规则映射 -> 匹配业务行 -> 确认 -> 写入 -> 每日日报
写入格式铁律：日期 2026.12.04；单号 EMS+13位；法院全称带"人民法院"。
"""
import atexit
import base64
import copy
import socket
import csv
import datetime
import filecmp
import functools
import hashlib
import hmac
import io
import json
import mimetypes
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen

import court_query
from filing.evidence_classifier import SUPPORTED_SUFFIXES, classify_file
from filing.settings import FilingSettings
from filing.task import FilingTaskManager

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(ROOT, "config.json")
STATIC_DIR = os.path.join(ROOT, "static")
LOG_PATH = os.path.join(ROOT, "writes.log")
STATE_PATH = os.path.join(ROOT, "state.json")
REPORT_DIR = os.path.join(ROOT, "daily_report")
RECOGNIZED_DIR = os.path.join(ROOT, "recognized")
# HTTP 请求体上限（字节）：识别接口携带 base64 文件，正常请求远小于该值
MAX_BODY_BYTES = 256 * 1024 * 1024
# 桌面版由 pythonw 启动时没有控制台，每次拉起子进程（node/CLI/npm）都可能
# 闪出黑色控制台窗口；后台调用统一加此标志隐藏窗口。
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 法院立案进展查询（保存登录会话，目录不入版本库）
COURT = court_query.CourtQuery(os.path.join(ROOT, "court"))
# 法院账号库（账号/密码 DPAPI 加密落盘，前端只见打码号码）
COURT_ACCOUNTS = court_query.AccountStore(os.path.join(ROOT, "court"))

DEFAULT_CONFIG = {
    "docid": "",
    "doc_name": "",
    "port": 8757,
    "business_sheets": ["主表", "待完结", "完结表", "律所三方"],
    # 工作文件夹：每天收集的材料集中存放目录；启动时自动扫描（含子目录）
    "work_folder": "",
    # 列映射（v3）：{子表名: {标准字段: 真实表头}}，由用户在设置页显式配置，未配置禁止写入
    "mappings": {},
    "doc_search_keywords": ["表", "台账", "进度", "跟踪"],
    "llm": {
        "provider": "zhipu",
        "model": "glm-4.5v",
        "api_key": "",
        "base_url": "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    },
    "rules": {
        "ems_shipping": {"mail_date": "材料邮寄时间", "tracking_no": "邮寄单号"},
        "summons": {"hearing_date": "开庭时间"},
        "court_notice": {"effective_date": "判决书生效时间", "court": "立案法院"},
        # 判决书同时回填「判决日」与「判决生效时间」两列，二者互不覆盖
        "judgment": {"judgment_date": "判决日", "effective_date": "判决书生效时间"},
        "payment": {"fee_date": "缴纳诉讼费时间"},
        "filing_apply": {"filing_date": "立案提交日期", "court": "立案法院"},
        "filing_pass": {"filing_pass_date": "立案通过时间"},
        "chat": {},
        "other": {}
    },
    # 行定位主键：用哪些标准化字段在表里找业务行（用户可在设置页勾选确认）
    "match_keys": ["client_name", "debtor_name", "case_no"],
    "auto_match_score": 0.9,
    # 列写入权限：一个管理员口令 + 按子表勾选可写列（匹配键/金额/合同日期始终只读）
    "admin_password": "",
    # owner=按「归属人列」锁定行：name/phone 为当前操作人，同时也是表格水印的内容来源
    # court_search=立案账号模糊查询总开关：关闭时只能手输账号密码，检索接口也拒绝
    "permissions": {"enabled": False, "sheets": {},
                    "owner": {"enabled": False, "name": "", "phone": "", "sheets": {}},
                    "court_search": {"enabled": False}},
    # 重要事项提醒：上一环节已发生、下一环节仍为空时提醒（每条规则可单独设天数与开关）
    "remind": {
        "enabled": True,
        # 是否在表格里把逾期行整行标成浅红底
        "color_rows": True,
        "sheets": ["主表", "待完结"],
        "rules": {
            "filing": {"on": True, "days": 7},
            "mail": {"on": True, "days": 3},
            # 缴纳诉讼费时间这一列长期未回填（主表 3/373、待完结 36/351），
            # 默认关闭避免 500 条噪声把整张表标红；业务补录后在设置里打开即可
            "fee": {"on": False, "days": 5},
            "hearing": {"on": True, "days": 15},
            "judgment": {"on": True, "days": 30},
        },
        # 已忽略的提醒：sheet|行|规则|基准日；基准日一变即自动恢复提醒
        "ignore": [],
    },
    # 跟踪备注：完整流水写独立子表（一行一条），业务行备注列只留最新一条摘要。
    # 单格 500 字的硬上限决定了备注不能无限追加，因此拆成「流水表 + 摘要」两层。
    "notes": {"enabled": True, "sheet": "跟进记录"},
    # 立案回填：点「完成/归档」时写入「立案进度」的子表与固定文字（先存本地，由用户统一上传）
    "filing_ledger": {
        "progress_sheets": ["主表"],
        "progress_text": "提交立案",
        "progress_header": "立案进度",
    },
    # 微盘归档：{子表名: 微盘空间名}；材料按文书类型自动归入子文件夹
    "archive": {
        "enabled": True,
        # 写入表格时是否自动归档到微盘；关闭后由用户在各卡片上手动上传
        "auto_on_write": True,
        "spaces": {"主表": "A主表法律档案", "待完结": "B待完结法律档案"},
        "subfolders": ["证据材料", "法律文书"],
        "subfolder_aliases": {
            "证据材料": ["证据档案", "证据资料", "证据文件", "证据"],
            "法律文书": ["法律文件", "法律资料", "文书材料", "法律文书材料"]
        },
        "auto_create_subfolder": True,
        # 自动立案归档：材料目录里的原始文件 + 程序生成的文书，按类别分入两个子文件夹。
        # auto_upload=流程结束后自动上传；关闭时由用户点「完成/归档」触发（先看清单再传）
        "filing": {"enabled": True, "auto_upload": False, "include_generated": True},
        # 本地副本清理：enabled=程序退出时删除已成功上传的 uploads 副本；
        # keep_days=启动时兜底清理多少天前的残留（防止异常退出堆积）；
        # delete_source=归档成功后删除工作文件夹内的原文件（默认关闭）
        "cleanup": {"enabled": True, "keep_days": 7, "delete_source": False},
        # 未匹配到案件文件夹时的本地兜底目录（留空=程序目录\待归档）
        "fallback": {"enabled": True, "dir": ""},
        # 本地待归档的集中重试：auto_retry=后台定时自动重试；retry_minutes=间隔（分钟）；
        # warn_days=存放超过多少天仍未归档时在清单里标黄提醒（不会自动删除）
        "pending": {"auto_retry": True, "retry_minutes": 60, "warn_days": 7},
        # 微盘目录快照：enabled=用本地快照定位案件文件夹；refresh_days=每隔多少天在后台刷新一次
        # （设置里可随时手动刷新）。关闭或快照过期时退回现场检索。
        "index": {"enabled": True, "refresh_days": 7}
    },
    "report": {"enabled": True, "time": "18:00", "chat_name": "", "chat_id": ""}
}

def _clean_header_basic(title):
    """去掉表头里的责任人备注（如“材料邮寄时间----小乐”），供配置校验使用。"""
    return re.split(r"-{2,}", str(title or ""))[0].strip()

def _coerce_config(cfg):
    """把手工编辑或异常保存写坏的字段类型纠回默认结构，避免启动时直接崩溃。"""
    if not isinstance(cfg, dict):
        return copy.deepcopy(DEFAULT_CONFIG)
    for key in ("mappings", "rules", "permissions", "archive", "local_table", "llm", "report", "remind"):
        if not isinstance(cfg.get(key), dict):
            default = DEFAULT_CONFIG.get(key)
            cfg[key] = copy.deepcopy(default) if isinstance(default, dict) else {}
    for key in ("business_sheets", "match_keys", "doc_search_keywords"):
        if not isinstance(cfg.get(key), list):
            cfg[key] = list(DEFAULT_CONFIG[key])
    try:
        cfg["auto_match_score"] = float(cfg.get("auto_match_score"))
    except (TypeError, ValueError):
        cfg["auto_match_score"] = DEFAULT_CONFIG["auto_match_score"]
    for key in ("docid", "doc_name", "work_folder"):
        if not isinstance(cfg.get(key), str):
            cfg[key] = ""
    return cfg

def _init_config():
    if not os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        # 配置文件损坏时回退到上次保存的备份，避免程序直接起不来
        bak = CONFIG_PATH + ".bak"
        if not os.path.exists(bak):
            raise
        with open(bak, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        shutil.copy2(bak, CONFIG_PATH)
    cfg = _coerce_config(cfg)
    # 旧「岗位」配置迁移：先把老岗位的字段转成按子表列权限，再补齐默认值
    if "permissions" not in cfg and (cfg.get("role") or ""):
        _old_fields = (cfg.get("roles") or {}).get(cfg["role"]) or []
        if _old_fields:
            cfg["permissions"] = {"enabled": True,
                                  "sheets": {s: list(_old_fields)
                                             for s in cfg.get("business_sheets", [])}}
    cfg.pop("role", None)
    cfg.pop("roles", None)
    # 补齐新增字段（老配置升级）；deepcopy 避免默认值里的嵌套对象被运行时共享改写
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, copy.deepcopy(v))
    # rules 旧格式迁移：
    # v1 列表格式（元素可能还是旧列键 hearing/effective）→ dict 格式 {标准字段: 默认表头名}
    _key_alias = {"hearing": "hearing_date", "effective": "effective_date"}
    _std_header = {"mail_date": "材料邮寄时间", "tracking_no": "邮寄单号",
                   "hearing_date": "开庭时间", "effective_date": "判决书生效时间",
                   "fee_date": "缴纳诉讼费时间", "court": "立案法院",
                   "filing_date": "立案提交日期"}
    for dt, val in (cfg.get("rules") or {}).items():
        if isinstance(val, list):
            cfg["rules"][dt] = {_key_alias.get(x, x): _std_header.get(_key_alias.get(x, x), x)
                                for x in val}
    # 新增图片类型的默认规则补齐（老配置升级）
    for dt, val in DEFAULT_CONFIG["rules"].items():
        cfg["rules"].setdefault(dt, copy.deepcopy(val))
    # match_keys 老配置补齐
    cfg.setdefault("match_keys", ["client_name", "debtor_name", "case_no"])
    # 旧「岗位」配置迁移：老配置里的岗位字段 → 新「按子表列权限」，一次性转换
    cfg.setdefault("admin_password", "")
    cfg.setdefault("permissions", {"enabled": False, "sheets": {}})
    # 权限结构升级：columns=按列字母的写入白名单（覆盖全部列）；
    # owner=按「归属人列」自动锁定单元格（只可编辑归属人为当前操作人的行）
    _perm = cfg["permissions"]
    if not isinstance(_perm, dict):
        _perm = cfg["permissions"] = {"enabled": False, "sheets": {}}
    _perm.setdefault("columns", {})
    _perm.setdefault("owner", {"enabled": False, "name": "", "phone": "", "sheets": {}})
    if not isinstance(_perm.get("owner"), dict):
        _perm["owner"] = {"enabled": False, "name": "", "phone": "", "sheets": {}}
    _perm["owner"].setdefault("sheets", {})
    # 水印新增字段：当前操作人手机号（老配置升级）
    _perm["owner"].setdefault("phone", "")
    # 立案账号模糊查询开关：老配置升级时默认关闭（保护客户信息，需人工开启）
    if not isinstance(_perm.get("court_search"), dict):
        _perm["court_search"] = {"enabled": False}
    _perm["court_search"].setdefault("enabled", False)
    # 重要事项提醒：开关/子表范围/规则/忽略列表补齐（老配置升级）
    _remind = cfg.get("remind")
    if not isinstance(_remind, dict):
        _remind = cfg["remind"] = copy.deepcopy(DEFAULT_CONFIG["remind"])
    _remind.setdefault("enabled", True)
    _remind.setdefault("color_rows", True)
    if not isinstance(_remind.get("sheets"), list) or not _remind.get("sheets"):
        _remind["sheets"] = list(DEFAULT_CONFIG["remind"]["sheets"])
    if not isinstance(_remind.get("ignore"), list):
        _remind["ignore"] = []
    _rrules = _remind.get("rules")
    if not isinstance(_rrules, dict):
        _rrules = _remind["rules"] = {}
    for _rk, _rv in DEFAULT_CONFIG["remind"]["rules"].items():
        _item = _rrules.get(_rk)
        if not isinstance(_item, dict):
            _rrules[_rk] = copy.deepcopy(_rv)
        else:
            _item.setdefault("on", True)
            _item.setdefault("days", _rv["days"])
    # filing 类型拆分为 filing_apply/filing_pass（老配置迁移）
    if "filing" in (cfg.get("rules") or {}):
        old = cfg["rules"].pop("filing")
        cfg["rules"].setdefault("filing_apply", old or {"filing_date": "立案提交日期"})
        cfg["rules"].setdefault("filing_pass", {"filing_date": "立案通过时间"})
    cfg["rules"].setdefault("filing_apply", {"filing_date": "立案提交日期", "court": "立案法院"})
    cfg["rules"].setdefault("filing_pass", {"filing_pass_date": "立案通过时间"})
    # 立案申请截图同时要写「立案法院」（老配置补齐，否则识别出的法院不会被写入）
    _fa = cfg["rules"].get("filing_apply")
    if isinstance(_fa, dict) and "court" not in _fa:
        _fa["court"] = "立案法院"
    # 立案通过时间独立成字段（老配置里它与提交日期共用 filing_date，会导致写错列）
    _fp = cfg["rules"].get("filing_pass")
    if isinstance(_fp, dict) and "filing_pass_date" not in _fp:
        _fp.pop("filing_date", None)
        _fp["filing_pass_date"] = "立案通过时间"
    # 判决书识别出的「判决日」原先只用于推算生效日、不回填，老配置补齐后两列同时写入
    _jd = cfg["rules"].get("judgment")
    if isinstance(_jd, dict):
        _jd.setdefault("judgment_date", "判决日")
    # 列映射（v3）老配置升级：按业务子表建立空映射，等待用户在设置页逐表确认
    # 旧 rules 里的表头名不再参与定位，避免“跨子表靠猜”
    if not isinstance(cfg.get("mappings"), dict):
        cfg["mappings"] = {}
    for _sheet_name in cfg.get("business_sheets", []):
        if not isinstance(cfg["mappings"].get(_sheet_name), dict):
            cfg["mappings"][_sheet_name] = {}
    # 新字段「立案通过时间」：已配置映射的子表自动补上对应列名（按表头前缀匹配）
    for _sn, _mp in cfg["mappings"].items():
        if isinstance(_mp, dict) and _mp and "filing_pass_date" not in _mp:
            _mp["filing_pass_date"] = "立案通过时间"
    # 立案回填新增「立案进度」：只在需要写该列的子表上补默认列名（按表头前缀匹配）
    for _sn in DEFAULT_CONFIG["filing_ledger"]["progress_sheets"]:
        _mp = cfg["mappings"].get(_sn)
        if isinstance(_mp, dict) and _mp and "filing_progress" not in _mp:
            _mp["filing_progress"] = DEFAULT_CONFIG["filing_ledger"]["progress_header"]
    # 微盘归档新增本地副本清理配置（老配置升级）
    if not isinstance(cfg.get("archive"), dict):
        cfg["archive"] = copy.deepcopy(DEFAULT_CONFIG["archive"])
    else:
        cfg["archive"].setdefault("auto_on_write", True)
        cfg["archive"].setdefault("cleanup", copy.deepcopy(DEFAULT_CONFIG["archive"]["cleanup"]))
        cfg["archive"]["cleanup"].setdefault("delete_source", False)
        cfg["archive"].setdefault("fallback", copy.deepcopy(DEFAULT_CONFIG["archive"]["fallback"]))
        cfg["archive"].setdefault("filing", copy.deepcopy(DEFAULT_CONFIG["archive"]["filing"]))
        cfg["archive"].setdefault("pending", copy.deepcopy(DEFAULT_CONFIG["archive"]["pending"]))
        cfg["archive"].setdefault("index", copy.deepcopy(DEFAULT_CONFIG["archive"]["index"]))
    return cfg

CONFIG = _init_config()
# 配置保存互斥：HTTP 线程会并发改 CONFIG 并落盘，共用同一个 .tmp 会互相写坏
_CONFIG_SAVE_LOCK = threading.Lock()
# 自动化立案：独立后台任务（系统 Edge 独立窗口，人工完成验证码与提交）。
# 登录凭据在任务启动时从账号库解密后注入内存，不落盘、不写日志。
FILING_SETTINGS = FilingSettings.build(ROOT, CONFIG)
FILING_TASK = FilingTaskManager(FILING_SETTINGS)


def _filing_account_saver(account_type: str, account: str,
                          password: str, holder_name: str) -> None:
    """登录成功后把账号写入本机账号库（DPAPI 加密落盘，同账号覆盖更新）。

    已经用户确认复刻原工具行为；覆盖更新保留旧备注与证件号码。
    """
    COURT_ACCOUNTS.import_rows([{
        "account_type": account_type,
        "holder_name": (holder_name or "").strip() or account[:3] + "****",
        "account": account,
        "password": password,
        "cert_number": "",
        "remark": "登录/保存自动入库",
    }])


FILING_TASK.account_saver = _filing_account_saver


def _filing_ledger_suggester(case_info, result):
    """立案成功后给任务管理器提供台账回填建议（复用进度更新的匹配引擎）。

    Args:
        case_info: 校验通过的案件信息（CaseInfo 实例）。
        result: 立案流程结果；回填内容不依赖它，状态判定由任务管理器完成。

    Returns:
        dict | None: 台账回填建议；案件信息无法序列化时返回 None。
    """
    try:
        case = case_info.model_dump()
    except AttributeError:
        return None
    return filing_ledger_suggest(case, getattr(case_info, "court_name", "") or "")


FILING_TASK.ledger_suggester = _filing_ledger_suggester


# ---- 自动立案的微盘归档：与进度更新共用定位、子文件夹、重复检查与本地兜底 ----
# 自动立案扫描时的 6 类材料，归档时合并为微盘案件夹的两个子文件夹
_FILING_ARCHIVE_SUBFOLDER = {
    "complaint": "法律文书",
    "identity": "法律文书",
    "agency": "法律文书",
    "service_address": "法律文书",
    "other": "法律文书",
    "evidence": "证据材料",
}
# 程序生成、随案归档的文书（均在输出目录，按案件简称命名）
_FILING_GENERATED_PREFIXES = ("民事起诉状", "证据清单", "立案回执")


def _filing_archive_case(req):
    """从请求里取案件信息：返回 (原告, 被告, 案件简称)。"""
    case = req.get("case") if isinstance(req.get("case"), dict) else {}
    plaintiffs = [str(p.get("name") or "").strip() for p in (case.get("parties") or [])
                  if isinstance(p, dict) and p.get("role") == "原告"]
    defendants = [str(p.get("name") or "").strip() for p in (case.get("parties") or [])
                  if isinstance(p, dict) and p.get("role") == "被告"]
    alias = str(req.get("alias") or case.get("case_number_alias") or "").strip()
    return (next((x for x in plaintiffs if x), ""),
            next((x for x in defendants if x), ""), alias)


def filing_archive_enabled():
    """自动立案的微盘归档是否启用（总开关与立案专用开关都开着才算启用）。"""
    cfg = CONFIG.get("archive") or {}
    return cfg.get("enabled") is not False and (cfg.get("filing") or {}).get("enabled") is not False


def _filing_archive_items(req, alias):
    """待归档文件清单：材料目录里的原始文件 + 程序生成的文书。

    归档用原始文件而不是合并打包后的 PDF：打包件只是为平台上传临时合并的，
    微盘档案里应保留原件。
    """
    items = []
    root = str(req.get("folder") or "").strip()
    output_dir = os.path.abspath(str(FILING_SETTINGS.output_dir))
    if root and os.path.isdir(os.path.abspath(root)):
        for current, dirs, names in os.walk(os.path.abspath(root)):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in sorted(names):
                path = os.path.join(current, name)
                if (name.startswith(".") or name.startswith("~$")
                        or os.path.splitext(name)[1].lower() not in SUPPORTED_SUFFIXES
                        or not os.path.isfile(path)):
                    continue
                # 材料目录与输出目录重叠时不重复收录程序生成的文书
                if os.path.abspath(path).startswith(output_dir + os.sep) and name.startswith(
                        tuple("%s_" % p for p in _FILING_GENERATED_PREFIXES)):
                    continue
                category = classify_file(name)
                items.append({
                    "name": name, "path": path, "size": os.path.getsize(path),
                    "subfolder": _FILING_ARCHIVE_SUBFOLDER.get(category, "法律文书"),
                    "kind": "材料",
                })
    if (CONFIG.get("archive") or {}).get("filing", {}).get("include_generated", True):
        for prefix in _FILING_GENERATED_PREFIXES:
            for ext in (".docx", ".pdf", ".png"):
                path = os.path.join(str(FILING_SETTINGS.output_dir), "%s_%s%s" % (prefix, alias, ext))
                if alias and os.path.isfile(path):
                    items.append({
                        "name": os.path.basename(path), "path": path,
                        "size": os.path.getsize(path), "subfolder": "法律文书", "kind": "文书",
                    })
    return items


def filing_archive_plan(req):
    """归档清单：定位微盘案件文件夹，并列出将归档的文件及其目标子文件夹。

    只读不写：调用微盘检索与本地扫描，不上传、不落兜底目录。

    Args:
        req: 含 case（案件信息）、folder（材料目录）、alias（案件简称）、
            sheet_name（台账所在子表，决定先查哪个空间）。

    Returns:
        dict: ok、items（文件清单）、candidates（案件文件夹候选）、need_folder、message。
    """
    req = req if isinstance(req, dict) else {}
    if not filing_archive_enabled():
        return {"ok": False, "disabled": True, "error": "微盘归档未启用（可在设置 → 微盘归档 中开启）"}
    client, debtor, alias = _filing_archive_case(req)
    if not client or not debtor:
        return {"ok": False, "error": "案件信息缺少原告或被告名称，无法定位微盘案件文件夹"}
    sheet_name = str(req.get("sheet_name") or "主表")
    if sheet_name not in ((CONFIG.get("archive") or {}).get("spaces") or {}):
        sheet_name = "主表"
    located = locate_case_folder(sheet_name, client, debtor)
    if located.get("ok") is False:
        return {"ok": False, "error": located.get("error") or "微盘检索失败"}
    items = _filing_archive_items(req, alias)
    counts = {}
    for item in items:
        counts[item["subfolder"]] = counts.get(item["subfolder"], 0) + 1
    return {
        "ok": True, "sheet_name": sheet_name,
        "client_name": client, "debtor_name": debtor,
        "items": items, "counts": counts,
        "candidates": located.get("candidates") or [],
        "from_index": bool(located.get("from_index")),
        "need_folder": bool(located.get("need_folder")),
        "space": located.get("space") or "",
    }


def _folder_still_valid(folder_id, expect_name):
    """上传前核对案件文件夹是否仍在、名称是否未变。

    归档清单可能来自本地目录快照，快照之后文件夹可能被改名、移动或删除。
    返回 True=仍可用；False=已失效；None=无法确认（微盘接口异常时不拦截，由后续上传自行报错）。
    """
    if not folder_id or not expect_name:
        return None
    try:
        r = run_cli({"file_id": folder_id}, "disk files get")
    except Exception as e:
        _log_error("核对案件文件夹", e)
        return None
    if r.get("error"):
        return False   # 微盘明确报错（多为文件夹已不存在）
    if not isinstance(r.get("file"), dict):
        return None   # 返回结构不符合预期，无法确认
    info = r.get("file") or {}
    name = info.get("file_name")
    if not name:
        return False   # 查不到这个文件夹
    if str(info.get("type") or "folder") != "folder":
        return False
    return _norm_name(name) == _norm_name(expect_name)


def filing_archive_run(req, on_item=None):
    """执行归档：逐份上传到案件文件夹的对应子文件夹。

    每份文件单独记录结果：已上传 / 已存在（跳过）/ 已存本地待归档（附原因）。
    找不到案件文件夹、或上传失败时，统一存入本地「待归档」，之后可重试。

    Args:
        req: 同 ``filing_archive_plan``，另含 folder_id、space_name（选定的案件
            文件夹）、可选 folder_name（该文件夹的名称，用于上传前核对文件夹是否
            被改名或删除）及可选 only（只重试这些文件名）。
        on_item: 可选回调 ``on_item(序号, 总数, 单份结果)``，每归档完一份调用一次，
            供后台归档队列显示进度。

    Returns:
        dict: ok、results（逐份结果）与 need_folder；案件文件夹已失效时另带
        folder_invalid、invalid_reason 和重新检索到的 candidates。
    """
    req = req if isinstance(req, dict) else {}
    plan = filing_archive_plan(req)
    if not plan.get("ok"):
        return plan
    items = plan["items"]
    only = [str(x) for x in (req.get("only") or []) if x]
    if isinstance(req.get("only"), list) and only:
        items = [item for item in items if item["name"] in set(only)]
    folder_id = str(req.get("folder_id") or "")
    space = str(req.get("space_name") or plan.get("space") or "")
    sheet_name, client, debtor = plan["sheet_name"], plan["client_name"], plan["debtor_name"]
    invalid_reason, invalid_cands = "", []
    if folder_id and req.get("folder_name") and \
            _folder_still_valid(folder_id, req["folder_name"]) is False:
        # 案件文件夹已被改名、移动或删除：现场重新定位。仍不能唯一确定就不上传，
        # 全部存入本地待归档，由用户确认文件夹后再归档（法律材料宁可慢，不可放错）。
        again = locate_case_folder(sheet_name, client, debtor, force=True)
        again_cands = (again or {}).get("candidates") or []
        if again.get("ok") is False:
            invalid_reason = "案件文件夹已变更，重新检索失败：%s" % (again.get("error") or "")
            folder_id = ""
        elif len(again_cands) == 1:
            folder_id = str(again_cands[0].get("id") or "")
            space = str(again_cands[0].get("space_name") or space)
        else:
            folder_id = ""
            invalid_cands = again_cands
            invalid_reason = ("找到 %d 个可能的案件文件夹，请选择一个" % len(again_cands)
                              if again_cands else "未找到案件文件夹")
    results = []
    for idx, item in enumerate(items, 1):
        r = archive_one(item["path"], item["name"], sheet_name, folder_id,
                        item["subfolder"], space, client, debtor, source="自动立案")
        ok = r.get("ok") is not False
        audit_write(sheet_name, "", "fallback" if r.get("fallback") else "archive",
                    "OK" if ok else "FAIL",
                    "%s|%s|%s" % (client, debtor, r.get("error") or "%s/%s%s" % (
                        r.get("subfolder"), r.get("file_name") or r.get("path"),
                        "（已存在，跳过）" if r.get("skipped") else "")))
        results.append({
            "name": item["name"], "subfolder": item["subfolder"], "size": item["size"],
            "ok": ok,
            "skipped": bool(r.get("skipped")),
            "fallback": bool(r.get("fallback")),
            "file_name": r.get("file_name") or "",
            "path": r.get("path") or "",
            "error": r.get("error") or "",
            "fallback_reason": r.get("fallback_reason") or "",
        })
        if on_item:
            try:
                on_item(idx, len(items), results[-1])
            except Exception as e:
                _log_error("归档进度回调", e)
    done = [r for r in results if r["ok"] and not r["fallback"]]
    return {
        "ok": True, "need_folder": not folder_id,
        "folder": {"id": folder_id, "space_name": space},
        "folder_invalid": bool(invalid_reason),
        "invalid_reason": invalid_reason,
        "candidates": invalid_cands,
        "count": len(results),
        "uploaded": len([r for r in done if not r["skipped"]]),
        "skipped": len([r for r in done if r["skipped"]]),
        "fallback": len([r for r in results if r["fallback"]]),
        "failed": len([r for r in results if not r["ok"]]),
        "results": results,
    }


def save_config():
    """原子写入配置：先落临时文件，备份旧配置后再替换，避免断电/崩溃写坏 config.json。"""
    with _CONFIG_SAVE_LOCK:
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(CONFIG, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(CONFIG_PATH):
            try:
                shutil.copy2(CONFIG_PATH, CONFIG_PATH + ".bak")
            except OSError:
                pass
        os.replace(tmp, CONFIG_PATH)
        # 自动立案模块在启动时读了一份配置（识别引擎 Key / 模型等）；
        # 设置保存后同步刷新，否则改了 Key 要重启程序才对诉状解析生效
        # （启动阶段保存配置时任务管理器尚未创建，跳过即可）
        filing_task = globals().get("FILING_TASK")
        if filing_task is not None:
            try:
                filing_task.update_settings(FilingSettings.build(ROOT, CONFIG))
            except Exception as e:  # 新配置不合法时保留旧配置，不影响本次保存
                _log_error("立案配置热更新", e)

def _hash_password(pwd):
    """PBKDF2 加盐存储管理员口令。"""
    salt = secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pwd.encode("utf-8"), salt.encode("utf-8"), 120000)
    return salt + "$" + h.hex()

def _verify_password(pwd):
    stored = CONFIG.get("admin_password") or ""
    if not stored or "$" not in stored:
        return False
    salt, expect = stored.split("$", 1)
    h = hashlib.pbkdf2_hmac("sha256", pwd.encode("utf-8"), salt.encode("utf-8"), 120000)
    return hmac.compare_digest(h.hex(), expect)

def _today():
    return datetime.date.today().strftime("%Y-%m-%d")

def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# ---------------- 运行状态统计 ----------------

_STATE_LOCK = threading.RLock()
_ERROR_LOG_PATH = os.path.join(ROOT, "errors.log")
_ERROR_LOCK = threading.Lock()

ERROR_LOG_MAX_BYTES = 5 * 1024 * 1024   # errors.log 超过 5MB 轮转为 errors.log.1

def _log_error(scope, exc):
    """把后台线程/接口的异常写入 errors.log，避免错误被静默吞掉。"""
    try:
        line = "%s\t%s\t%s\n" % (_now(), scope, str(exc)[:500])
        with _ERROR_LOCK:
            # 与 writes.log 同口径轮转：超过 5MB 覆盖上一个旧文件
            try:
                if (os.path.exists(_ERROR_LOG_PATH)
                        and os.path.getsize(_ERROR_LOG_PATH) > ERROR_LOG_MAX_BYTES):
                    old = _ERROR_LOG_PATH + ".1"
                    if os.path.exists(old):
                        os.remove(old)
                    os.replace(_ERROR_LOG_PATH, old)
            except OSError:
                pass
            with open(_ERROR_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception:
        pass

def _save_state(st):
    """原子写入 state.json：先落临时文件再替换，避免其他线程读到半截内容。"""
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_PATH)

def _restore_state_backup():
    """state.json 损坏时，取最近一份可解析的备份恢复并回写。"""
    bdir = os.path.join(ROOT, "backup")
    try:
        names = [n for n in os.listdir(bdir)
                 if n.startswith("state.json.") and n.endswith(".bak")]
    except OSError:
        return None
    paths = [os.path.join(bdir, n) for n in names]
    paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    for p in paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue
            _save_state(data)
            return data
        except Exception:
            continue
    return None

def _load_state():
    """读取状态文件；加锁避免与写入线程并发时读到写了一半的内容。"""
    with _STATE_LOCK:
        return _load_state_unlocked()

def _load_state_unlocked():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception as e:
            _log_error("读取 state.json", e)
    restored = _restore_state_backup()
    if restored is not None:
        _log_error("state.json 已从备份恢复", STATE_PATH)
        return restored
    return {"last_report_date": "", "stats": {}}

def bump_stat(key, n=1):
    with _STATE_LOCK:
        st = _load_state_unlocked()
        day = st.setdefault("stats", {}).setdefault(_today(), {})
        day[key] = day.get(key, 0) + n
        _save_state(st)

def today_stats():
    st = _load_state()
    return st["stats"].get(_today(), {})

# ---------------- 识别结果归档（供后期统计） ----------------
# 每识别成功一次，落盘一条 JSONL（含判决结果等全部标准字段），
# 后期需要按判决结果、金额、法院等维度统计时可直接汇总，不依赖文档原件。

_RECOGNIZED_LOCK = threading.Lock()

def log_recognized(result, source=""):
    try:
        fields = (result or {}).get("fields") or {}
        if not fields:
            return
        os.makedirs(RECOGNIZED_DIR, exist_ok=True)
        rec = {"time": _now(), "source": os.path.basename(str(source or ""))}
        for k in STD_FIELDS:
            rec[k] = fields.get(k, "")
        path = os.path.join(RECOGNIZED_DIR, "识别结果_%s.jsonl" % _today())
        line = json.dumps(rec, ensure_ascii=False)
        with _RECOGNIZED_LOCK:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        pass

# ---------------- 工作文件夹与已处理记录 ----------------
# 用户把各客户群里的材料集中存到一个自建目录，晚上批量处理。
# 已处理记录（规范路径 → 文件修改时间）写入 state.json，下次扫描自动跳过；
# 若文件之后被修改（mtime 变大），会重新出现在待处理列表里。

def _work_folder():
    return str(CONFIG.get("work_folder") or "").strip()

def _norm_path(p):
    return os.path.normcase(os.path.abspath(str(p)))

def _processed_map():
    return _load_state().get("processed_files", {}) or {}

def mark_processed(path):
    if not path:
        return
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = time.time()
    with _STATE_LOCK:
        st = _load_state_unlocked()
        st.setdefault("processed_files", {})[_norm_path(path)] = mtime
        _save_state(st)

def _in_work_folder(path):
    folder = _work_folder()
    if not folder:
        return False
    root = _norm_path(folder) + os.sep
    return _norm_path(path).startswith(root)

# ---------------- wecom-cli 封装 ----------------
# 工具固定安装到项目目录 tools\wecom，装一次永久生效，不依赖系统 PATH：
# npm -g 会把包装进当前 Node 的全局目录（如 Trae 内置 SDK 目录），那里常因权限/占用导致 EPERM。

_WECOM_CLI = None

def _cli_local_dir():
    return os.path.join(ROOT, "tools", "wecom")

def _cli_local_path():
    base = os.path.join(_cli_local_dir(), "node_modules", ".bin")
    for name in ("wecom-cli.cmd", "wecom-cli.ps1", "wecom-cli"):
        p = os.path.join(base, name)
        if os.path.exists(p):
            return p
    return ""

def _cli_path():
    global _WECOM_CLI
    if _WECOM_CLI is None:
        import shutil
        _WECOM_CLI = _cli_local_path() or shutil.which("wecom-cli") or "wecom-cli"
    return _WECOM_CLI

def _cli_js_path():
    """本地 wecom-cli 的 Node 入口脚本；存在即可绕开 cmd.exe 直接调用。"""
    p = os.path.join(_cli_local_dir(), "node_modules", "@wecom", "cli", "bin", "wecom.js")
    return p if os.path.isfile(p) else ""

def _node_exe():
    """优先使用发布包内置的 Node 运行时，其次系统 PATH 里的 node。"""
    import shutil
    p = os.path.join(ROOT, "runtime", "node", "node.exe")
    if os.path.isfile(p):
        return p
    return shutil.which("node") or ""

def _cli_cmd(subcmd):
    """构造 CLI 命令：能用 node 直跑时不用 shell。

    cmd.exe 的命令行上限约 8191 字符，且会把参数里的 %变量名% 当环境变量展开；
    直接调用 node 可避开这两个问题。返回 (命令列表, 是否走 shell)。
    """
    js, node = _cli_js_path(), _node_exe()
    if js and node:
        return [node, js] + subcmd.split(), False
    return [_cli_path()] + subcmd.split(), True

# wecom-cli 的"用户目录"重定向到项目内：
# CLI 默认把授权配置写到 C 盘用户目录（~/.config/wecom），在受限环境会写入失败。
# 用 CLI 官方环境变量 WECOM_CLI_CONFIG_DIR / WECOM_CLI_LOG_DIR 指定，配置存到项目内、随项目迁移。
CLI_HOME = os.path.join(ROOT, "tools", "wecom-home")
CLI_CONFIG_DIR = os.path.join(CLI_HOME, "config")
CLI_LOG_DIR = os.path.join(CLI_HOME, "logs")

# 回退目录 = wecom-cli 官方默认配置目录（厂商自身的路径策略允许写入）
FALLBACK_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "wecom")
FALLBACK_LOG_DIR = os.path.join(os.path.expanduser("~"), ".config", "wecom-logs")

# 所有 CLI 调用串行化：多个 wecom-cli 进程同时读写同一配置目录会导致
# 授权落盘（临时文件重命名的原子写）失败，必须全局互斥。
_CLI_LOCK = threading.RLock()

def _dir_writable(path):
    try:
        probe = os.path.join(path, ".write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False

def cli_temp_cleanup():
    """清理授权中断残留的临时密钥文件，避免阻塞下次原子写入。"""
    dirs = [CLI_CONFIG_DIR, os.path.join(CLI_CONFIG_DIR, "home", ".config", "wecom")]
    for d in dirs:
        try:
            for name in os.listdir(d):
                if name.startswith("..encryption_key.tmp"):
                    try:
                        os.remove(os.path.join(d, name))
                    except Exception:
                        pass
        except Exception:
            pass

def _has_auth_state(d):
    try:
        return os.path.exists(os.path.join(d, ".encryption_key"))
    except Exception:
        return False

def _switch_to_fallback():
    """把 CLI 配置目录切换到厂商默认目录（用户资料目录内）。"""
    global CLI_CONFIG_DIR, CLI_LOG_DIR
    CLI_CONFIG_DIR, CLI_LOG_DIR = FALLBACK_CONFIG_DIR, FALLBACK_LOG_DIR
    for d in (CLI_CONFIG_DIR, CLI_LOG_DIR):
        os.makedirs(d, exist_ok=True)

def _prepare_cli_dirs():
    """确定 CLI 配置目录：已有授权的一侧优先，其次项目目录，最后回退目录。"""
    global CLI_CONFIG_DIR, CLI_LOG_DIR
    for d in (CLI_CONFIG_DIR, CLI_LOG_DIR, FALLBACK_CONFIG_DIR, FALLBACK_LOG_DIR):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
    # 注意：不要因为 C 盘用户目录里有旧授权就切回去。
    # 密钥文件按 HOME 解析，切回 C 盘会再次出现“拒绝访问”，统一留在项目目录。
    if not _dir_writable(CLI_CONFIG_DIR):
        _switch_to_fallback()
    cli_temp_cleanup()

def cli_env():
    env = dict(os.environ)
    # 发布包内置 Node 运行时：优先用它，避免要求用户单独安装 Node.js
    node_dir = os.path.join(ROOT, "runtime", "node")
    if os.path.isfile(os.path.join(node_dir, "node.exe")):
        env["PATH"] = node_dir + os.pathsep + env.get("PATH", "")
    env["WECOM_CLI_CONFIG_DIR"] = CLI_CONFIG_DIR
    env["WECOM_CLI_LOG_DIR"] = CLI_LOG_DIR
    # wecom-cli 的密钥文件走 ~/.config/wecom，不受 WECOM_CLI_CONFIG_DIR 控制；
    # 把 HOME 也指到项目内，避免写 C 盘用户目录（系统权限会直接拒绝）。
    home_dir = os.path.join(CLI_CONFIG_DIR, "home")
    try:
        os.makedirs(home_dir, exist_ok=True)
    except OSError:
        pass
    env["HOME"] = home_dir
    env["USERPROFILE"] = home_dir
    env["XDG_CONFIG_HOME"] = os.path.join(home_dir, ".config")
    return env

_CLI_FAIL_STATE = {"auth_expired": False}
# 单次 CLI 请求的 JSON 字符上限：node 直跑受 CreateProcess 约 32k 限制，
# 走 cmd.exe 时只有约 8k，取更保守值防止命令被截断。
CLI_MAX_PAYLOAD_CHARS = 20000
CLI_MAX_PAYLOAD_CHARS_SHELL = 7600


def run_cli(payload, subcmd):
    """调用 wecom-cli，返回解析后的 JSON dict。"""
    text = json.dumps(payload, ensure_ascii=False)
    cmd, use_shell = _cli_cmd(subcmd)
    limit = CLI_MAX_PAYLOAD_CHARS_SHELL if use_shell else CLI_MAX_PAYLOAD_CHARS
    if len(text) > limit:
        raise RuntimeError("单次请求数据过大（%d 字符，上限 %d），请分批后重试" % (len(text), limit))
    cmd += ["--json", text]
    try:
        with _CLI_LOCK:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=60,
                               shell=use_shell, env=cli_env(), creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        # 超时异常与进程失败统一成 RuntimeError，接口层能给出明确提示而不是 500
        raise RuntimeError("wecom-cli 响应超时（60 秒），请稍后重试或重启程序")
    if p.returncode != 0:
        raw = (p.stdout or "") + (p.stderr or "")
        # 853004：CLI 登录令牌过期。auth show 仍显示 authorized（只看本地绑定文件），
        # 这里记下来，让授权状态和界面提示如实反映需要重新扫码。
        if "853004" in raw or "token expired" in raw.lower():
            _CLI_FAIL_STATE["auth_expired"] = True
        # 保留完整提示：企微授权链接较长，截断会导致链接不可用
        raise RuntimeError("wecom-cli 失败: %s %s" % (p.stdout[-4000:], p.stderr[-4000:]))
    _CLI_FAIL_STATE["auth_expired"] = False
    return json.loads(p.stdout)

_AUTH_CACHE = {"ts": 0.0, "data": None}
AUTH_CACHE_TTL = 5.0


def auth_status(force=False):
    """检测企微授权状态，并解析当前绑定的机器人 Bot ID。

    Args:
        force: 为 True 时忽略缓存，强制重新调用 CLI。

    Returns:
        dict: authorized / bot_id / raw；结果缓存 5 秒，避免每个请求都起 node 进程。
    """
    if _CLI_FAIL_STATE.get("auth_expired"):
        return {"authorized": False, "bot_id": "",
                "raw": "登录令牌已过期（853004），请重新扫码授权"}
    # 授权绑定进行中时不再拉起新的 CLI 进程：并发读写同一配置目录
    # 会打断绑定结果的原子落盘（表现为 .encryption_key 写入失败）。
    if _INIT_STATE.get("running"):
        return {"authorized": False, "raw": "授权绑定进行中，请稍候", "bot_id": ""}
    now = time.time()
    if not force and _AUTH_CACHE["data"] is not None and now - _AUTH_CACHE["ts"] < AUTH_CACHE_TTL:
        return _AUTH_CACHE["data"]
    try:
        cmd, use_shell = _cli_cmd("auth show")
        with _CLI_LOCK:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                               timeout=15, shell=use_shell, env=cli_env(),
                               creationflags=_NO_WINDOW)
        raw = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
        out = (p.stdout or "").strip().lower()
        # 注意：unauthorized 包含 authorized 子串，必须先排除
        ok = p.returncode == 0 and "authorized" in out and "unauthorized" not in out
        m = re.search(r"Bot ID:\s*([A-Za-z0-9_\-]+)", raw)
        data = {"authorized": ok, "raw": raw[:200], "bot_id": m.group(1) if m else ""}
        _AUTH_CACHE["ts"] = now
        _AUTH_CACHE["data"] = data
        return data
    except Exception as e:
        return {"authorized": False, "raw": str(e)[:200], "bot_id": ""}

def auth_rebind(mode="interactive"):
    """打开独立终端窗口执行机器人绑定。

    wecom-cli 的选择/手动输入模式强制要求真实终端（TTY），
    因此这里弹出新的控制台窗口交给用户操作，而不是在后台静默执行。
    """
    # PowerShell 中调用带引号的路径必须用调用运算符 &，否则会报“意外的标记”
    cmd = ["powershell", "-NoExit", "-Command", '& "%s" auth init' % _cli_path()]
    if mode == "manual":
        cmd[-1] = '& "%s" auth init --manual' % _cli_path()
    try:
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        subprocess.Popen(cmd, creationflags=flags, env=cli_env())
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# 授权引导：程序内直接调起扫码授权，无需用户碰终端
QR_PATH = os.path.join(ROOT, "auth_qr.png")
_INIT_STATE = {"running": False, "output": "", "done": False, "error": ""}

def _kill_stale_cli():
    """只结束本程序遗留的 wecom-cli(node) 进程，避免误杀其他程序。

    本地 CLI 由 node 运行，进程名并不是 wecom-cli.exe；按命令行里是否包含
    本项目的 wecom.js 路径来精确匹配，避免把机器上其他 node 进程一起杀掉。
    """
    if os.name != "nt":
        return
    js = _cli_js_path()
    if not js:
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='node.exe'\" | "
        "Where-Object { $_.CommandLine -and $_.CommandLine.Contains('%s') } | "
        "ForEach-Object { $_.ProcessId }" % js.replace("'", "''"))
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, encoding="utf-8",
                           timeout=20, creationflags=flags)
        for line in (p.stdout or "").splitlines():
            pid = line.strip()
            if pid.isdigit():
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", pid],
                                   capture_output=True, timeout=10, creationflags=flags)
                except Exception:
                    pass
    except Exception:
        pass

def _auth_init_once():
    """跑一次授权 CLI，返回 (退出码, 输出文本)。"""
    cmd, use_shell = _cli_cmd("auth init --noninteractive")
    cmd += ["--output-qrcode", QR_PATH]
    if os.path.exists(QR_PATH):
        try:
            os.remove(QR_PATH)
        except Exception:
            pass
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", shell=use_shell, env=cli_env(),
                         creationflags=_NO_WINDOW)
    try:
        for line in p.stdout:
            _INIT_STATE["output"] += line
            if len(_INIT_STATE["output"]) > 4000:
                _INIT_STATE["output"] = _INIT_STATE["output"][-4000:]
        p.wait(timeout=300)
        return p.returncode, _INIT_STATE["output"]
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
        raise

def _auth_init_worker():
    try:
        _kill_stale_cli()
        cli_temp_cleanup()
        code, out = _auth_init_once()
        # CLI 落盘失败（.encryption_key 发布失败）时自动恢复：
        # 先清理残留；若当前是项目目录，则切换到 CLI 默认目录再试一次。
        # 用户无需手动改配置，只需按新二维码重扫。
        if code != 0 and "encryption_key" in out:
            cli_temp_cleanup()
            # 只有项目目录真的不可写时才切到用户目录（否则 HOME 指回 C 盘会再次失败）
            if CLI_CONFIG_DIR != FALLBACK_CONFIG_DIR and not _dir_writable(CLI_CONFIG_DIR):
                _switch_to_fallback()
                note = "项目目录写入受限，已切换到用户配置目录"
            else:
                note = "首次写入失败，已清理残留"
            _INIT_STATE["output"] += "\n[自动重试] %s，已重新生成二维码，请重新扫码…\n" % note
            time.sleep(1.0)
            _kill_stale_cli()
            _auth_init_once()
        _INIT_STATE["done"] = True
    except Exception as e:
        _INIT_STATE["error"] = str(e)[:300]
        _INIT_STATE["done"] = True
    finally:
        _INIT_STATE["running"] = False

def auth_init_start():
    if _INIT_STATE["running"]:
        return {"ok": True, "msg": "授权流程进行中"}
    _prepare_cli_dirs()
    _INIT_STATE.update({"running": True, "output": "", "done": False, "error": ""})
    threading.Thread(target=_auth_init_worker, daemon=True).start()
    return {"ok": True, "msg": "已发起授权，等待扫码"}

def auth_init_status():
    return _INIT_STATE

# ---------------- 环境自检与一键安装 ----------------

def env_check():
    """检测运行环境：OCR引擎、企微命令行、Node.js、授权、API Key。"""
    import shutil
    import importlib.util
    rapidocr = importlib.util.find_spec("rapidocr_onnxruntime") is not None
    bundled_node = os.path.isfile(os.path.join(ROOT, "runtime", "node", "node.exe"))
    wecom_ok = bool(_cli_local_path()) or shutil.which("wecom-cli") is not None
    ver = ""
    if wecom_ok:
        try:
            cmd, use_shell = _cli_cmd("--version")
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                               timeout=15, shell=use_shell, env=cli_env(),
                               creationflags=_NO_WINDOW)
            ver = (p.stdout or "").strip().splitlines()[-1][:60] if (p.stdout or "").strip() else ""
        except Exception:
            pass
    return {
        "python": sys.version.split()[0],
        "rapidocr": rapidocr,
        "wecom_cli": wecom_ok,
        "wecom_cli_version": ver,
        "node": shutil.which("node") is not None or bundled_node,
        "npm": shutil.which("npm") is not None,
        "authorized": auth_status()["authorized"],
        "llm_ready": llm_ready(),
    }

_INSTALL_STATE = {"running": False, "target": "", "output": "", "done": False, "ok": None}

_INSTALL_COMMANDS = {
    # rapidocr 必须装进本程序所在的 Python 环境（sys.executable），不能用裸 pip（环境可能不一致）
    "rapidocr": lambda: [sys.executable, "-m", "pip", "install", "rapidocr-onnxruntime"],
    # wecom-cli 装进项目目录（--prefix），避免写系统/Node 全局目录触发 EPERM；装一次永久生效
    # Windows 下需用 shutil.which 解析 npm.cmd 完整路径，配合 shell=False 执行
    "wecom-cli": lambda: [shutil.which("npm") or "npm.cmd", "install", "--prefix", _cli_local_dir(), "@wecom/cli"],
}

def _env_install_worker(target):
    global _WECOM_CLI
    try:
        cmd = _INSTALL_COMMANDS[target]()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", shell=False,
                             creationflags=_NO_WINDOW)
        for line in p.stdout:
            _INSTALL_STATE["output"] += line
            if len(_INSTALL_STATE["output"]) > 6000:
                _INSTALL_STATE["output"] = _INSTALL_STATE["output"][-6000:]
        p.wait(timeout=600)
        _INSTALL_STATE["ok"] = (p.returncode == 0)
    except Exception as e:
        _INSTALL_STATE["ok"] = False
        _INSTALL_STATE["output"] += "\n[异常] " + str(e)[:300]
    finally:
        if target == "wecom-cli":
            _WECOM_CLI = None  # 安装后清缓存，下次调用重新解析可执行路径
        _INSTALL_STATE["done"] = True
        _INSTALL_STATE["running"] = False

def env_install_start(target):
    if target not in _INSTALL_COMMANDS:
        return {"ok": False, "msg": "未知安装项"}
    if _INSTALL_STATE["running"]:
        return {"ok": False, "msg": "已有安装任务进行中，请等待完成"}
    _INSTALL_STATE.update({"running": True, "target": target, "output": "", "done": False, "ok": None})
    threading.Thread(target=_env_install_worker, args=(target,), daemon=True).start()
    return {"ok": True, "msg": "安装已开始，界面将实时显示进度"}

def env_install_status():
    return _INSTALL_STATE

def docs_list():
    """枚举当前授权身份有权限访问的在线表格/智能表格。"""
    kws = CONFIG.get("doc_search_keywords", ["表", "台账"])
    data = run_cli({"keywords": kws, "doc_types": ["sheet", "smartsheet"], "limit": 50}, "doc search")
    out = []
    for d in data.get("docs", []):
        out.append({
            "docid": d.get("docid", ""),
            "name": d.get("doc_name", ""),
            "doc_type": d.get("doc_type", ""),
            "creator": d.get("creator_userid_name", ""),
            "modify_time": d.get("modify_time", ""),
        })
    return out

def _workbook_get_remote():
    docid = CONFIG["docid"]
    data = run_cli({"docid": docid}, "sheet workbook get")
    out = []
    for s in data.get("sheets", []):
        m = re.search(r":\s*([A-Z]+)(\d+)", s.get("range", "A1:A1"))
        out.append({
            "sheet_id": s["sheet_id"], "name": s["name"],
            "max_row": int(m.group(2)) if m else 100,
            "max_col": m.group(1) if m else "AN",
        })
    return out

_WORKBOOK_CACHE = {"ts": 0.0, "data": None}
_WORKBOOK_LOCK = threading.Lock()
WORKBOOK_TTL = 60  # 秒；改表结构后最多延迟这么久刷新

def workbook_get():
    """带短 TTL 缓存：匹配/检索每张图都会取子表清单，避免反复启动 wecom-cli。"""
    with _WORKBOOK_LOCK:
        cached = _WORKBOOK_CACHE["data"]
        if cached is not None and time.time() - _WORKBOOK_CACHE["ts"] < WORKBOOK_TTL:
            return cached
    data = _workbook_get_remote()
    with _WORKBOOK_LOCK:
        _WORKBOOK_CACHE["ts"] = time.time()
        _WORKBOOK_CACHE["data"] = data
    return data

def _clear_workbook_cache():
    with _WORKBOOK_LOCK:
        _WORKBOOK_CACHE["data"] = None


def _sheet_name_by_id(sheet_id) -> str:
    """按子表 ID 反查子表名称。

    按 ID 操作的链路（线上写入、快照回写）需要拿回表名才能定位本地快照。

    Args:
        sheet_id: 子表 ID。

    Returns:
        str: 子表名称；找不到时返回空串。
    """
    if not sheet_id:
        return ""
    if _storage_mode() == "crm":
        # 数据库模式的子表标识是 "crm:<表名>"（或直接传表名），绝不反查腾讯文档
        s = str(sheet_id)
        if s.startswith("crm:"):
            return s[4:]
        if s in (CONFIG.get("business_sheets") or []):
            return s
        return ""
    for info in workbook_get():
        if str(info.get("sheet_id") or "") == str(sheet_id):
            return str(info.get("name") or "")
    return ""


def cells_get_csv(sheet, rng):
    data = run_cli({"docid": CONFIG["docid"], "sheet": sheet, "range": rng, "csv": True}, "sheet cells get")
    return data.get("csv_data", "")

def cells_find(sheet, keyword, rng=None, match_entire=False):
    payload = {"docid": CONFIG["docid"], "sheet": sheet, "keyword": keyword, "limit": 100}
    if rng:
        payload["range"] = rng
    if match_entire:
        payload["match_entire_cell"] = True
    data = run_cli(payload, "sheet cells find")
    return data.get("matches", [])

_DATE_FIELD_KEYS = {"mail_date", "hearing", "hearing_date", "judgment_date",
                    "effective", "effective_date", "fee_date", "filing_date",
                    "filing_pass_date"}
# 开庭时间必须精确到时分；其余日期字段只到日
_TIME_FIELD_KEYS = {"hearing", "hearing_date"}


_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
# 时分：“15:00” / “上午9时30分” / “九时” / “下午3点” / “中午12时”
_CLOCK_RE = re.compile(r"(?<!\d)(\d{1,2})[:：](\d{2})(?!\d)")
_TIME_RE = re.compile(r"(上午|中午|下午|晚上)?\s*(\d{1,2}|[零一二三四五六七八九十]{1,3})\s*[时点]\s*"
                      r"(\d{1,2}|[零一二三四五六七八九十]{1,3})?\s*分?")


def _cn_to_int(s):
    """中文数字（九 / 十 / 十一 / 二十三）转整数；失败返回 None。"""
    s = (s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if s.startswith("十"):
        return 10 + (_CN_DIGITS.get(s[1:], 0) if len(s) > 1 else 0)
    if "十" in s:
        a, _, b = s.partition("十")
        return _CN_DIGITS.get(a, 0) * 10 + (_CN_DIGITS.get(b, 0) if b else 0)
    return _CN_DIGITS.get(s)


def _int_to_cn(n):
    digits = "零一二三四五六七八九"
    n = int(n)
    if n < 10:
        return digits[n]
    if n < 20:
        return "十" + (digits[n - 10] if n > 10 else "")
    return digits[n // 10] + "十" + (digits[n % 10] if n % 10 else "")


def _parse_time_like(value):
    """从文本里取时分，返回 (时, 分) 或 None；只有日期时返回 None。"""
    s = str(value or "")
    m = _CLOCK_RE.search(s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        return (h, mi) if 0 <= h <= 23 and 0 <= mi <= 59 else None
    m = _TIME_RE.search(s)
    if not m:
        return None
    h = _cn_to_int(m.group(2))
    mi = _cn_to_int(m.group(3)) if m.group(3) else 0
    if h is None or mi is None:
        return None
    if m.group(1) in ("下午", "晚上") and h < 12:
        h += 12
    elif m.group(1) == "中午" and h < 11:
        h += 12
    return (h, mi) if 0 <= h <= 23 and 0 <= mi <= 59 else None


def _parse_date_like(value):
    """把日期文本或 Excel 序列号解析成 date，解析不了返回 None。"""
    if value is None or value == "":
        return None
    s = str(value).strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):
        try:
            serial = float(s)
        except ValueError:
            return None
        if 20000 <= serial <= 80000:  # Excel 1900 基准日期序列号
            return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(serial))
    s = s.split(" ")[0]
    s = re.sub(r"[年月/．-]", ".", s.replace("日", ""))
    m = re.search(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", s)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def values_equal(field, expected, got):
    """回读等价比较：日期按真实日期比较（2026.10.07 = 2026/10/7 = Excel 序列号），
    其余字段按去掉空白后的文本比较。"""
    if field in _DATE_FIELD_KEYS:
        de, dg = _parse_date_like(expected), _parse_date_like(got)
        if de and dg:
            if field in _TIME_FIELD_KEYS:
                te, tg = _parse_time_like(expected), _parse_time_like(got)
                # 两边都带时分才比时分；单元格被格式化成日期时读回只剩日期，按日期比避免误判失败
                if te and tg:
                    return de == dg and te == tg
            return de == dg
    return re.sub(r"\s+", "", str(got if got is not None else "")) == \
        re.sub(r"\s+", "", str(expected if expected is not None else ""))


_LOG_LOCK = threading.Lock()
LOG_MAX_BYTES = 5 * 1024 * 1024   # 单个日志超过 5MB 即轮转为 writes.log.1

def _append_log(line):
    """追加写入审计日志；超限自动轮转，避免长期使用无限增长。"""
    with _LOG_LOCK:
        try:
            if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > LOG_MAX_BYTES:
                try:
                    os.replace(LOG_PATH, LOG_PATH + ".1")
                except OSError:
                    pass
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass

def audit_write(sheet_name: str, row_no, field: str, status: str, detail: str = "") -> None:
    """把写入请求与拦截原因记入 writes.log，便于排查"没有任何写入日志"的情况。

    Args:
        sheet_name: 子表名。
        row_no: 行号，未知时传 0。
        field: 标准字段名，未知时传 "-"。
        status: REQUEST / NOT_CONFIGURED / COLUMN_NOT_FOUND / EMPTY_VALUE / NOTHING_TO_WRITE。
        detail: 补充说明（字段列表或错误原因）。
    """
    _append_log("%s\t%s\tR%s\t%s\t%s\t%s\n" % (
        _now(), sheet_name or "?", row_no or 0, field or "-",
        status, (detail or "")[:200]))


def cells_set(sheet, addr, value, verify=True, field=""):
    payload = {"docid": CONFIG["docid"], "sheet": sheet, "range": addr,
               "cell": {"value": value}, "verify": verify}
    data = run_cli(payload, "sheet cells set")
    ok = True
    detail = ""
    vr = data.get("cell")
    if verify and vr is not None:
        got = vr.get("value") if isinstance(vr, dict) else vr
        ok = values_equal(field, value, got)
        if not ok:
            detail = "回读=%s" % got
    _append_log("%s\t%s\t%s\t%s\t%s\t%s\n" % (
        _now(), sheet, addr, value, "OK" if ok else "VERIFY_MISMATCH", detail))
    bump_stat("written" if ok else "verify_failed")
    return {"ok": ok, "readback": vr}

# ---------------- 表头解析与列映射 ----------------

_HEADER_CACHE = {}
_HEADER_CACHE_TTL = 60   # 在线表格随时可能插列/改名，缓存最多存活 60 秒

def col_letter(idx):
    s = ""
    idx += 1
    while idx:
        idx, r = divmod(idx - 1, 26)
        s = chr(65 + r) + s
    return s

def get_header_map(sheet, force=False):
    """读取子表第二行表头，返回 {列字母: 表头原文}。

    缓存 60 秒后自动过期：白天有人在线插列时，避免长期用旧列号把数据写到错列。
    空表头不写入缓存，防止首次读取失败后永久返回空。
    """
    if _storage_mode() == "crm":
        name = _sheet_name_by_id(sheet) or str(sheet or "")
        entry = (_load_sheet_cache().get("sheets") or {}).get(name) or {}
        return {h["letter"]: h.get("title", "") for h in (entry.get("headers") or [])}
    hit = _HEADER_CACHE.get(sheet)
    if not force and hit and time.time() - hit[0] < _HEADER_CACHE_TTL:
        return hit[1]
    csv_text = cells_get_csv(sheet, "A2:AN2")
    row = _parse_csv_line(csv_text)
    hmap = {}
    for i, txt in enumerate(row):
        if txt and str(txt).strip():
            hmap[col_letter(i)] = str(txt).strip()
    if hmap:
        _HEADER_CACHE[sheet] = (time.time(), hmap)
    return hmap

def _parse_csv_line(text):
    """解析单行 CSV（支持带引号、含逗号/换行的单元格），返回第一行的字段列表。"""
    import csv, io
    text = (text or "").strip("\n")
    if not text:
        return []
    try:
        return next(csv.reader(io.StringIO(text)))
    except StopIteration:
        return []

def _parse_csv_records(text):
    """把整段 CSV 解析为记录列表。

    必须整体解析：单元格内可能含换行，按 '\\n' 切行会把一行拆成多行，
    导致其后所有行的行号整体错位（表现为定位到的行号比实际大）。
    """
    import csv, io
    try:
        records = list(csv.reader(io.StringIO(text or "")))
    except Exception:
        return []
    # 去掉末尾的空记录（尾部空白单元格不算数据）
    while records and not any((c or "").strip() for c in records[-1]):
        records.pop()
    return records

def read_cell(sheet, addr):
    """读取单个单元格的当前值（整行 CSV 导出可能因空列而错位，故按格读）。"""
    if _storage_mode() == "crm":
        m = re.match(r"^([A-Z]+)(\d+)$", str(addr or "").strip().upper())
        if not m:
            return ""
        name = _sheet_name_by_id(sheet) or str(sheet or "")
        entry = (_load_sheet_cache().get("sheets") or {}).get(name) or {}
        vals = (entry.get("rows") or {}).get(m.group(2)) or {}
        return vals.get(m.group(1), "")
    rec = _parse_csv_line(cells_get_csv(sheet, "%s:%s" % (addr, addr)))
    return rec[0] if rec else ""

# ==================== 微盘归档 ====================
UPLOAD_DIR = os.path.join(ROOT, "uploads")
_MATERIAL_LEGAL_TYPES = {"judgment", "summons", "court_notice", "payment",
                         "filing_apply", "filing_pass", "ems_shipping"}
_MATERIAL_LEGAL_WORDS = ["判决书", "裁定书", "调解书", "传票", "开庭通知", "受理通知",
                         "诉讼费", "律师函", "起诉状", "执行通知", "公告", "裁决书"]
_MATERIAL_EVIDENCE_WORDS = ["聊天", "微信", "合同", "借条", "欠条", "转账", "回单",
                            "对账", "收据", "发票", "照片", "截图", "居间"]

def _save_source_file(data, filename):
    """把导入的原始材料落盘保存，作为微盘上传与追溯的来源。返回相对路径。"""
    day = time.strftime("%Y%m%d")
    d = os.path.join(UPLOAD_DIR, day)
    os.makedirs(d, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", os.path.basename(filename or "file")) or "file"
    path = os.path.join(d, "%s_%s" % (os.urandom(4).hex(), safe))
    with open(path, "wb") as f:
        f.write(data)
    return os.path.relpath(path, ROOT)

# 上传成功的本地副本：程序退出时统一删除；启动时另清理过期残留
_UPLOADED_FILES = set()
_UPLOADED_LOCK = threading.Lock()

def mark_uploaded_copy(path):
    try:
        ref = os.path.relpath(path, ROOT)
    except Exception:
        ref = path
    with _UPLOADED_LOCK:
        _UPLOADED_FILES.add(ref)

def cleanup_uploaded_copies():
    """程序退出时删除已成功上传的本地副本（只动 uploads 目录内文件）。"""
    cfg = (CONFIG.get("archive") or {}).get("cleanup") or {}
    if cfg.get("enabled", True) is False:
        return
    with _UPLOADED_LOCK:
        refs = list(_UPLOADED_FILES)
        _UPLOADED_FILES.clear()
    base = os.path.abspath(UPLOAD_DIR) + os.sep
    for ref in refs:
        real = os.path.abspath(os.path.join(ROOT, ref))
        if real.startswith(base) and os.path.isfile(real):
            try:
                os.remove(real)
            except Exception:
                pass

def purge_stale_uploads():
    """启动兜底：清理 keep_days 天前的残留副本及空目录。"""
    cfg = (CONFIG.get("archive") or {}).get("cleanup") or {}
    if cfg.get("enabled", True) is False:
        return
    try:
        days = int(cfg.get("keep_days", 7))
    except Exception:
        days = 7
    cutoff = time.time() - max(days, 1) * 86400
    if not os.path.isdir(UPLOAD_DIR):
        return
    for day in os.listdir(UPLOAD_DIR):
        d = os.path.join(UPLOAD_DIR, day)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            p = os.path.join(d, name)
            try:
                if os.path.isfile(p) and os.path.getmtime(p) < cutoff:
                    os.remove(p)
            except Exception:
                pass
        try:
            if not os.listdir(d):
                os.rmdir(d)
        except Exception:
            pass

atexit.register(cleanup_uploaded_copies)

def fallback_archive_dir():
    """未匹配案件文件夹时的本地兜底目录；留空则用程序目录下的「待归档」。"""
    cfg = (CONFIG.get("archive") or {}).get("fallback") or {}
    d = str(cfg.get("dir") or "").strip()
    if not d:
        return os.path.join(ROOT, "待归档")
    if not os.path.isabs(d):
        d = os.path.join(ROOT, d)
    return os.path.abspath(d)

def _safe_seg(s):
    """把客户/债务人名转成合法目录名。"""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(s or "")).strip(" .")
    return s[:80]

def _delete_to_recycle_bin(path):
    """把文件移入 Windows 回收站；失败返回 False（由调用方退回普通删除）。"""
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_uint16),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x40          # 放进回收站，可撤销
        FOF_NOCONFIRMATION = 0x10
        FOF_SILENT = 0x4
        FOF_NOERRORUI = 0x400
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        # pFrom 需要以两个空字符结尾的缓冲区
        op.pFrom = ctypes.cast(ctypes.create_unicode_buffer(os.path.abspath(path), len(os.path.abspath(path)) + 2),
                               wintypes.LPCWSTR)
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return rc == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False


def remove_source_after_archive(source_path):
    """归档成功后按配置删除工作文件夹内的原文件（移入回收站，可恢复）。"""
    cfg = (CONFIG.get("archive") or {}).get("cleanup") or {}
    if cfg.get("delete_source") is not True:
        return None
    p = str(source_path or "").strip()
    if not p:
        return None
    real = os.path.abspath(p)
    if not _in_work_folder(real) or not os.path.isfile(real):
        return None
    try:
        if not _delete_to_recycle_bin(real):
            os.remove(real)
    except Exception as e:
        return "原文件删除失败：%s" % e
    with _STATE_LOCK:
        st = _load_state_unlocked()
        (st.get("processed_files") or {}).pop(_norm_path(real), None)
        _save_state(st)
    return "deleted"

def save_fallback(file_ref, sheet_name, row="", client="", debtor="", filename="",
                  source_path="", subfolder="", reason=""):
    """未匹配案件文件夹或上传失败时的本地兜底（不删除 uploads 副本）。

    目录结构与微盘案件夹一致（日期/客户-债务人/子文件夹/文件），之后人工上传
    或程序重试成功时可以按原位置放回。
    """
    cfg = (CONFIG.get("archive") or {}).get("fallback") or {}
    if cfg.get("enabled", True) is False:
        raise RuntimeError("未启用本地兜底归档")
    real = os.path.abspath(os.path.join(ROOT, file_ref))
    if not real.startswith(os.path.abspath(UPLOAD_DIR) + os.sep):
        raise RuntimeError("归档源文件不在上传目录内")
    if not os.path.isfile(real):
        raise RuntimeError("归档源文件已失效，请重新导入该材料")
    name = os.path.basename(file_ref).split("_", 1)[-1] or os.path.basename(real)
    return _save_fallback_file(real, name, client, debtor, subfolder, reason, source_path,
                               sheet_name, row, "进度更新")

_FALLBACK_COPY_LOCK = threading.RLock()


def _save_fallback_file(real, name, client, debtor, subfolder, reason, source_path="",
                        sheet_name="", row="", source=""):
    """按本地兜底目录结构落盘一份副本（进度更新与自动立案共用）。

    同内容重复兜底直接复用原副本，不再制造 (2)(3) 文件；只有内容确实不同才
    保留带序号的新版本。state.json 始终保留首次落入时间，供超期提醒使用。
    """
    real = os.path.abspath(real)
    if not os.path.isfile(real):
        raise RuntimeError("归档源文件已失效")
    safe = re.sub(r'[\\/:*?"<>|\r\n]', "_", os.path.basename(name or "")) or os.path.basename(real)
    case = "-".join([x for x in (_safe_seg(client), _safe_seg(debtor)) if x]) or "未识别案件"
    fallback_base = os.path.abspath(fallback_archive_dir())
    dest_dir = os.path.join(fallback_base, time.strftime("%Y%m%d"), case)
    allowed = (CONFIG.get("archive") or {}).get("subfolders") or ["证据材料", "法律文书"]
    if subfolder in allowed:   # 两个子文件夹名固定，不接受其它路径片段
        dest_dir = os.path.join(dest_dir, subfolder)
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except Exception as e:
        raise RuntimeError("兜底目录不可写：%s" % e)

    key = _fallback_key(client, debtor, subfolder, name)
    now = time.time()
    with _FALLBACK_COPY_LOCK:
        # 跨日期重复失败时，也优先复用登记过的旧副本，但路径必须仍在待归档目录内。
        with _STATE_LOCK:
            book = _load_state_unlocked().get("archive_fallback") or {}
            old_value = book.get(key) if isinstance(book, dict) else None
        old = _fallback_record(key, old_value) if old_value is not None else {}
        old_path = os.path.abspath(str(old.get("path") or ""))
        reused = False
        dest = ""
        if old_path.startswith(fallback_base + os.sep) and os.path.isfile(old_path):
            try:
                if filecmp.cmp(real, old_path, shallow=False):
                    dest, reused = old_path, True
            except OSError:
                pass

        # 同时检查旧版本遗留的同名及带序号副本，避免再次生成内容相同的 (2)(3)。
        canonical = os.path.join(dest_dir, safe)
        base, ext = os.path.splitext(canonical)
        candidate, index = canonical, 2
        while not dest:
            if os.path.exists(candidate):
                if os.path.isfile(candidate):
                    try:
                        same = filecmp.cmp(real, candidate, shallow=False)
                    except OSError:
                        same = False
                    if same:
                        dest, reused = candidate, True
                        break
                candidate = "%s(%d)%s" % (base, index, ext)
                index += 1
                continue
            dest = candidate
        if not reused:
            try:
                shutil.copy2(real, dest)
            except Exception as e:
                raise RuntimeError("保存兜底文件失败：%s" % e)

        rec = {"path": dest, "reason": reason or "未找到案件文件夹",
               "time": old.get("time") or now,
               "sheet_name": str(sheet_name or ""), "row": row if row is not None else "",
               "source": source or ""}
        if old.get("last_try"):
            rec["last_try"] = old["last_try"]
        if reused:
            rec["last_try"] = now
        _fallback_book("set", key, rec)
    removed = remove_source_after_archive(source_path)
    # 归档成功后才把源文件记为已处理（写表时未标记的卡片在这里闭环）
    mark_processed(source_path)
    return {"ok": True, "path": dest, "file_name": os.path.basename(dest),
            "category": subfolder or "本地待归档", "subfolder": subfolder or "本地待归档",
            "fallback": True, "fallback_reason": reason or "未找到案件文件夹",
            "deduplicated": reused, "source_removed": removed == "deleted",
            "source_remove_msg": removed if removed not in (None, "deleted") else ""}

def classify_material(doc_type, filename="", text=""):
    """判断材料归入「法律文书」还是「证据材料」。"""
    s = "%s %s" % (filename or "", (text or "")[:800])
    if doc_type in _MATERIAL_LEGAL_TYPES:
        return "法律文书"
    has_evidence = any(k in s for k in _MATERIAL_EVIDENCE_WORDS)
    has_legal = any(k in s for k in _MATERIAL_LEGAL_WORDS)
    if has_legal and not has_evidence:
        return "法律文书"
    return "证据材料"

def archive_space(sheet_name):
    """子表 → 微盘空间名。"""
    return ((CONFIG.get("archive") or {}).get("spaces") or {}).get(sheet_name, "")

def _disk_search(space_name, keywords, limit=50):
    payload = {"keywords": [k for k in keywords if k], "search_type": "folder", "limit": limit}
    if space_name:
        payload["space_keywords"] = [space_name]
    return run_cli(payload, "disk files search")

_LOCATE_CACHE = {}
_LOCATE_CACHE_TTL = 300   # 同一案件 5 分钟内重复定位直接复用，减少微盘检索次数


# ---------------- 微盘目录快照 ----------------
# 微盘没有「列出文件夹内容」的接口，只能按空间名分页检索出全部文件夹。程序在后台把
# 目录拉一次存到本地（默认每周刷新一次，设置里可随时手动刷新），定位案件文件夹时先查
# 快照，归档清单可以立即列出，用户不必在流程里等现场检索。
# 快照只用于「列归档计划」：真正上传前会核对案件文件夹是否仍在，查重也始终实时进行。
_DISK_INDEX_PATH = os.path.join(ROOT, "disk_index.json")
_DISK_INDEX_LOCK = threading.RLock()
_DISK_INDEX_STATE = {"loaded": False, "data": None}
_DISK_INDEX_RUN = {"running": False, "last_try": 0.0}
_DISK_INDEX_RETRY_GAP = 600   # 刷新失败后至少隔 10 分钟再试
_DISK_INDEX_PAGES = 200      # 每个空间最多翻 200 页（2 万个文件夹），防止分页异常时死循环


def disk_index_config():
    """目录快照配置：enabled=是否使用；refresh_days=每隔多少天自动刷新一次。"""
    cfg = (CONFIG.get("archive") or {}).get("index") or {}
    try:
        days = int(cfg.get("refresh_days", 7))
    except (TypeError, ValueError):
        days = 7
    return {"enabled": cfg.get("enabled", True) is not False,
            "refresh_days": max(1, min(365, days))}


def _load_disk_index():
    with _DISK_INDEX_LOCK:
        if _DISK_INDEX_STATE["loaded"] and _DISK_INDEX_STATE["data"] is not None:
            return _DISK_INDEX_STATE["data"]
        data = {}
        try:
            with open(_DISK_INDEX_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as e:
            # 快照只是加速用的缓存：坏了就隔离留存并当作没有，归档会退回现场检索
            _log_error("微盘目录快照读取", e)
            _quarantine_file(_DISK_INDEX_PATH)
            data = {}
        if not isinstance(data, dict):
            _quarantine_file(_DISK_INDEX_PATH)
            data = {}
        data.setdefault("synced_at", 0.0)
        data.setdefault("spent", 0.0)
        data.setdefault("error", "")
        data.setdefault("spaces", {})
        _DISK_INDEX_STATE["data"] = data
        _DISK_INDEX_STATE["loaded"] = True
        return data


def _save_disk_index(data=None):
    data = data if data is not None else _load_disk_index()
    with _DISK_INDEX_LOCK:
        tmp = _DISK_INDEX_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, _DISK_INDEX_PATH)


def disk_index_status():
    """目录快照状态（设置页显示用，不发任何微盘请求）。"""
    data = _load_disk_index()
    cfg = disk_index_config()
    synced_at = float(data.get("synced_at") or 0.0)
    spaces = data.get("spaces") or {}
    return {"ok": True, "enabled": cfg["enabled"], "refresh_days": cfg["refresh_days"],
            "synced_at": synced_at, "spent": float(data.get("spent") or 0.0),
            "count": sum(len(v) for v in spaces.values() if isinstance(v, list)),
            "spaces": {k: len(v) for k, v in spaces.items() if isinstance(v, list)},
            "stale": disk_index_stale(), "running": bool(_DISK_INDEX_RUN["running"]),
            "error": str(data.get("error") or "")}


def disk_index_stale(now=None):
    """快照是否需要刷新：从没建过，或上次刷新已超过 refresh_days 天。"""
    synced_at = float(_load_disk_index().get("synced_at") or 0.0)
    if not synced_at:
        return True
    return (time.time() if now is None else now) - synced_at >= disk_index_config()["refresh_days"] * 86400


def refresh_disk_index():
    """按空间名分页检索全部文件夹，整份替换本地快照；失败时保留旧快照并记下原因。"""
    with _DISK_INDEX_LOCK:
        if _DISK_INDEX_RUN["running"]:
            return {"ok": False, "busy": True, "error": "微盘目录正在刷新中，请稍候"}
        _DISK_INDEX_RUN["running"] = True
        _DISK_INDEX_RUN["last_try"] = time.time()
    started = time.time()
    try:
        names = []
        for name in ((CONFIG.get("archive") or {}).get("spaces") or {}).values():
            name = str(name or "").strip()
            if name and name not in names:
                names.append(name)
        if not names:
            raise RuntimeError("未配置微盘空间名")
        spaces, seen = {}, set()
        for space_name in names:
            cursor = ""
            for _page in range(_DISK_INDEX_PAGES):
                payload = {"search_type": "folder", "limit": 100,
                           "sort_by": "modify_time", "space_keywords": [space_name]}
                if cursor:
                    payload["cursor"] = cursor
                r = run_cli(payload, "disk files search")
                for f in (r.get("files") or []):
                    if f.get("type") != "folder" or not f.get("id") or f["id"] in seen:
                        continue
                    seen.add(f["id"])
                    # 空间名是按关键词匹配的，结果可能来自名字相近的别的空间：按返回的实际空间名归类
                    real_space = str(f.get("space_name") or space_name)
                    spaces.setdefault(real_space, []).append({
                        "id": f["id"], "type": "folder",
                        "file_name": f.get("file_name") or "",
                        "folder_id": f.get("folder_id") or "",
                        "space_name": real_space, "path": f.get("path") or ""})
                cursor = r.get("next_cursor") or ""
                if not cursor or not r.get("has_more"):
                    break
        with _DISK_INDEX_LOCK:
            data = _load_disk_index()
            data.update({"version": 1, "synced_at": time.time(),
                         "spent": round(time.time() - started, 1), "error": "",
                         "spaces": spaces})
            _save_disk_index(data)
        return {"ok": True, "count": len(seen), "spent": round(time.time() - started, 1),
                "spaces": {k: len(v) for k, v in spaces.items()}}
    except Exception as e:
        _log_error("微盘目录快照刷新", e)
        with _DISK_INDEX_LOCK:
            data = _load_disk_index()
            data["error"] = str(e)[:300]
            _save_disk_index(data)
        return {"ok": False, "error": str(e)[:300]}
    finally:
        _DISK_INDEX_RUN["running"] = False


def refresh_disk_index_async(force=False):
    """在后台刷新快照。force=False 时，刷新中或刚失败过（10 分钟内）不重复启动。"""
    with _DISK_INDEX_LOCK:
        if _DISK_INDEX_RUN["running"]:
            return False
        if not force and time.time() - _DISK_INDEX_RUN["last_try"] < _DISK_INDEX_RETRY_GAP:
            return False
        _DISK_INDEX_RUN["last_try"] = time.time()
    threading.Thread(target=refresh_disk_index, daemon=True,
                     name="disk-index-refresh").start()
    return True


def _locate_in_index(client_name, debtor_name):
    """在本地目录快照里定位案件文件夹；返回 None 表示快照里没有（需现场检索）。"""
    data = _load_disk_index()
    items = []
    for lst in (data.get("spaces") or {}).values():
        if isinstance(lst, list):
            items.extend(lst)
    if not items:
        return None
    debtor_norm = _norm_name(core_name((debtor_name or "").strip()))
    client_norm = _norm_name(core_name((client_name or "").strip()))
    if not debtor_norm:
        return None
    result = _folder_result(_score_folders(items, debtor_norm, client_norm), "")
    result["from_index"] = True
    return result


def _disk_index_scheduler():
    """后台线程：启动后先查一次，之后每小时检查一次，快照超过 refresh_days 天才刷新。"""
    time.sleep(40)
    while True:
        try:
            if disk_index_config()["enabled"] and disk_index_stale() and \
                    time.time() - _DISK_INDEX_RUN["last_try"] >= _DISK_INDEX_RETRY_GAP and \
                    archive_check().get("ok"):
                refresh_disk_index()
        except Exception as e:
            _log_error("微盘目录定时刷新", e)
        time.sleep(3600)


_DISK_INDEX_SCHED = {"started": False}


def _start_disk_index_scheduler():
    if _DISK_INDEX_SCHED.get("started"):
        return
    _DISK_INDEX_SCHED["started"] = True
    threading.Thread(target=_disk_index_scheduler, daemon=True,
                     name="disk-index-scheduler").start()

def locate_case_folder(sheet_name, client_name, debtor_name, force=False, row=0):
    """定位案件文件夹（带 5 分钟缓存）；force=True 时强制重新检索。"""
    debtor_name = (debtor_name or "").strip()
    if not debtor_name and row:
        # 兜底：调用方没带出债务人时，直接读该业务行的债务人列，避免误报“缺少债务人名称”
        debtor_name = _row_debtor(sheet_name, row)
    key = (str(sheet_name or ""), str(client_name or "").strip(),
           str(debtor_name or "").strip())
    hit = _LOCATE_CACHE.get(key)
    if not force and hit and time.time() - hit[0] < _LOCATE_CACHE_TTL:
        return copy.deepcopy(hit[1])
    if not force and disk_index_config()["enabled"]:
        if not disk_index_stale():
            # 快照在有效期内：直接在本地定位，不等微盘检索
            local = _locate_in_index(client_name, debtor_name)
            if local and not local.get("need_folder"):
                _LOCATE_CACHE[key] = (time.time(), copy.deepcopy(local))
                return copy.deepcopy(local)
            # 快照里没有：可能是快照之后才建的案件文件夹 → 现场检索，并在后台补一次快照
        # 快照过期、或快照里没有：现场检索，后台刷新快照
        refresh_disk_index_async()
    result = _locate_case_folder_raw(sheet_name, client_name, debtor_name)
    _LOCATE_CACHE[key] = (time.time(), copy.deepcopy(result))
    return result

def _row_debtor(sheet, row_no):
    """读业务行「债务人名称」列的值（用于材料未识别到债务人时的兜底）。"""
    try:
        row_no = int(row_no)
    except Exception:
        return ""
    if not sheet or row_no < 3:
        return ""
    try:
        letter = find_col_in(get_header_map(sheet), TARGET_COLS["debtor"])
        if not letter:
            return ""
        return str(read_cell(sheet, "%s%d" % (letter, row_no)) or "").strip()
    except Exception as e:
        _log_error("读取业务行债务人", e)
        return ""

def _locate_case_folder_raw(sheet_name, client_name, debtor_name):
    """在对应微盘空间内定位案件文件夹；找不到只返回 need_folder，不自动创建。"""
    space = archive_space(sheet_name)
    debtor_raw = (debtor_name or "").strip()
    client_raw = (client_name or "").strip()
    # 表里债务人列常带电话（如“刘必有18019967836”），而文件夹名只有姓名；
    # 统一取核心名后再检索/匹配，避免电话号码导致定位失败。
    debtor = core_name(debtor_raw)
    client = core_name(client_raw)
    if not debtor:
        return {"ok": False, "space": space,
                "error": "该业务行未填写债务人名称，且材料中也没识别到债务人，无法定位微盘文件夹"}
    def _search(space_filter):
        files, cursor = [], ""
        for _ in range(3):
            payload = {"keywords": [k for k in (debtor, client) if k],
                       "search_type": "folder", "limit": 100}
            if space_filter:
                payload["space_keywords"] = [space_filter]
            if cursor:
                payload["cursor"] = cursor
            r = run_cli(payload, "disk files search")
            files.extend(r.get("files") or [])
            cursor = r.get("next_cursor") or ""
            if not cursor or not r.get("has_more"):
                break
        return files

    debtor_norm = _norm_name(debtor)
    client_norm = _norm_name(client)

    def _score(items):
        return _score_folders(items, debtor_norm, client_norm)

    def _dedupe(items):
        seen, out = set(), []
        for f in items:
            k = f.get("id") or "%s/%s" % (f.get("space_name") or "", f.get("file_name") or "")
            if k in seen:
                continue
            seen.add(k)
            out.append(f)
        return out

    try:
        files = _dedupe(_search(space))
    except Exception:
        # 空间名配置失效/检索异常时不直接失败，交给下面的跨空间检索兜底
        files = []
    scored = _score(files)
    # 案件可能已流转到其他子表（如主表 → 待完结），但文件夹仍留在原空间：
    # 当前空间没命中、或只匹配到债务人（不够确定）时，退一步跨空间再搜一次。
    if space and (not scored or max(s for s, _ in scored) < 2):
        try:
            more = _dedupe(_search(""))
        except Exception as e:
            _log_error("微盘跨空间检索", e)
            if not scored:
                return {"ok": False, "space": space, "error": "微盘检索失败：%s" % str(e)[:300]}
            more = []
        seen = {f.get("id") for f in files if f.get("id")}
        files.extend([f for f in more if f.get("id") not in seen])
        scored = _score(files)
    return _folder_result(scored, space)

def _score_folders(items, debtor_norm, client_norm):
    """按债务人/客户名给文件夹打分，返回 [(分数, 文件夹)]；现场检索与目录快照共用。

    1 分=名称含债务人；2 分=同时含客户。案件文件夹以 A/B+8位日期开头，内部子目录
    （如“法律文书/李勇”）不算案件文件夹。
    """
    out = []
    for f in items:
        if f.get("type") != "folder":
            continue
        name = f.get("file_name") or ""
        name_norm = _norm_name(name)
        if debtor_norm not in name_norm:
            continue
        if not re.match(r"^[AB]\d{8}", name) and not (client_norm and client_norm in name_norm):
            continue
        out.append((2 if (client_norm and client_norm in name_norm) else 1, f))
    return out

def _folder_result(scored, space):
    """把打分结果整理成定位结果：最高分并列的文件夹都作为候选，需人工点选。"""
    if not scored:
        return {"ok": True, "space": space, "candidates": [], "need_folder": True,
                "cross_space": False}
    best = max(s for s, _ in scored)
    hits = [f for s, f in scored if s == best]
    cands = [{"id": f.get("id"), "name": f.get("file_name"),
              "space_name": f.get("space_name") or space,
              "path": f.get("path") or ""}
             for f in hits]
    # 命中的文件夹可能不在映射空间里，返回实际空间名，前端提示才不会误导
    hit_space = cands[0].get("space_name") or space
    cross_space = bool(space) and any(c["space_name"] != space for c in cands)
    return {"ok": True, "space": hit_space, "candidates": cands, "need_folder": False,
            "match_level": "debtor+client" if best >= 2 else "debtor",
            "cross_space": cross_space}

_SUB_ALIASES = {
    "证据材料": ["证据材料", "证据档案", "证据资料", "证据文件", "证据"],
    "法律文书": ["法律文书", "法律文件", "法律资料", "文书材料", "法律文书材料"],
}
_SUB_CACHE = {}
_SUB_CACHE_TTL = 600

def _sub_aliases(category):
    cfg = (CONFIG.get("archive") or {}).get("subfolder_aliases") or {}
    return [category] + [x for x in (cfg.get(category) or _SUB_ALIASES.get(category, []))
                         if x and x != category]

def _norm_name(s):
    return re.sub(r"[\s\-_（）()\[\]【】·.。]", "", s or "")

def _sub_rank(name, category):
    """子文件夹与目标类别的匹配度：100 规范名 / 90 别名 / 60 同核心词 / 0 不匹配。"""
    n = _norm_name(name)
    if not n:
        return 0
    if n == _norm_name(category):
        return 100
    if n in [_norm_name(a) for a in _sub_aliases(category)]:
        return 90
    core = _norm_name(category)[:2]
    if core and core in n and len(n) <= len(core) + 4:
        return 60
    return 0

def _find_subfolder(space_name, case_folder_id, category):
    """逐个名称检索案件文件夹下的子文件夹，兼容「证据档案/证据资料」等命名差异。"""
    best = None
    names = [category] + [a for a in _sub_aliases(category)
                          if len(_norm_name(a)) >= 3]
    for kw in names:
        cursor = ""
        # 规范名可能命中上千个同名文件夹，翻页上限放宽；别名只是兜底，翻少一些
        max_pages = 8 if kw == category else 3
        for _ in range(max_pages):
            payload = {"keywords": [kw], "search_type": "folder",
                       "limit": 100, "sort_by": "modify_time"}
            if space_name:
                payload["space_keywords"] = [space_name]
            if cursor:
                payload["cursor"] = cursor
            r = run_cli(payload, "disk files search")
            for f in (r.get("files") or []):
                if f.get("type") != "folder" or f.get("folder_id") != case_folder_id:
                    continue
                rank = _sub_rank(f.get("file_name"), category)
                if rank and (best is None or rank > best[0]):
                    best = (rank, f.get("id"), f.get("file_name"))
                    if rank >= 90:
                        return best
            cursor = r.get("next_cursor") or ""
            if not cursor or not r.get("has_more"):
                break
    return best

def _ensure_subfolder(space_name, case_folder_id, subfolder):
    """取案件文件夹下的子文件夹 (id, 实际名称)，没有则（配置允许时）创建。

    检索本身失败（授权/网络异常）时必须抛出可重试错误、绝不能直接创建，
    否则会在微盘里生成重复目录。
    """
    key = (case_folder_id, subfolder)
    hit = _SUB_CACHE.get(key)
    if hit and time.time() - hit[0] < _SUB_CACHE_TTL:
        return hit[1]
    found = None
    search_error = None
    try:
        found = _find_subfolder(space_name, case_folder_id, subfolder)
    except Exception as e:
        search_error = e
    if not found and space_name:
        # 案件文件夹可能已跨空间命中（映射空间与实际空间不一致），去掉空间过滤再找一次
        try:
            found = _find_subfolder("", case_folder_id, subfolder)
        except Exception as e:
            search_error = search_error or e
    if found:
        val = (found[1], found[2])
        _SUB_CACHE[key] = (time.time(), val)
        return val
    if search_error is not None:
        _log_error("检索子文件夹", search_error)
        raise RuntimeError("检索子文件夹失败（未创建新文件夹，请稍后重试）：%s"
                           % str(search_error)[:200])
    if not (CONFIG.get("archive") or {}).get("auto_create_subfolder", True):
        raise RuntimeError("案件文件夹下没有「%s」子文件夹" % subfolder)
    r = run_cli({"folder_id": case_folder_id, "folder_name": subfolder}, "disk folders create")
    node = {}
    for k in ("folder", "file", "item"):
        node = r.get(k) or {}
        if node.get("id"):
            break
    if not node.get("id") and r.get("id"):
        node = r
    if not node.get("id"):
        raise RuntimeError("创建子文件夹「%s」失败：%s" % (subfolder, json.dumps(r, ensure_ascii=False)[:300]))
    val = (node["id"], node.get("file_name") or subfolder)
    _SUB_CACHE[key] = (time.time(), val)
    return val

def archive_upload(file_ref, sheet_name, folder_id, subfolder, doc_type,
                   filename="", text="", source_path="", space_name="",
                   client="", debtor=""):
    """把本地已保存的材料上传到案件文件夹下对应子目录（进度更新入口）。

    归档规则与自动立案共用 ``archive_one``：重复检查后上传；找不到案件文件夹或
    上传失败时落本地兜底目录。
    """
    if not folder_id:
        raise RuntimeError("未指定案件文件夹")
    sub = subfolder or classify_material(doc_type, filename, text)
    allowed = (CONFIG.get("archive") or {}).get("subfolders") or ["证据材料", "法律文书"]
    if sub not in allowed:
        sub = classify_material(doc_type, filename, text)
    real = os.path.abspath(os.path.join(ROOT, file_ref))
    if not real.startswith(os.path.abspath(UPLOAD_DIR) + os.sep):
        raise RuntimeError("归档源文件不在上传目录内")
    if not os.path.exists(real):
        raise RuntimeError("归档源文件已失效，请重新导入该材料")
    name = os.path.basename(file_ref).split("_", 1)[-1] or os.path.basename(real)
    r = archive_one(real, name, sheet_name, folder_id, sub, space_name, client, debtor,
                    source_path, "", "进度更新")
    if not r.get("ok"):
        return r
    if r.get("fallback"):
        # 本地兜底：uploads 副本保留（重试上传时还要用），源文件已按配置处理
        r.setdefault("source_removed", False)
        r.setdefault("source_remove_msg", "")
        return r
    mark_uploaded_copy(real)  # 上传成功后才允许退出时清理
    removed = remove_source_after_archive(source_path)
    # 归档成功后才把源文件记为已处理（写表时未标记的卡片在这里闭环）
    mark_processed(source_path)
    r["source_removed"] = removed == "deleted"
    r["source_remove_msg"] = removed if removed not in (None, "deleted") else ""
    return r


# ---- 归档核心：进度更新与自动立案共用 ----
# 重复检查：微盘没有「列出文件夹内容」的接口，只能按文件名检索后筛选出目标文件夹
# 下的结果。它只回答「这个文件名在不在」，不做目录遍历。检索失败时不直接上传，
# 否则重复归档会在微盘里留下重复文件。
_FOLDER_FILES_CACHE = {}     # (空间名, 子文件夹ID) → {文件名: 字节大小}（本次运行内累加）
_FOLDER_QUERY_CACHE = {}     # 同上 → {检索关键词: 检索时刻}，避免同一文件名反复检索
_FOLDER_QUERY_TTL = 180


def _search_files_in_folder(space_name, folder_id, keyword):
    """按文件名检索，只保留落在指定文件夹内的文件 {文件名: 字节大小}。"""
    found = {}
    cursor = ""
    for _ in range(3):
        payload = {"keywords": [keyword], "search_type": "file", "limit": 100}
        if space_name:
            payload["space_keywords"] = [space_name]
        if cursor:
            payload["cursor"] = cursor
        r = run_cli(payload, "disk files search")
        for f in (r.get("files") or []):
            if f.get("folder_id") != folder_id or not f.get("file_name"):
                continue
            found[str(f["file_name"])] = f.get("file_size")
        cursor = r.get("next_cursor") or ""
        if not cursor or not r.get("has_more"):
            break
    return found


def _folder_existing_files(space_name, folder_id, name):
    """目标子文件夹内已有的文件 {文件名: 字节大小}（至少包含与 name 同名的那些）。"""
    space = str(space_name or "")
    key = (space, str(folder_id))
    cache = _FOLDER_FILES_CACHE.setdefault(key, {})
    queried = _FOLDER_QUERY_CACHE.setdefault(key, {})
    # 带扩展名的完整文件名为主；再去掉扩展名查一次，兼容检索不认扩展名的情况
    keywords = [name]
    stem = os.path.splitext(name)[0]
    if stem and stem != name:
        keywords.append(stem)
    for kw in keywords:
        if kw in queried and time.time() - queried[kw] < _FOLDER_QUERY_TTL:
            continue
        try:
            found = _search_files_in_folder(space, folder_id, kw)
        except Exception:
            if not space:
                raise
            # 案件文件夹可能跨空间命中：带空间过滤检索失败时去掉过滤再查一次
            found = _search_files_in_folder("", folder_id, kw)
        cache.update(found)
        queried[kw] = time.time()
    return cache


def _pick_upload_name(existing, name, size):
    """按目标文件夹内已有文件决定上传文件名。

    同名且同大小 → 已在微盘里，跳过不传；同名但大小不同 → 文件名加 (2)(3)… 序号，
    不覆盖已有文件。返回 (上传文件名, 是否跳过)。
    """
    if name not in existing:
        return name, False
    try:
        same_size = int(existing.get(name) or -1) == int(size)
    except (TypeError, ValueError):
        same_size = False
    if same_size:
        return name, True
    stem, ext = os.path.splitext(name)
    index = 2
    while "%s(%d)%s" % (stem, index, ext) in existing:
        index += 1
    return "%s(%d)%s" % (stem, index, ext), False


def archive_store(real, name, sheet_name, folder_id, subfolder, space_name=""):
    """定位子文件夹 → 重复检查 → 上传。不做兜底，失败直接抛错。"""
    if not folder_id:
        raise RuntimeError("未指定案件文件夹")
    allowed = (CONFIG.get("archive") or {}).get("subfolders") or ["证据材料", "法律文书"]
    sub = subfolder if subfolder in allowed else "法律文书"
    size = int(os.path.getsize(real))
    # 优先用定位时命中的实际空间（案件可能跨空间命中），避免子文件夹检索用错空间
    space = space_name or archive_space(sheet_name)
    folder, actual = _ensure_subfolder(space, folder_id, sub)
    existing = _folder_existing_files(space, folder, name)
    upload_name, skip = _pick_upload_name(existing, name, size)
    if skip:
        return {"ok": True, "skipped": True, "subfolder": actual or sub, "category": sub,
                "file_name": name, "file_id": "", "renamed": False}
    r = run_cli({"file_path": real, "file_name": upload_name, "folder_id": folder}, "disk files upload")
    f = r.get("file") or {}
    if not f.get("id"):
        raise RuntimeError("微盘上传失败：%s" % json.dumps(r, ensure_ascii=False)[:300])
    _FOLDER_FILES_CACHE.setdefault((str(space), str(folder)), {})[upload_name] = size
    return {"ok": True, "skipped": False, "subfolder": actual or sub, "category": sub,
            "file_name": f.get("file_name") or upload_name, "file_id": f.get("id"),
            "renamed": upload_name != name}


_FALLBACK_SEP = "\u241f"


def _fallback_key(client, debtor, subfolder, name):
    """同一客户、债务人、子文件夹、文件名的兜底副本共用一个标识。"""
    return _FALLBACK_SEP.join([str(client or ""), str(debtor or ""),
                               str(subfolder or ""), str(name or "")])


def _fallback_book(action, key, path=""):
    """维护 state.json 里的「待归档副本」登记（key → 本地副本路径）。"""
    with _STATE_LOCK:
        st = _load_state_unlocked()
        book = st.setdefault("archive_fallback", {})
        if not isinstance(book, dict):
            book = {}
            st["archive_fallback"] = book
        if action == "set":
            book[key] = path
            result = path
        else:
            result = book.pop(key, "") or ""
        _save_state(st)
        return result


def _fallback_record(key, value):
    """把登记内容（旧版只存路径字符串，新版存 dict）统一成带客户/债务人/文件名的记录。"""
    rec = dict(value) if isinstance(value, dict) else {"path": str(value or "")}
    parts = str(key).split(_FALLBACK_SEP, 3)
    while len(parts) < 4:
        parts.append("")
    rec.setdefault("path", "")
    rec.setdefault("reason", "")
    rec.setdefault("time", 0.0)
    rec.setdefault("last_try", 0.0)
    rec.setdefault("sheet_name", "")
    rec.setdefault("row", "")
    rec.setdefault("source", "")
    rec["client"], rec["debtor"], rec["subfolder"], rec["name"] = parts
    return rec


def _drop_fallback_copy(key):
    """微盘上传成功后，删掉同一份材料此前落在「待归档」的副本。

    不删的话，之后人工整理待归档目录时会再传一份，反而产生重复。
    只删登记过的那一个文件，且必须位于兜底目录内。
    """
    path = _fallback_record(key, _fallback_book("pop", key))["path"]
    real = os.path.abspath(path)
    base = os.path.abspath(fallback_archive_dir()) + os.sep
    if path and real.startswith(base) and os.path.isfile(real):
        try:
            os.remove(real)
            return True
        except OSError:
            pass
    return False


def _fallback_enabled():
    return ((CONFIG.get("archive") or {}).get("fallback") or {}).get("enabled", True) is not False


# ---- 本地待归档：集中查看、重试与清理（进度更新与自动立案共用） ----
# 找不到案件文件夹或上传失败的文件都落在本地「待归档」目录，并登记在 state.json。
# 这里把它们汇成一份清单：可以逐份或一键重试；重试成功即删除本地副本并撤销登记。
_PENDING_RUN = {"running": False, "last_run": 0.0, "last_msg": "", "next_run": 0.0}
_PENDING_RUN_LOCK = threading.Lock()
_PENDING_SCHED = {"started": False}


def pending_retry_config():
    """待归档重试配置：auto_retry=后台定时自动重试；retry_minutes=间隔；warn_days=超期提醒天数。"""
    cfg = (CONFIG.get("archive") or {}).get("pending") or {}

    def _int(name, default, low, high):
        try:
            value = int(cfg.get(name, default))
        except (TypeError, ValueError):
            value = default
        return max(low, min(high, value))

    return {"auto_retry": cfg.get("auto_retry", True) is not False,
            "retry_minutes": _int("retry_minutes", 60, 5, 1440),
            "warn_days": _int("warn_days", 7, 1, 3650)}


def _fallback_subfolders():
    return (CONFIG.get("archive") or {}).get("subfolders") or ["证据材料", "法律文书"]


def pending_archive_list():
    """列出本地「待归档」里的全部副本；顺带撤销「文件已不在磁盘」的失效登记。"""
    base_dir = os.path.abspath(fallback_archive_dir())
    base = base_dir + os.sep
    warn_days = pending_retry_config()["warn_days"]
    now = time.time()
    with _STATE_LOCK:
        st = _load_state_unlocked()
        book = st.get("archive_fallback")
        book = book if isinstance(book, dict) else {}
        snapshot = dict(book)
        changed = False
        for key, value in list(snapshot.items()):
            path = _fallback_record(key, value)["path"]
            if path and not os.path.isfile(os.path.abspath(path)):
                # 清理①：登记的副本已不在磁盘（人工处理过）→ 撤销登记，清单不再显示
                book.pop(key, None)
                snapshot.pop(key, None)
                changed = True
        if changed:
            _save_state(st)

    def _item(key, real, saved, reason, source, sheet_name, row, client, debtor,
              subfolder, name, orphan):
        isfile = os.path.isfile(real)
        try:
            size = os.path.getsize(real) if isfile else 0
        except OSError:
            size = 0
        return {"key": key, "name": name, "subfolder": subfolder, "client": client,
                "debtor": debtor, "path": real, "exists": isfile, "size": size,
                "time": saved, "reason": reason, "source": source,
                "sheet_name": sheet_name, "row": row, "orphan": orphan,
                "overdue": bool(isfile and saved and now - saved > warn_days * 86400)}

    items, registered = [], set()
    for key, value in snapshot.items():
        rec = _fallback_record(key, value)
        real = os.path.abspath(rec["path"])
        registered.add(os.path.normcase(real))
        saved = rec["time"] if isinstance(rec["time"], (int, float)) and rec["time"] > 0 else 0
        if not saved:
            try:
                saved = os.path.getmtime(real)
            except OSError:
                saved = 0
        items.append(_item(key, real, saved, rec["reason"], rec["source"],
                           rec["sheet_name"] or "主表", rec["row"], rec["client"],
                           rec["debtor"], rec["subfolder"], rec["name"], False))
    # 清理②：目录里有、但没有登记的文件（手工放进来的，或旧版本留下的）也一并列出，
    # 文件所在的「客户-债务人」目录名作为定位案件文件夹的线索。
    if os.path.isdir(base_dir):
        for root, _dirs, files in os.walk(base_dir):
            for fname in files:
                real = os.path.abspath(os.path.join(root, fname))
                if fname.startswith("~$") or os.path.normcase(real) in registered:
                    continue
                parts = os.path.relpath(real, base_dir).split(os.sep)
                if len(parts) < 2:
                    continue   # 直接放在待归档根目录的文件没有案件线索，不处理
                try:
                    saved = os.path.getmtime(real)
                except OSError:
                    saved = 0
                items.append(_item("orphan" + _FALLBACK_SEP + os.path.relpath(real, base_dir),
                                   real, saved, "未登记的副本（手工放入或旧版本遗留）", "",
                                   "主表", "", "", parts[1] if len(parts) >= 3 else parts[0],
                                   parts[-2] if len(parts) >= 4
                                   and parts[-2] in _fallback_subfolders() else "",
                                   fname, True))
    items.sort(key=lambda x: (x["time"] or 0))
    return items


def pending_archive_summary():
    """底部状态栏与「待归档」清单共用的一份快照（不含上传操作）。"""
    items = pending_archive_list()
    cfg = pending_retry_config()
    return {"ok": True, "count": len(items), "items": items,
            "overdue": len([x for x in items if x["overdue"]]),
            "dir": fallback_archive_dir(), "enabled": _fallback_enabled(),
            "auto_retry": cfg["auto_retry"], "retry_minutes": cfg["retry_minutes"],
            "warn_days": cfg["warn_days"],
            "running": bool(_PENDING_RUN["running"]),
            "last_run": _PENDING_RUN["last_run"], "last_msg": _PENDING_RUN["last_msg"],
            "next_run": _PENDING_RUN["next_run"]}


def _pending_name_pairs(item):
    """定位案件文件夹时依次尝试的（子表, 客户, 债务人）组合。"""
    sheet_name = item.get("sheet_name") or "主表"
    if not item.get("orphan"):
        return [(sheet_name, item.get("client") or "", item.get("debtor") or "")]
    case_dir = str(item.get("debtor") or "")
    pairs = []
    for i, ch in enumerate(case_dir):
        if ch == "-":
            pairs.append((sheet_name, case_dir[:i].strip(), case_dir[i + 1:].strip()))
    pairs.append((sheet_name, "", case_dir))
    return [(s, c, d) for s, c, d in pairs if d]


def _pending_set_reason(key, reason):
    """重试仍失败时，把最新原因与时间写回登记（不改变副本位置）。"""
    if str(key).startswith("orphan" + _FALLBACK_SEP):
        return   # 未登记的副本没有登记可写
    with _STATE_LOCK:
        st = _load_state_unlocked()
        book = st.get("archive_fallback")
        if not isinstance(book, dict) or key not in book:
            return
        rec = _fallback_record(key, book[key])
        # 只记「最后尝试」，不改首次落入时间：超期提醒按首次时间算，
        # 否则每次自动重试都把时间刷新，文件永远不算超期。
        rec["last_try"] = time.time()
        rec["reason"] = reason
        book[key] = {k: rec[k] for k in ("path", "reason", "time", "last_try",
                                         "sheet_name", "row", "source") if k in rec}
        _save_state(st)


def _pending_retry_one(item, chosen, locate_cache):
    """重试一份待归档副本：定位案件文件夹 → 查重 → 上传 → 删除本地副本。

    返回的 status：done=已上传；skipped=微盘已有同名同大小文件；nofolder=仍未找到
    案件文件夹；choose=找到多个案件文件夹待人工选择；fail=上传失败（error 为原因）。
    """
    out = {"key": item["key"], "name": item["name"], "subfolder": item["subfolder"],
           "client": item["client"], "debtor": item["debtor"], "status": "fail",
           "error": "", "candidates": [], "file_name": ""}
    real = os.path.abspath(item["path"])
    base = os.path.abspath(fallback_archive_dir()) + os.sep
    if not real.startswith(base) or not os.path.isfile(real):
        out["error"] = "本地副本已不在待归档目录内"
        return out
    allowed = _fallback_subfolders()
    sub = item["subfolder"] if item["subfolder"] in allowed else "法律文书"
    folder_id = str((chosen or {}).get("folder_id") or "")
    space = str((chosen or {}).get("space_name") or "")
    sheet_name = item.get("sheet_name") or "主表"
    if not folder_id:
        located = None
        used = sheet_name
        for sheet_name, client, debtor in _pending_name_pairs(item):
            cache_key = (sheet_name, client, debtor)
            if cache_key not in locate_cache:
                locate_cache[cache_key] = locate_case_folder(sheet_name, client, debtor, force=True)
            located = locate_cache[cache_key]
            used = sheet_name
            if not located.get("ok") or not located.get("need_folder"):
                break
        sheet_name = used
        cands = (located or {}).get("candidates") or []
        if not located or located.get("ok") is False:
            out["error"] = (located or {}).get("error") or "微盘检索失败"
            return out
        if located.get("need_folder"):
            out["status"] = "nofolder"
            out["error"] = "仍未找到「%s」对应的案件文件夹" % (item.get("debtor") or "")
            _pending_set_reason(item["key"], out["error"])
            return out
        if len(cands) > 1:
            out["status"] = "choose"
            out["error"] = "找到 %d 个可能的案件文件夹，请选择一个" % len(cands)
            out["candidates"] = cands
            _pending_set_reason(item["key"], out["error"])
            return out
        folder_id, space = str(cands[0].get("id") or ""), str(cands[0].get("space_name") or "")
    try:
        r = archive_store(real, item["name"], sheet_name, folder_id, sub, space)
    except Exception as e:
        error = str(e)[:300]
        _log_error("待归档重试上传失败", e)
        out["error"] = error
        _pending_set_reason(item["key"], "上传失败：%s" % error[:160])
        return out
    # 上传成功（或微盘里已有同一份）：删除本地副本并撤销登记，待归档清单随之清空
    if not _drop_fallback_copy(item["key"]) and real.startswith(base) and os.path.isfile(real):
        try:
            os.remove(real)   # 未登记的副本：没有登记可撤销，直接删除文件
        except OSError:
            pass
    out["status"] = "skipped" if r.get("skipped") else "done"
    out["file_name"] = r.get("file_name") or item["name"]
    out["subfolder"] = r.get("subfolder") or sub
    audit_write(sheet_name, item.get("row") or "", "archive", "OK",
                "%s|%s|%s/%s%s" % (item.get("client") or "", item.get("debtor") or "",
                                   r.get("subfolder") or sub, out["file_name"],
                                   "（已存在，跳过）" if r.get("skipped") else "（待归档重试）"))
    return out


def _cleanup_fallback_dirs():
    """清理③：删除待归档目录下的空文件夹（只删空目录，不会动任何文件）。"""
    base_dir = os.path.abspath(fallback_archive_dir())
    if not os.path.isdir(base_dir):
        return
    # os.walk 的 dirs 是遍历开始时的快照，删掉子目录后父目录那一轮仍显得「非空」，
    # 所以多轮自底向上删，直到没有可删的为止（最多 10 轮，防止异常目录结构死循环）。
    for _ in range(10):
        removed = 0
        for root, dirs, files in os.walk(base_dir, topdown=False):
            if root == base_dir or files:
                continue
            try:
                if not os.listdir(root):
                    os.rmdir(root)
                    removed += 1
            except OSError:
                pass
        if not removed:
            break


def pending_archive_retry(req=None, auto=False):
    """集中重试本地待归档：逐份定位案件文件夹并上传，成功后清理本地副本。

    Args:
        req: 可含 keys（只重试这些副本）、key + folder_id + space_name（为某一份
            指定案件文件夹）；都不传表示全部重试。
        auto: True 表示后台定时触发（不写逐份日志，只记成功归档的结果）。

    Returns:
        dict: ok、count、results（逐份结果）及 remaining（仍未归档的份数）。
    """
    req = req if isinstance(req, dict) else {}
    with _PENDING_RUN_LOCK:
        if _PENDING_RUN["running"]:
            return {"ok": False, "busy": True, "error": "已有待归档重试在进行中，请稍候"}
        _PENDING_RUN["running"] = True
    try:
        items = pending_archive_list()
        keys = [str(x) for x in (req.get("keys") or []) if x]
        pick_key = str(req.get("key") or "")
        if isinstance(req.get("keys"), list) and keys:
            wanted = set(keys)
            items = [item for item in items if item["key"] in wanted]
        elif pick_key:
            # 只带 key（选定案件文件夹后重试单份）时，不能把整份清单都重试一遍
            items = [item for item in items if item["key"] == pick_key]
        locate_cache = {}
        results = []
        for item in items:
            chosen = req if (pick_key and item["key"] == pick_key) else None
            results.append(_pending_retry_one(item, chosen, locate_cache))
        _cleanup_fallback_dirs()
        remaining = len(pending_archive_list())
        done = len([r for r in results if r["status"] in ("done", "skipped")])
        msg = "重试 %d 份：已归档 %d 份，仍未归档 %d 份" % (len(results), done, len(results) - done)
        with _PENDING_RUN_LOCK:
            _PENDING_RUN["last_run"] = time.time()
            _PENDING_RUN["last_msg"] = msg
        return {"ok": True, "count": len(results), "results": results,
                "resolved": done, "remaining": remaining, "message": msg}
    finally:
        with _PENDING_RUN_LOCK:
            _PENDING_RUN["running"] = False


def _pending_archive_scheduler():
    """后台定时重试线程：启动 90 秒后先试一次，之后按配置的间隔重试。"""
    time.sleep(90)
    while True:
        cfg = pending_retry_config()
        try:
            if cfg["auto_retry"] and _fallback_enabled() and archive_check().get("ok"):
                pending_archive_retry({}, auto=True)
            _PENDING_RUN["next_run"] = time.time() + cfg["retry_minutes"] * 60
        except Exception as e:
            _log_error("待归档定时重试", e)
        time.sleep(cfg["retry_minutes"] * 60)


def _start_pending_scheduler():
    """服务启动后拉起待归档定时重试线程（同日报线程，避免导入模块即起线程）。"""
    if _PENDING_SCHED.get("started"):
        return
    _PENDING_SCHED["started"] = True
    threading.Thread(target=_pending_archive_scheduler, daemon=True,
                     name="pending-archive-scheduler").start()


# ---- 后台归档队列 ----
# 用户在归档清单上点「归档到微盘」后，任务进入队列并立即返回，上传在后台逐份进行；
# 用户可以接着录入下一单，进度与结果在底部状态栏的「归档队列」里查看。
# 多个任务排队串行执行：微盘命令行工具一次只适合跑一个，同时开多个容易互相打断。
_ARCHIVE_JOBS = {"seq": 0, "list": []}
_ARCHIVE_JOBS_LOCK = threading.RLock()
_ARCHIVE_QUEUE = queue.Queue()
_ARCHIVE_WORKER = {"thread": None}
_ARCHIVE_JOBS_KEEP = 50      # 只保留最近 50 条归档记录


def _archive_job_public(job):
    """对外返回的归档任务信息（不含归档请求参数）。"""
    return copy.deepcopy({k: v for k, v in job.items() if k != "req"})


def _archive_jobs_save():
    with _ARCHIVE_JOBS_LOCK:
        snapshot = [_archive_job_public(j) for j in _ARCHIVE_JOBS["list"]]
    with _STATE_LOCK:
        st = _load_state_unlocked()
        st["archive_jobs"] = snapshot
        _save_state(st)


def _archive_job_update(job, **fields):
    with _ARCHIVE_JOBS_LOCK:
        job.update(fields)
        snapshot = [_archive_job_public(j) for j in _ARCHIVE_JOBS["list"]]
    with _STATE_LOCK:
        st = _load_state_unlocked()
        st["archive_jobs"] = snapshot
        _save_state(st)


def archive_enqueue(req):
    """把一份归档请求放入后台队列，立即返回任务信息（不等待上传）。"""
    req = dict(req if isinstance(req, dict) else {})
    client, debtor, alias = _filing_archive_case(req)
    try:
        # 入队时就算出份数（只扫本地目录，不访问微盘），状态栏立刻显示「0 / N 份」，
        # 否则要等到第一份传完才知道总数，进度会一直显示 0 / 0
        items = _filing_archive_items(req, alias)
        only = [str(x) for x in (req.get("only") or []) if x]
        if isinstance(req.get("only"), list) and only:
            items = [item for item in items if item["name"] in set(only)]   # 与执行时同口径
        total = len(items)
    except Exception as e:
        _log_error("归档入队统计份数", e)
        total = 0
    with _ARCHIVE_JOBS_LOCK:
        _ARCHIVE_JOBS["seq"] += 1
        job = {
            "id": "aj%s%03d" % (time.strftime("%Y%m%d%H%M%S"), _ARCHIVE_JOBS["seq"] % 1000),
            "title": "-".join([x for x in (client, debtor) if x]) or alias or "未命名案件",
            "state": "queued", "total": total, "done": 0,
            "created_at": time.time(), "finished_at": 0.0, "error": "", "result": None,
            "req": req,
        }
        _ARCHIVE_JOBS["list"] = (_ARCHIVE_JOBS["list"] + [job])[-_ARCHIVE_JOBS_KEEP:]
    _archive_jobs_save()
    _start_archive_worker()
    _ARCHIVE_QUEUE.put(job["id"])
    return {"ok": True, "job": _archive_job_public(job)}


def archive_jobs():
    """最近的归档任务及其中仍在排队 / 进行中的份数（底部状态栏与「归档队列」窗口共用）。"""
    with _ARCHIVE_JOBS_LOCK:
        jobs = [_archive_job_public(j) for j in _ARCHIVE_JOBS["list"]]
    return {"ok": True, "jobs": jobs,
            "active": len([j for j in jobs if j.get("state") in ("queued", "running")])}


def _archive_worker():
    while True:
        job_id = _ARCHIVE_QUEUE.get()
        try:
            with _ARCHIVE_JOBS_LOCK:
                job = next((j for j in _ARCHIVE_JOBS["list"] if j["id"] == job_id), None)
            if job is None:
                continue
            _archive_job_update(job, state="running")
            try:
                r = filing_archive_run(job["req"], on_item=lambda i, n, _res:
                                       _archive_job_update(job, total=n, done=i))
                if r.get("ok") is False:
                    _archive_job_update(job, state="error", error=r.get("error") or "归档失败",
                                         finished_at=time.time())
                else:
                    _archive_job_update(job, state="done", result=r,
                                        total=len(r.get("results") or []),
                                        done=len(r.get("results") or []), finished_at=time.time())
            except Exception as e:
                _log_error("后台归档任务", e)
                _archive_job_update(job, state="error", error=str(e)[:300], finished_at=time.time())
        except Exception as e:
            _log_error("后台归档队列", e)
        finally:
            _ARCHIVE_QUEUE.task_done()


def _start_archive_worker():
    with _ARCHIVE_JOBS_LOCK:
        thread = _ARCHIVE_WORKER["thread"]
        if thread is not None and thread.is_alive():
            return
        _ARCHIVE_WORKER["thread"] = threading.Thread(target=_archive_worker, daemon=True,
                                                     name="archive-worker")
        _ARCHIVE_WORKER["thread"].start()


def _load_archive_jobs():
    """启动时读回上次运行留下的归档记录；没做完的任务标记为已中断。

    中断的任务不会自动重传：材料目录可能已被用户改动，由用户在归档清单上重新归档。
    """
    with _STATE_LOCK:
        saved = _load_state_unlocked().get("archive_jobs")
    jobs, interrupted = [], 0
    for item in (saved if isinstance(saved, list) else []):
        if not isinstance(item, dict) or not item.get("id"):
            continue
        item = dict(item)
        item["req"] = {}
        if item.get("state") in ("queued", "running"):
            item["state"] = "interrupted"
            item["error"] = "程序重启，本次归档中断；文件仍在材料目录，可重新归档"
            interrupted += 1
        jobs.append(item)
    with _ARCHIVE_JOBS_LOCK:
        _ARCHIVE_JOBS["list"] = jobs[-_ARCHIVE_JOBS_KEEP:]
    if interrupted:
        _archive_jobs_save()


def archive_one(real, name, sheet_name, folder_id, subfolder, space_name="",
                client="", debtor="", source_path="", row="", source=""):
    """单份材料的统一归档（进度更新与自动立案共用）。

    找到案件文件夹：重复检查 → 上传；上传失败，或根本没有案件文件夹：存入本地
    「待归档」目录（结构同微盘案件夹），之后可重试。返回值里 ``fallback`` 为真
    表示落了本地，``archive_error`` 是当时上传失败的原因。
    """
    allowed = (CONFIG.get("archive") or {}).get("subfolders") or ["证据材料", "法律文书"]
    sub = subfolder if subfolder in allowed else "法律文书"
    key = _fallback_key(client, debtor, sub, name)
    error = ""
    if folder_id:
        try:
            r = archive_store(real, name, sheet_name, folder_id, sub, space_name)
        except Exception as e:
            error = str(e)[:300]
            _log_error("微盘上传失败转本地兜底", e)
        else:
            _drop_fallback_copy(key)
            return r
    if not _fallback_enabled():
        return {"ok": False, "error": error or "未找到案件文件夹",
                "need_folder": not folder_id}
    reason = ("上传失败：%s" % error[:160]) if error else "未找到案件文件夹"
    r = _save_fallback_file(real, name, client, debtor, sub, reason, source_path,
                            sheet_name, row, source)
    if error:
        r["archive_error"] = error
    return r

_ARCHIVE_CHECK = {"ts": 0.0, "val": None}

# ==================== 表格保护范围（仅提示，不拦截写入） ====================
_PROTECT_CACHE = {}
_PROTECT_TTL = 300

def protected_ranges(sheet):
    """查询子表保护范围（A1 表示），失败时返回空列表，不影响写入。"""
    key = str(sheet or "")
    hit = _PROTECT_CACHE.get(key)
    if hit and time.time() - hit[0] < _PROTECT_TTL:
        return hit[1]
    ranges = []
    try:
        r = run_cli({"docid": CONFIG.get("docid", ""), "sheet": key},
                    "sheet protects list")
        ranges = [x.get("range", "") for x in (r.get("protect_ranges") or [])
                  if x.get("range")]
    except Exception:
        ranges = []
    _PROTECT_CACHE[key] = (time.time(), ranges)
    return ranges

def _col_num(letters):
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n

def is_addr_protected(addr, ranges):
    """判断 A1 地址是否落在任一保护范围内（支持整列 2147483648）。"""
    m = re.match(r"^([A-Z]+)(\d+)$", str(addr or "").upper())
    if not m:
        return False
    col, row = _col_num(m.group(1)), int(m.group(2))
    for rng in ranges:
        rm = re.match(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$", rng.upper())
        if not rm:
            continue
        c1, r1 = _col_num(rm.group(1)), int(rm.group(2))
        c2, r2 = _col_num(rm.group(3)), int(rm.group(4))
        if c1 <= col <= c2 and r1 <= row <= r2:
            return True
    return False

def archive_check(force=False):
    """检测微盘是否可用：配置的空间是否都能检索到（60 秒缓存）。"""
    if not force and _ARCHIVE_CHECK["val"] is not None and time.time() - _ARCHIVE_CHECK["ts"] < 60:
        return _ARCHIVE_CHECK["val"]
    cfg = CONFIG.get("archive") or {}
    if cfg.get("enabled") is False:
        val = {"ok": False, "detail": "未启用"}
        _ARCHIVE_CHECK.update({"ts": time.time(), "val": val})
        return val
    spaces = {k: v for k, v in (cfg.get("spaces") or {}).items() if v}
    if not spaces:
        val = {"ok": False, "detail": "未配置空间"}
        _ARCHIVE_CHECK.update({"ts": time.time(), "val": val})
        return val
    found, missing = {}, []
    try:
        for sheet, name in spaces.items():
            r = run_cli({"keywords": [name], "search_type": "space", "limit": 10},
                        "disk files search")
            names = [f.get("file_name") for f in (r.get("files") or [])
                     if f.get("type") == "space"]
            found[sheet] = name if name in names else ""
            if not found[sheet]:
                missing.append(name)
        ok = not missing
        val = {"ok": ok, "spaces": found,
               "detail": "可用" if ok else "空间不可见：" + "、".join(missing)}
    except Exception as e:
        val = {"ok": False, "detail": str(e)[:200]}
    _ARCHIVE_CHECK.update({"ts": time.time(), "val": val})
    return val

def find_col_in(hmap, keywords):
    """在给定表头映射里按关键字定位列字母。"""
    for letter, title in (hmap or {}).items():
        for kw in keywords:
            if kw in title:
                return letter
    return None

def find_col(sheet, keywords):
    return find_col_in(get_header_map(sheet), keywords)

TARGET_COLS = {
    "client":      ["客户名称"],
    "debtor":      ["债务人名称"],
    "amount":      ["欠款金额", "债权金额", "欠款总额", "标的额", "欠款"],
    "case_no":     ["案号"],
    "court":       ["立案法院"],
    "mail_date":   ["材料邮寄时间"],
    "tracking_no": ["邮寄单号"],
    "hearing":     ["开庭时间"],
    "judgment":    ["判决/调解日", "判决日期", "裁判日期", "判决日"],
    "effective":   ["判决书生效时间", "判决生效日", "判决生效时间", "生效时间", "生效日期"],
    "fee_date":    ["缴纳诉讼费"],
    "filing_date": ["立案提交日期", "线上立案时间"],
    "filing_pass_date": ["立案通过时间", "通过时间"],
}

# 业务行核对展示用中文名（金额等只展示、不可写字段也在这里给出名称）
TARGET_COL_LABELS = {
    "client": "客户名称", "debtor": "债务人（被告人）", "amount": "债权金额",
    "case_no": "案号", "court": "立案法院", "mail_date": "邮寄时间",
    "tracking_no": "快递单号", "hearing": "开庭时间", "effective": "判决生效时间",
    "judgment": "判决/调解日",
    "fee_date": "缴纳诉讼费时间", "filing_date": "立案时间", "filing_pass_date": "立案通过时间",
}

# 设置页可配置映射的标准字段（与前端 WRITABLE_FIELDS 保持一致）
MAPPING_FIELDS = ["tracking_no", "mail_date", "hearing_date", "judgment_date",
                  "effective_date", "fee_date", "filing_date", "filing_pass_date", "court",
                  "filing_progress"]

def validate_mappings(mappings):
    """检查列映射里是否有多个字段对应同一子表的同一列（仅用于提示，不拦截保存）。

    返回提示文字；空串表示没有共用列。表头里的责任人备注（----小乐）不参与比较。
    """
    if not isinstance(mappings, dict):
        return "列映射格式不正确"
    for sheet, mp in mappings.items():
        if not isinstance(mp, dict):
            return "《%s》的列映射格式不正确" % sheet
        seen = {}
        for field, header in mp.items():
            title = _clean_header_basic(header)
            if not title:
                continue
            if title in seen:
                return "《%s》中「%s」与「%s」都对应同一列「%s」，写入时排在后面的字段会覆盖前面的值" % (
                    sheet, STD_FIELD_LABELS.get(seen[title], seen[title]),
                    STD_FIELD_LABELS.get(field, field), title)
            seen[title] = field
    return ""

# 关键字预填：只作“建议值”，必须由用户在设置页核对并保存后才会生效
PREFILL_KEYWORDS = {
    "tracking_no": ["邮寄单号", "快递单号", "运单号"],
    "mail_date": ["材料邮寄时间", "邮寄时间", "寄出时间"],
    "hearing_date": ["开庭时间", "开庭日期"],
    "judgment_date": ["判决日期", "裁判日期", "判决日"],
    "effective_date": ["生效时间", "生效日期"],
    "fee_date": ["缴纳诉讼费", "诉讼费", "缴费时间"],
    "filing_date": ["立案提交日期", "立案时间"],
    "filing_pass_date": ["立案通过时间", "通过时间"],
    "court": ["立案法院", "受理法院"],
    "filing_progress": ["立案进度"],
}


def clean_header(title: object) -> str:
    """去掉表头里的责任人备注，例如“材料邮寄时间----小乐” → “材料邮寄时间”。"""
    return re.split(r"-{2,}", str(title or ""))[0].strip()


def resolve_write_column(sheet, header, hmap=None):
    """按配置的表头定位写入列，并在写入前复核列标题。

    缓存过期或表头被改动时强制刷新一次；仍找不到则返回 (None, 目标表头)，
    由调用方拒绝写入，避免把数据写到相邻列。
    """
    want = clean_header(header) or str(header or "").strip()

    def _pick(hm):
        # 先精确匹配；没有精确命中时才允许包含匹配，且必须唯一命中，
        # 避免「开庭时间」误中「计划开庭时间」这类排在前面的相似列
        exact = [l for l, t in (hm or {}).items() if want and clean_header(t) == want]
        if len(exact) == 1:
            return exact[0]
        if exact:
            return None
        hits = [l for l, t in (hm or {}).items() if want and want in clean_header(t)]
        return hits[0] if len(hits) == 1 else None

    letter = _pick(hmap if hmap is not None else get_header_map(sheet))
    if letter:
        return letter, ""
    letter = _pick(get_header_map(sheet, force=True))
    if letter:
        return letter, ""
    return None, want


def header_columns(sheet: str) -> list:
    """返回子表真实表头清单（按列顺序），供设置页下拉与预填使用。"""
    hmap = get_header_map(sheet)
    return [{"letter": letter, "title": hmap[letter],
             "clean": clean_header(hmap[letter]) or hmap[letter]}
            for letter in sorted(hmap, key=col_index)]


def suggest_mapping(sheet: str) -> dict:
    """按关键字给出列映射建议值；仅为建议，不作为写入依据。"""
    columns = header_columns(sheet)
    out = {}
    for field in MAPPING_FIELDS:
        kws = PREFILL_KEYWORDS.get(field, [])
        exact = [c for c in columns if any(c["clean"] == kw for kw in kws)]
        if len(exact) == 1:
            hit = exact[0]
        elif exact:
            continue  # 同名多列，交给用户自己选
        else:
            hits = [c for c in columns if any(kw in c["clean"] for kw in kws)]
            hit = hits[0] if len(hits) == 1 else None
        if hit:
            out[field] = {"letter": hit["letter"], "title": hit["clean"]}
    return out


_SHEET_NAME_CACHE = {}


def resolve_sheet_name(sheet_id: str, hint: str = "") -> str:
    """把 sheet_id 解析为子表名，用于查 mappings；失败返回空串。"""
    if hint:
        return hint
    if _storage_mode() == "crm":
        return _sheet_name_by_id(sheet_id)
    if sheet_id in _SHEET_NAME_CACHE:
        return _SHEET_NAME_CACHE[sheet_id]
    try:
        for s in workbook_get():
            _SHEET_NAME_CACHE[s["sheet_id"]] = s["name"]
    except Exception:
        return ""
    return _SHEET_NAME_CACHE.get(sheet_id, "")


# ---------------- 名称归一化与匹配 ----------------

def norm_name(s):
    if not s:
        return ""
    s = str(s)
    table = str.maketrans("　０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ",
                          " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
    s = s.translate(table)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"（.*?）|\(.*?\)", "", s)
    return s

def core_name(s):
    s = norm_name(s)
    s = re.sub(r"\d{6,}", "", s)
    for suf in ["有限公司", "有限责任公司", "股份有限公司"]:
        s = s.replace(suf, "")
    return s

def search_terms(name):
    s = norm_name(name)
    if not s:
        return []
    terms = [s]
    s2 = re.sub(r"^安徽省?", "", s)
    s2 = re.sub(r"^(合肥|芜湖|蚌埠|淮南|马鞍山|淮北|铜陵|安庆|黄山|滁州|阜阳|宿州|六安|亳州|池州|宣城)市?", "", s2)
    terms.append(s2)
    core = core_name(name)
    terms.append(core)
    core2 = re.sub(r"^安徽省?", "", core)
    core2 = re.sub(r"^(合肥|芜湖|蚌埠|淮南|马鞍山|淮北|铜陵|安庆|黄山|滁州|阜阳|宿州|六安|亳州|池州|宣城)市?", "", core2)
    terms.append(core2)
    for base in (s2, core2):
        for n in (6, 5, 4):
            if len(base) > n:
                terms.append(base[:n])
    seen, out = set(), []
    for t in sorted(terms, key=len, reverse=True):
        if len(t) >= 3 and t not in seen:
            seen.add(t)
            out.append(t)
    return out

ALIASES_PATH = os.path.join(ROOT, "aliases.json")
_alias_cache = None

def _alias_key(s):
    """别名键归一化：去空格（OCR 常在名称里夹空格）。"""
    return re.sub(r"\s+", "", str(s or "").strip())

def aliases_load():
    global _alias_cache
    if _alias_cache is None:
        try:
            with open(ALIASES_PATH, "r", encoding="utf-8") as f:
                lib = json.load(f)
            if not isinstance(lib.get("client"), dict): lib["client"] = {}
            if not isinstance(lib.get("debtor"), dict): lib["debtor"] = {}
        except Exception:
            lib = {"client": {}, "debtor": {}}
        _alias_cache = lib
    return _alias_cache

def aliases_save():
    with open(ALIASES_PATH, "w", encoding="utf-8") as f:
        json.dump(_alias_cache, f, ensure_ascii=False, indent=2)

def alias_lookup(role, raw):
    """识别名 → 表内规范名。太短的键（单字姓）歧义大不进别名库。"""
    return aliases_load().get(role, {}).get(_alias_key(raw), {}).get("target", "")

def learn_alias(role, raw, target):
    """记录一次人工纠正：raw（识别/输入的写法）→ target（表内规范名）。"""
    raw, target = _alias_key(raw), _alias_key(target)
    if role not in ("client", "debtor") or len(raw) < 2 or not target or raw == target:
        return False
    lib = aliases_load()
    entry = lib[role].setdefault(raw, {"target": target, "hits": 0})
    entry["target"] = target
    entry["hits"] += 1
    aliases_save()
    return True

def alias_delete(role, raw):
    lib = aliases_load()
    if role in lib and _alias_key(raw) in lib[role]:
        del lib[role][_alias_key(raw)]
        aliases_save()
        return True
    return False

# ---------------- 名称索引（内存缓存，减少 wecom-cli 往返） ----------------
# 逐词调用 cells find 时，一张图可能要启动几十次 node 进程。
# 这里按子表把客户/债务人/案号列一次性读入内存并做子串匹配，TTL 到期或配置变更时重建。
_NAME_INDEX = {}
_NAME_INDEX_LOCK = threading.Lock()
NAME_INDEX_TTL = 120  # 秒；外部改表最多延迟这么久生效

def _cell_contains(value, term):
    """子串匹配：同时兼容单元格里的普通空格/全角空格。"""
    if not term:
        return False
    raw = str(value or "")
    return term in raw or term in raw.replace(" ", "").replace("\u3000", "")

def _build_name_index(sheet, max_row):
    """读取一个子表中参与定位的列，返回 {cols, data, max_row, ts}。

    有本地快照时直接用快照建索引（毫秒级）；没有快照时才回退线上读取。
    """
    name = _sheet_name_by_id(sheet)
    entry = (_load_sheet_cache().get("sheets") or {}).get(name) if name else None
    if entry and entry.get("rows") and entry.get("headers"):
        hmap = {h["letter"]: h.get("title", "") for h in entry["headers"]}
        cols, data = {}, {}
        for role, kws in (("client", TARGET_COLS["client"]),
                          ("debtor", TARGET_COLS["debtor"]),
                          ("case_no", TARGET_COLS["case_no"])):
            letter = find_col_in(hmap, kws)
            if not letter:
                continue
            cols[role] = letter
            rows = [(int(r), (vals or {}).get(letter, ""))
                    for r, vals in entry["rows"].items() if (vals or {}).get(letter)]
            rows.sort()
            data[role] = rows
        if cols:
            return {"cols": cols, "data": data, "max_row": max_row,
                    "ts": time.time(), "local": True}
    if _storage_mode() == "crm":
        # 数据库模式下本地快照是唯一数据源，没有快照就返回空索引，不回落腾讯文档
        return {"cols": {}, "data": {}, "max_row": max_row,
                "ts": time.time(), "local": True}
    cols, data = {}, {}
    for role, kws in (("client", TARGET_COLS["client"]),
                      ("debtor", TARGET_COLS["debtor"]),
                      ("case_no", TARGET_COLS["case_no"])):
        try:
            letter = find_col(sheet, kws)
        except Exception:
            letter = ""
        if not letter:
            continue
        cols[role] = letter
        try:
            csv_text = cells_get_csv(sheet, "%s3:%s%d" % (letter, letter, max_row))
        except Exception:
            data[role] = []
            continue
        rows = []
        for i, rec in enumerate(_parse_csv_records(csv_text)):
            txt = rec[0].strip() if rec else ""
            if txt:
                rows.append((i + 3, txt))
        data[role] = rows
    return {"cols": cols, "data": data, "max_row": max_row, "ts": time.time()}

def _get_name_index(sheet, max_row, force=False):
    """取子表名称索引；过期、行数变化或 force 时重建。"""
    with _NAME_INDEX_LOCK:
        idx = _NAME_INDEX.get(sheet)
        if (force or idx is None or idx.get("max_row") != max_row
                or time.time() - idx.get("ts", 0) > NAME_INDEX_TTL):
            idx = _build_name_index(sheet, max_row)
            _NAME_INDEX[sheet] = idx
        return idx

def _index_hits(index, role, term):
    if not term:
        return []
    return [(r, v) for r, v in index["data"].get(role, []) if _cell_contains(v, term)]

def _clear_name_index():
    with _NAME_INDEX_LOCK:
        _NAME_INDEX.clear()

def match_rows(fields):
    import difflib
    sheet_infos = _sheet_infos()
    client_key = core_name(fields.get("client_name") or "")
    debtor_key = core_name(fields.get("debtor_name") or "")
    # 别名库：人工纠正过的写法映射（如"森朗-徐"→"森朗五金商行-徐秋华"），
    # 规范名优先检索，精确命中直接给满分——越用越准
    alias_c = alias_lookup("client", fields.get("client_name") or "")
    alias_d = alias_lookup("debtor", fields.get("debtor_name") or "")
    # 行定位主键由用户在设置页确认（match_keys），只对勾选的字段做定位
    mkeys = CONFIG.get("match_keys") or ["client_name", "debtor_name"]
    results = []
    for info in sheet_infos:
        sheet = info["sheet_id"]
        max_row = max(info["max_row"], 3)
        try:
            index = _get_name_index(sheet, max_row)
        except Exception:
            continue
        cols = index.get("cols") or {}
        bcol, dcol = cols.get("client"), cols.get("debtor")
        if not bcol or not dcol:
            continue
        client_hits, debtor_hits, case_hits = {}, {}, {}
        if "client_name" in mkeys and fields.get("client_name"):
            terms_c = ([alias_c] if alias_c else []) + search_terms(fields["client_name"])
            for term in terms_c:
                hits = _index_hits(index, "client", term)
                if hits:
                    for r, v in hits:
                        client_hits[r] = v
                    break
        if "debtor_name" in mkeys and fields.get("debtor_name"):
            terms_d = ([alias_d] if alias_d else []) + search_terms(fields["debtor_name"])
            for term in terms_d:
                hits = _index_hits(index, "debtor", term)
                if hits:
                    for r, v in hits:
                        debtor_hits[r] = v
                    break
        # 案号定位：法院文书类图片往往案号最准，命中直接给高分
        if "case_no" in mkeys and fields.get("case_no") and cols.get("case_no"):
            case_no_norm = _normalize_case_no(fields["case_no"])
            if case_no_norm:
                for r, v in index["data"].get("case_no", []):
                    if case_no_norm in _normalize_case_no(v):
                        case_hits[r] = v
        rownos = set(client_hits) | set(debtor_hits) | set(case_hits)
        # 命中字段之外的列仍要回填整行真实值：材料只识别出客户时也要带出该行债务人，
        # 否则下游定位微盘文件夹会误报“缺少债务人名称”。
        client_row = dict(index["data"].get("client") or [])
        debtor_row = dict(index["data"].get("debtor") or [])
        case_row = dict(index["data"].get("case_no") or [])
        for r in rownos:
            b_hit = client_hits.get(r, "")
            d_hit = debtor_hits.get(r, "")
            b_val = b_hit or client_row.get(r, "")
            d_val = d_hit or debtor_row.get(r, "")
            score_b = difflib.SequenceMatcher(None, client_key, core_name(b_hit)).ratio() if client_key and b_hit else 0
            if alias_c and core_name(b_hit) == core_name(alias_c):
                score_b = 1.0  # 别名库确认的规范名，直接满分
            score_d = 0
            if debtor_key and d_hit:
                d_core = core_name(d_hit)
                if debtor_key == d_core:
                    score_d = 1.0
                elif debtor_key in d_core or d_core in debtor_key:
                    # 包含关系不算完全一致：「王伟」⊂「王伟明」必须低于自动匹配阈值
                    score_d = 0.85
                else:
                    score_d = difflib.SequenceMatcher(None, debtor_key, d_core).ratio()
            if alias_d and d_hit and core_name(d_hit) == core_name(alias_d):
                score_d = 1.0
            if client_key and debtor_key and b_hit and d_hit:
                total = 0.4 * score_b + 0.6 * score_d
            elif b_hit:
                total = score_b * 0.9
            else:
                total = score_d * 0.9
            if r in case_hits:
                total = max(total, 0.95)  # 案号唯一，命中即高置信
            if total < 0.3:
                continue
            results.append({"sheet_id": sheet, "sheet_name": info["name"], "row": r,
                            "client": b_val, "debtor": d_val,
                            "case_no": case_hits.get(r, "") or case_row.get(r, ""),
                            "score": round(total, 3)})
    results.sort(key=lambda x: -x["score"])
    seen, dedup = set(), []
    for r in results:
        k = (r["sheet_id"], r["row"])
        if k not in seen:
            seen.add(k)
            dedup.append(r)
    top = dedup[:5]
    for r in top:
        r["current"] = row_snapshot(r["sheet_id"], r["row"], local=True)
    return top

def filing_ledger_suggest(case: dict, court: str = "",
                         filed_on: str = "") -> dict:
    """立案成功后计算台账回填建议：候选行 + 待写单元格现值。

    匹配引擎与写入通道完全复用进度更新的既有实现（``match_rows`` 与
    ``/api/write``），这里只负责「给出候选行和每个待写单元格的当前值」，
    实际写入仍由用户在界面上确认后走 ``/api/write``，不在这里直接改表。

    Args:
        case: 案件信息字典（与 CaseInfo 结构一致）。
        court: 立案法院；缺省取 ``case["court_name"]``。
        filed_on: 立案提交日期；缺省取今天，由立案任务结束时固定传入，
            避免隔天查看时把提交日期算成当天。

    Returns:
        dict: 含 candidates（候选行及 cells 现值）、updates（建议写入字段）、
        skip（是否已回填无需重复写）与 message（提示文案）。
    """
    case = case if isinstance(case, dict) else {}
    parties = case.get("parties") or []
    plaintiffs = [str(p.get("name") or "").strip() for p in parties
                  if isinstance(p, dict) and p.get("role") == "原告"]
    defendants = [str(p.get("name") or "").strip() for p in parties
                  if isinstance(p, dict) and p.get("role") == "被告"]
    plaintiff = next((x for x in plaintiffs if x), "")
    defendant = next((x for x in defendants if x), "")
    defendant_count = len([x for x in defendants if x])
    court_name = (court or str(case.get("court_name") or "")).strip()
    # 写入格式铁律：立案提交日期统一 2026.12.13，法院全称统一带「人民法院」
    filed_value = normalize_date(filed_on or _today())
    court_value = normalize_court(court_name) if court_name else ""
    # 「立案进度」只在配置的子表上写固定文字（待完结表没有「提交立案」这个阶段，不写）
    ledger_cfg = CONFIG.get("filing_ledger") or {}
    progress_sheets = set(ledger_cfg.get("progress_sheets") or [])
    progress_text = str(ledger_cfg.get("progress_text") or "").strip()
    base_updates = [
        {"field": "filing_date", "value": filed_value},
        {"field": "court", "value": court_value},
    ]
    payload = {"ok": True, "client_name": plaintiff, "debtor_name": defendant,
               "court": court_name, "filed_on": filed_value, "updates": base_updates,
               "candidates": [], "skip": False, "message": ""}
    if not plaintiff or not defendant:
        payload["message"] = "案件信息缺少原告或被告名称，无法匹配台账行"
        return payload
    if defendant_count > 1:
        payload["message"] = ("存在 %d 名被告，按第一位被告「%s」匹配，请核对目标行"
                              % (defendant_count, defendant))
    try:
        rows = match_rows({"client_name": plaintiff, "debtor_name": defendant})
    except Exception as error:  # 台账快照/远程读取失败不应影响立案结果展示
        payload["message"] = "台账匹配失败：%s" % error
        return payload
    candidates = []
    for row in rows:
        sheet_id = row.get("sheet_id") or ""
        sheet_name = row.get("sheet_name") or _sheet_name_by_id(sheet_id)
        mapping = (CONFIG.get("mappings") or {}).get(sheet_name) or {}
        try:
            hmap = get_header_map(sheet_id)
        except Exception:  # 表头读取失败时降级为「找不到列」，由前端提示去设置页核对
            hmap = {}
        current_vals = _local_row_values(sheet_name, row.get("row"))
        updates = list(base_updates)
        if sheet_name in progress_sheets and progress_text:
            updates.append({"field": "filing_progress", "value": progress_text})
        # 列权限：未开放的列标成不可写，其余字段照常回填（不因一列未开放而整行拒写）
        try:
            allowed = permission_allowed_fields(sheet_name, hmap)
        except Exception:
            allowed = None
        cells = []
        for upd in updates:
            field = str(upd["field"])
            value = str(upd["value"] or "")
            cell = {
                "field": field, "value": value,
                "label": "立案提交日期" if field == "filing_date"
                else STD_FIELD_LABELS.get(field, field),
                "header": mapping.get(field, ""), "auto": True,
                "letter": "", "current": "", "state": "error", "error": "",
            }
            if allowed is not None and field not in allowed:
                cell["error"] = "《%s》未开放写入「%s」（可在「设置 → 权限设置」勾选该列）" % (
                    sheet_name, cell["label"])
            elif not cell["header"]:
                cell["error"] = "《%s》未配置「%s」对应的列" % (sheet_name, cell["label"])
            elif not value:
                cell["error"] = "「%s」没有可写入的内容" % cell["label"]
            else:
                letter, want = resolve_write_column(sheet_id, cell["header"], hmap=hmap)
                if not letter:
                    cell["error"] = "《%s》表头中找不到列「%s」" % (
                        sheet_name, want or cell["header"])
                else:
                    current = str(current_vals.get(letter, "") or "").strip()
                    cell["letter"] = letter
                    cell["current"] = current
                    if not current:
                        cell["state"] = "empty"
                    elif values_equal(field, value, current):
                        cell["state"] = "same"
                    else:
                        cell["state"] = "diff"
            cells.append(cell)
        filing_cell = next(
            (c for c in cells if c["field"] == "filing_date"), None)
        candidates.append({
            **row,
            "cells": cells,
            "already": bool(filing_cell and filing_cell["state"] == "same"),
            "writable": any(c["state"] != "error" for c in cells),
        })
    payload["candidates"] = candidates
    if not candidates:
        payload["message"] = payload["message"] or (
            "台账中没有匹配到「%s / %s」对应的行，请在卡②核对当事人名称后重试"
            % (plaintiff, defendant))
        return payload
    best = candidates[0]
    if best["already"] and all(c["state"] in ("same", "error") for c in best["cells"]):
        payload["skip"] = True
        payload["message"] = "台账第 %d 行已存在立案提交日期 %s，无需重复回填" % (
            int(best.get("row") or 0), filed_value)
    return payload


def filing_ledger_apply(req: dict) -> dict:
    """点「完成/归档」时自动回填台账（与微盘归档同一触发点），只写本地待上传队列。

    不靠识别「提交成功」：用户点了按钮就按已提交处理。规则与手动回填一致：

    - 台账唯一匹配到一行才自动写；多候选或未匹配时不猜，留给用户在回填区点选；
    - 只填空着的格子，原值不同的不覆盖，列未开放或未配置的跳过，均不影响其余字段；
    - 写入走 ``apply_write_request``：归属人锁定、行号漂移、列权限校验与手动写入同源；
    - 改动只进本地待上传队列，线上表格由用户在「客户台账」页统一上传。

    Args:
        req: case（案件信息）、court（立案法院）、filed_on（立案提交日期，流程结束时固定）。

    Returns:
        dict: ok、status（done / partial / same / confirm / choose / none / refused）、
            queued、ledger（更新了单元格状态后的回填建议）、message。
    """
    req = req if isinstance(req, dict) else {}
    suggest = filing_ledger_suggest(dict(req.get("case") or {}),
                                   str(req.get("court") or ""),
                                   str(req.get("filed_on") or ""))
    cands = suggest.get("candidates") or []
    out = {"ok": True, "status": "", "queued": 0, "ledger": suggest, "write": None,
           "message": ""}
    if not cands:
        out["status"] = "none"
        out["message"] = suggest.get("message") or "未匹配到台账行"
        return out
    if len(cands) > 1:
        out["status"] = "choose"
        out["message"] = ("台账匹配到 %d 行，未自动回填；请在「台账回填」区选择目标行后点"
                          "「写入台账」" % len(cands))
        return out
    cand = cands[0]
    cells = cand.get("cells") or []
    empty = [c for c in cells if c.get("letter") and c.get("state") == "empty"]
    diff = [c for c in cells if c.get("letter") and c.get("state") == "diff"]
    labels = lambda items: "、".join(c.get("label") or c.get("field") or "" for c in items)

    def _finish(status: str, message: str) -> dict:
        out["status"] = status
        out["message"] = message
        return out

    if not empty:
        blocked = [c for c in cells if c.get("state") == "error"]
        if diff:
            text = ("台账已有立案提交日期或立案进度，未覆盖；需要改动请在"
                    "「台账回填」区点「写入台账」确认")
            if blocked:
                text += "；另：%s 未写入（该列未开放写入或未配置）" % labels(blocked)
            return _finish("confirm", text)
        if blocked and len(blocked) == len(cells):
            # 一格都写不了时必须说清楚，否则会被误认为「这单已经回填过了」
            return _finish("refused", "没有可写入的单元格：%s（该列未开放写入或未配置）。"
                                      "请到「设置 → 权限设置」勾选对应列、或在「字段映射」配置后，"
                                      "再点「写入台账」" % labels(blocked))
        if blocked:
            return _finish("same", "台账已是最新，无需回填；另：%s 未写入"
                                      "（该列未开放写入或未配置）" % labels(blocked))
        return _finish("same", "台账已是最新，无需回填")

    res = apply_write_request({
        "sheet_id": cand.get("sheet_id"), "sheet_name": cand.get("sheet_name"),
        "row": int(cand.get("row") or 0),
        "updates": [{"field": c["field"], "value": c["value"]} for c in empty],
        "match": {"client": cand.get("client") or "", "debtor": cand.get("debtor") or "",
                  "case_no": cand.get("case_no") or ""},
    })
    out["write"] = res
    if res.get("ok") is False:
        if res.get("need_confirm"):
            return _finish("confirm", "目标单元格在回填前被填入了内容，未覆盖；需要改动请在"
                                      "「台账回填」区点「写入台账」确认")
        return _finish("refused", res.get("error") or "台账写入被拒绝")
    written = {str(r.get("field")) for r in (res.get("results") or []) if r.get("ok")}
    for c in cells:
        if c.get("field") in written:
            c["current"], c["state"] = c["value"], "same"
    cand["already"] = all(c["state"] in ("same", "error") for c in cells)
    out["queued"] = int(res.get("queued") or 0)
    done = [c for c in empty if c["field"] in written]
    text = "已回填 %s（本地待上传），到「客户台账」页上传后同步线上" % labels(done)
    if len(done) < len(empty):
        text += "；未写入：%s" % labels([c for c in empty if c["field"] not in written])
    if diff:
        text += "；未覆盖：%s（原值不同）" % labels(diff)
    blocked = [c for c in cells if c.get("state") == "error"]
    if blocked:
        text += "；未写入：%s（该列未开放写入或未配置）" % labels(blocked)
    return _finish("done" if not (diff or blocked) else "partial", text)


def search_names(keyword):
    """字段级检索：用户在卡片里输入部分名字（如"徐"），在业务子表的客户列/债务人列
    里做子串搜索，返回候选名称（含出处），供用户点选回填字段。"""
    kw = (keyword or "").strip()
    if not kw:
        return []
    sheet_infos = _sheet_infos()
    out = []
    for info in sheet_infos:
        sheet = info["sheet_id"]
        max_row = max(info["max_row"], 3)
        try:
            index = _get_name_index(sheet, max_row)
        except Exception:
            continue
        for role in ("client", "debtor"):
            if not (index.get("cols") or {}).get(role):
                continue
            for r, v in _index_hits(index, role, kw):
                val = str(v).strip()
                if not val:
                    continue
                out.append({"sheet_id": sheet, "sheet_name": info["name"], "row": r,
                            "role": role, "value": val})
    # 同一个名称可能对应多笔业务（多行），按"表+行号+角色"去重：
    # 不同行业务全部保留让用户看到；同一行重复命中（含名称带不可见字符的差异）只留一条
    seen, dedup = set(), []
    for it in out:
        k = (it["sheet_id"], it["row"], it["role"])
        if k in seen:
            continue
        seen.add(k)
        dedup.append(it)
    # 附每行详情（债务人/立案法院/案号），帮用户区分同一客户的多笔业务
    _attach_row_details(dedup)
    return dedup[:30]

def _attach_row_details(items):
    """按 sheet 分组、连续行号合并成段，每段一次读取整行数据，附客户端核对用的关键列。"""
    by_sheet = {}
    for it in items:
        by_sheet.setdefault(it["sheet_id"], []).append(it)
    for sheet, its in by_sheet.items():
        # 有本地快照时直接从快照取详情，避免逐段读线上
        name = _sheet_name_by_id(sheet)
        entry = (_load_sheet_cache().get("sheets") or {}).get(name) if name else None
        if entry and entry.get("headers") and (entry.get("rows") or _storage_mode() == "crm"):
            hmap = {h["letter"]: h.get("title", "") for h in (entry.get("headers") or [])}
            cols = {k: find_col_in(hmap, v) for k, v in
                    (("client", TARGET_COLS["client"]), ("debtor", TARGET_COLS["debtor"]),
                     ("amount", TARGET_COLS["amount"]), ("court", TARGET_COLS["court"]),
                     ("case_no", TARGET_COLS["case_no"]),
                     ("filing_date", TARGET_COLS["filing_date"]),
                     ("mail_date", TARGET_COLS["mail_date"]))}
            cols = {k: v for k, v in cols.items() if v}
            for it in its:
                vals = (entry.get("rows") or {}).get(str(it["row"])) or {}
                it["detail"] = {k: vals.get(letter, "") for k, letter in cols.items()}
            continue
        if _storage_mode() == "crm":
            # 数据库模式没有快照可用时宁可空详情，也不回退腾讯文档
            continue
        try:
            cols = {"client": find_col(sheet, TARGET_COLS["client"]),
                    "debtor": find_col(sheet, TARGET_COLS["debtor"]),
                    "amount": find_col(sheet, TARGET_COLS["amount"]),
                    "court": find_col(sheet, TARGET_COLS["court"]),
                    "case_no": find_col(sheet, TARGET_COLS["case_no"]),
                    "filing_date": find_col(sheet, TARGET_COLS["filing_date"]),
                    "mail_date": find_col(sheet, TARGET_COLS["mail_date"])}
        except Exception:
            continue
        cols = {k: v for k, v in cols.items() if v}
        if not cols:
            continue
        last = max(cols.values(), key=col_index)
        rows = sorted(x["row"] for x in its)
        # 合并连续行号成段，减少读取次数
        segments, cur = [], [rows[0]]
        for r in rows[1:]:
            if r - cur[-1] <= 1:
                cur.append(r)
            else:
                segments.append(cur); cur = [r]
        segments.append(cur)
        for seg in segments:
            rng = "B%d:%s%d" % (seg[0], last, seg[-1])
            try:
                csv_text = cells_get_csv(sheet, rng)
            except Exception:
                continue
            grid = _parse_csv_records(csv_text)
            for r in seg:
                i = r - seg[0]
                if i >= len(grid):
                    continue
                row_vals = grid[i]
                for it in its:
                    if it["row"] != r:
                        continue
                    det = {}
                    for k, letter in cols.items():
                        idx = col_index(letter) - 2
                        det[k] = row_vals[idx].strip() if 0 <= idx < len(row_vals) else ""
                    it["detail"] = det

def _ocr_lines_multiscale(img_bytes, scales=(1, 2)):
    """UI截图小字在原尺度常被OCR读缺（如申请日期2026-12-01读成2026-2-0）。
    多尺度识别后合并去重，两版都喂给大模型，由它挑对的（缺损版与完整版键不同都会保留）。"""
    ocr = _get_ocr()
    Image, np = _get_pil_np()
    if Image is None:
        result, _ = ocr(img_bytes)
        return [str(it[1]) for it in (result or [])]
    try:
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    except Exception:
        result, _ = ocr(img_bytes)
        return [str(it[1]) for it in (result or [])]
    merged, seen = [], set()
    for scale in scales:
        im = img if scale == 1 else img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
        try:
            result, _ = ocr(np.array(im))
        except Exception:
            continue
        for it in (result or []):
            ln = str(it[1]).strip()
            key = re.sub(r"\s+", "", ln)
            if ln and key and key not in seen:
                seen.add(key)
                merged.append(ln)
    return merged

def row_snapshot(sheet, row_no, local=False):
    if local or _storage_mode() == "crm":
        name = _sheet_name_by_id(sheet) or str(sheet or "")
        entry = (_load_sheet_cache().get("sheets") or {}).get(name) if name else None
        rows = (entry or {}).get("rows") or {}
        if entry and entry.get("headers") and str(row_no) in rows:
            hmap = {h["letter"]: h.get("title", "") for h in entry["headers"]}
            vals = rows.get(str(row_no)) or {}
            cols = {}
            for field, kws in TARGET_COLS.items():
                letter = find_col_in(hmap, kws)
                if letter:
                    cols[field] = {"letter": letter, "title": hmap.get(letter, ""),
                                   "value": vals.get(letter, "")}
            return cols
        if _storage_mode() == "crm":
            return {}
    hmap = get_header_map(sheet)
    cols = {}
    for field, kws in TARGET_COLS.items():
        letter = find_col(sheet, kws)
        if letter:
            cols[field] = {"letter": letter, "title": hmap.get(letter, ""), "value": ""}
    letters = sorted(cols.values(), key=lambda c: col_index(c["letter"]))
    if not letters:
        return cols
    last = letters[-1]["letter"]
    rng = "B%d:%s%d" % (row_no, last, row_no)
    try:
        csv_text = cells_get_csv(sheet, rng)
        parts = _parse_csv_line(csv_text)
        for field, c in cols.items():
            idx = col_index(c["letter"]) - 2
            if 0 <= idx < len(parts):
                c["value"] = parts[idx]
    except Exception:
        pass
    return cols

# ---------------- 本地表格快照（同步到本地，匹配/核对/填写都在本地完成） ----------------
# 线上表格每次读写都要拉起 wecom-cli 进程，逐格读写的耗时主要在进程与网络往返。
# 这里把整张子表同步成一份本地快照，匹配、检索、核对全部查本地，
# 填写也先在本地标记，最后由「批量上传」一次性回写线上。
SHEET_CACHE_DIR = os.path.join(ROOT, "sheet_cache")
SHEET_CACHE_PATH = os.path.join(SHEET_CACHE_DIR, "sheets.json")
_SHEET_CACHE_LOCK = threading.RLock()
_SHEET_CACHE_STATE = {"loaded": False, "data": None, "corrupt": False}
_SYNC_LOCK = threading.Lock()
_SYNC_STATE = {"running": False, "started_at": 0.0}


def _load_sheet_cache():
    with _SHEET_CACHE_LOCK:
        if _SHEET_CACHE_STATE["loaded"] and _SHEET_CACHE_STATE["data"] is not None:
            return _SHEET_CACHE_STATE["data"]
        data = {}
        corrupt = False
        try:
            with open(SHEET_CACHE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as e:
            # 快照损坏不能静默当成空表：空表会让「待上传改动」看起来是 0，
            # 关窗时便不会提示用户，脏数据会直接丢失。
            corrupt = True
            _log_error("本地表格快照读取", e)
            _quarantine_file(SHEET_CACHE_PATH)
            data = {}
        if not isinstance(data, dict):
            corrupt = True
            _quarantine_file(SHEET_CACHE_PATH)
            data = {}
        data.setdefault("sheets", {})
        data.setdefault("dirty", {})
        data.setdefault("row_colors", {})
        data.setdefault("synced_at", "")
        _SHEET_CACHE_STATE["corrupt"] = corrupt
        _SHEET_CACHE_STATE["data"] = data
        _SHEET_CACHE_STATE["loaded"] = True
        return data


def _quarantine_file(path, keep=3):
    """把损坏的数据文件改名留存，避免后续写入把唯一的现场覆盖掉。

    Args:
        path: 需要隔离的文件路径。
        keep: 最多保留的隔离副本数量，超出时删除最旧的副本。
    """
    if not os.path.isfile(path):
        return
    stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    target = "%s.corrupt-%s" % (path, stamp)
    try:
        os.replace(path, target)
        _log_error(path, "文件内容损坏，已另存为 %s" % os.path.basename(target))
    except OSError as e:
        _log_error(path, "损坏文件隔离失败：%s" % e)
        return
    try:
        siblings = sorted(
            (p for p in os.listdir(os.path.dirname(path))
             if p.startswith(os.path.basename(path) + ".corrupt-")),
        )
    except OSError:
        return
    for name in siblings[:-keep]:
        try:
            os.remove(os.path.join(os.path.dirname(path), name))
        except OSError:
            pass


def _save_sheet_cache(data=None):
    data = data if data is not None else _load_sheet_cache()
    with _SHEET_CACHE_LOCK:
        os.makedirs(SHEET_CACHE_DIR, exist_ok=True)
        tmp = SHEET_CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, SHEET_CACHE_PATH)


# ---------------- 行标色（写线上表格背景色，全组同步共享） ----------------
# 色板按用户确认只有红/绿/黄三种 + 清除；要求鲜艳（大红/大黄/大绿），
# ARGB 与前端展示色一一对应。
ROW_COLORS = {
    "red":    {"argb": "FFFF4D4D", "css": "#ff4d4d"},
    "green":  {"argb": "FF33CC33", "css": "#33cc33"},
    "yellow": {"argb": "FFFFD400", "css": "#ffd400"},
    "blue":   {"argb": "FF4D94FF", "css": "#4d94ff"},
}


def _row_colors_map(sheet_name):
    """取某子表的行色映射 {行号字符串: ARGB}；无数据返回空 dict。"""
    cache = _load_sheet_cache()
    colors = (cache.get("row_colors") or {}).get(sheet_name)
    return colors if isinstance(colors, dict) else {}


def _fetch_row_colors(sheet_id, max_row):
    """同步时读取 A 列每行背景色（行级标色写整行，A 列即代表行色）。

    Args:
        sheet_id: 子表 ID。
        max_row: 该子表最大行号。

    Returns:
        dict | None: {"行号": ARGB}，仅含有色行；读取失败返回 None，
            由调用方保留原有颜色，避免一次网络抖动把已同步的颜色全部清空。
    """
    try:
        payload = {"docid": CONFIG["docid"], "sheet": sheet_id,
                   "range": "A3:A%d" % max(int(max_row), 3), "include": ["style"]}
        data = run_cli(payload, "sheet cells get")
        colors = {}
        for i, row_cells in enumerate(data.get("cells") or []):
            if not row_cells:
                continue
            c = row_cells[0]
            bg = ""
            if isinstance(c, dict):
                bg = str((c.get("style") or {}).get("bg_color") or "").strip().upper()
            # 纯白/透明（清除后是 00000000）视为无色；其余颜色原样保存，
            # 同事手动涂的色也能同步下来
            if bg and not bg.startswith("00") and bg != "FFFFFFFF":
                colors[str(3 + i)] = bg
        return colors
    except Exception as e:
        _log_error("行颜色读取(%s)" % sheet_id, e)
        return None


def local_row_color_set(sheet_name, row, color_key):
    """把某一行整行写入/清除背景色（写线上表格，其他成员同步后可见）。

    Args:
        sheet_name: 子表名（style set 支持按名称匹配）。
        row: 行号。
        color_key: red/green/yellow，或 none/空 表示清除。

    Returns:
        dict: {"ok": True, "color": 生效后的色键}；失败抛异常由路由统一处理。
    """
    color_key = str(color_key or "").strip().lower()
    if color_key not in ROW_COLORS and color_key not in ("none", ""):
        raise ValueError("未知颜色：%s" % color_key)
    try:
        row = int(row)
    except (TypeError, ValueError):
        raise ValueError("行号无效：%s" % row)
    entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name) or {}
    # 优先用快照表头的最后一列：max_col 可能过期（线上插列/删列后未同步），
    # 范围越界会被接口整单拒绝（640027）
    headers = entry.get("headers") or []
    max_col = headers[-1]["letter"] if headers else (entry.get("max_col") or "AN")
    rng = "A%d:%s%d" % (row, max_col, row)
    payload = {"docid": CONFIG["docid"], "sheet": sheet_name, "range": rng,
               "bg_color": ROW_COLORS[color_key]["argb"] if color_key in ROW_COLORS else ""}
    run_cli(payload, "sheet style set")
    _append_log("%s\t%s\t第%d行\t行色=%s\n" % (
        _now(), sheet_name, row, color_key or "none"))
    # 写成功即更新本地缓存，行色立即生效，无需重新同步
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        colors = cache.setdefault("row_colors", {}).setdefault(sheet_name, {})
        if color_key in ROW_COLORS:
            colors[str(row)] = ROW_COLORS[color_key]["argb"]
        else:
            colors.pop(str(row), None)
        _save_sheet_cache(cache)
    return {"ok": True, "color": color_key or "none"}


# ---------------- 跟踪备注（流水写独立子表，业务行备注列只存最新摘要） ----------------
# 为什么不在业务行备注列里拼接：企业微信 CLI 写单格的上限是 500 字符，
# 每条备注（日期 + 姓名 + 正文）约 40~60 字，追加到第 9 条就会被接口整单拒绝；
# 而「跟进记录」子表一行一条，append 语义天然不覆盖他人记录，容量只受行数限制。
NOTES_COLUMNS = ["日期", "写备注人", "客户名称", "债务人", "案号",
                 "备注内容", "来源子表", "来源行号"]
NOTES_TEXT_LIMIT = 500        # 单条备注正文上限，与线上单格上限保持一致
NOTES_SUMMARY_LIMIT = 200     # 备注列摘要上限，留足余量，永远碰不到 500 字
NOTES_INDEX_PATH = os.path.join(ROOT, "notes_index.json")   # 本地流水索引（增量读）
NOTES_GROW_ROWS = 1000        # 行数不足时一次补插的行数
NOTES_DEDUPE_TAIL = 400       # 查重只回看最近这些条记录，避免整表扫描
_NOTES_INDEX: dict = {"sheet_id": "", "indexed_row": 0, "entries": []}
_NOTES_INDEX_LOCK = threading.RLock()
# 同一份草稿重复提交的凭据（前端生成的 nonce）：保留 10 分钟，防止重试写出两条
_NOTE_NONCES: dict = {}
NOTE_NONCE_TTL = 600.0
NOTES_CHUNK_ROWS = 100        # 分块读取行数：cells get 的 csv 输出有 10000 字符上限
NOTES_CSV_LIMIT = 10000       # 上述上限，超出部分会被静默截断（实测 10000 整）




def _notes_sheet_name() -> str:
    """取流水子表名（默认「跟进记录」，可在配置里改名）。"""
    return str((CONFIG.get("notes") or {}).get("sheet") or "跟进记录").strip()


def _notes_sheet_id(force: bool = False) -> str:
    """取流水子表的 sheet_id。

    Args:
        force: 为 True 时先清空子表清单缓存再查，用于新建表后的首次写入。

    Returns:
        str: 子表 ID。

    Raises:
        RuntimeError: 线上文档里找不到该子表时抛出，提示需要先建表。
    """
    name = _notes_sheet_name()
    if force:
        _clear_workbook_cache()
    for info in workbook_get():
        if info.get("name") == name:
            return str(info["sheet_id"])
    if not force:
        return _notes_sheet_id(True)
    raise RuntimeError(
        "线上文档里没有找到「%s」子表，请先新建（%d 列：%s）"
        % (name, len(NOTES_COLUMNS), "、".join(NOTES_COLUMNS)))


def _note_author() -> str:
    """当前写备注人：强制取设置里的操作人，不允许手填或代签。"""
    owner = (CONFIG.get("permissions") or {}).get("owner") or {}
    name = str(owner.get("name") or "").strip()
    if not name:
        raise RuntimeError("尚未设置当前操作人：请到「设置 → 权限设置」填写姓名后再写备注")
    return name


def _note_letter(sheet_name: str, headers=None) -> str:
    """业务行「备注」列字母（四张业务表均为 AB「备注（特别事项）」）。

    Args:
        sheet_name: 子表名。
        headers: 该表表头清单；为空时从本地快照读取。

    Returns:
        str: 列字母；该表没有备注列时返回空串。
    """
    if headers is None:
        entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name) or {}
        headers = entry.get("headers") or []
    hmap = {h["letter"]: h.get("title", "") for h in headers}
    return find_col_in(hmap, ["备注（特别事项）", "备注(特别事项)", "备注"])


def _note_cell_value(entry: dict, row_no: int, keywords) -> str:
    """读某业务行里指定字段的值（用于把客户名/债务人/案号带进流水）。"""
    hmap = {h["letter"]: h.get("title", "") for h in (entry.get("headers") or [])}
    letter = find_col_in(hmap, list(keywords or []))
    if not letter:
        return ""
    vals = (entry.get("rows") or {}).get(str(row_no)) or {}
    return str(vals.get(letter, "") or "").strip()


def _note_normalize_date(text: str) -> str:
    """把备注日期归一化为 yyyy-mm-dd，留空取当天。

    只校验格式不够：2026-02-30、2026-13-01 这类不存在的日期会污染时间线，
    因此这里真正构造一次日期对象，非法日期直接拒绝。

    Args:
        text: 用户输入的日期。

    Returns:
        str: 归一化后的 yyyy-mm-dd。

    Raises:
        ValueError: 格式不符或日期不存在。
    """
    raw = str(text or "").strip()
    if not raw:
        return datetime.datetime.now().strftime("%Y-%m-%d")
    matched = re.fullmatch(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?", raw)
    if not matched:
        raise ValueError("日期格式应为 2026-12-12：%s" % raw)
    try:
        day = datetime.date(int(matched.group(1)), int(matched.group(2)),
                            int(matched.group(3)))
    except ValueError:
        raise ValueError("日期不存在：%s" % raw)
    return day.strftime("%Y-%m-%d")


def _notes_last_row(sheet_id: str) -> int:
    """流水表有内容的最后一行（取子表清单的 data_range 结果）。"""
    for info in workbook_get():
        if info.get("sheet_id") == sheet_id:
            return max(int(info.get("max_row") or 1), 1)
    return 1


def _notes_grow(sheet_id: str, count: int = NOTES_GROW_ROWS) -> None:
    """在流水表数据末尾补插若干行。

    新建工作表时「行数 × 列数」不能超过 10000，所以初始只有 1000 行；
    行数写满时靠这里扩容（实测可突破初始上限，容量随用随增）。
    """
    position = _notes_last_row(sheet_id) + 1
    run_cli({"docid": CONFIG["docid"], "sheet": sheet_id,
             "position": str(position), "count": count, "direction": "before"},
            "sheet dims insert")


def _notes_row_payload(values: list) -> dict:
    """把 8 个字段组装成 rows append 需要的一行数据。"""
    return {"values": [{"data_type": "TEXT", "cell_value": {"text": str(v)}}
                       for v in values]}


def _notes_is_capacity_error(text: str) -> bool:
    """判断追加失败是否由「工作表行数不够」引起。

    只有确实是行数写满才扩容；授权过期、网络失败等一律把原错误抛给用户，
    避免每次失败都往表里插 1000 行空行。
    """
    low = str(text or "").lower()
    hints = ("640027", "超出", "越界", "exceed", "out of range", "row limit")
    return any(h in low for h in hints)


def _notes_append(sheet_id: str, values: list) -> None:
    """向流水表追加一行；确认是行数不足时补插行后重试一次。"""
    payload = {"docid": CONFIG["docid"], "sheet_id": sheet_id,
               "row": _notes_row_payload(values)}
    try:
        run_cli(payload, "sheet rows append")
        return
    except RuntimeError as first_error:
        if not _notes_is_capacity_error(str(first_error)):
            raise
        _log_error("跟踪备注追加(行数不足)", first_error)
    _notes_grow(sheet_id)
    run_cli(payload, "sheet rows append")


def _notes_read_chunk(sheet_id: str, start: int, end: int) -> list:
    """读取一段流水记录。

    cells get 的 csv 输出有 10000 字符上限，超出会被静默截断（不报错），
    因此按行分块读取；单块仍接近上限时把行数对半再读，确保不漏记录。

    Args:
        sheet_id: 流水子表 ID。
        start: 起始行号（含）。
        end: 结束行号（含）。

    Returns:
        list: 该段内的非空记录，字段同 _notes_read_rows。
    """
    text = cells_get_csv(sheet_id, "A%d:H%d" % (start, end))
    if len(text) >= NOTES_CSV_LIMIT - 100 and end > start:
        mid = start + (end - start) // 2
        return (_notes_read_chunk(sheet_id, start, mid)
                + _notes_read_chunk(sheet_id, mid + 1, end))
    out = []
    for index, record in enumerate(_parse_csv_records(text)):
        vals = ["" if v is None else str(v) for v in record]
        if len(vals) < len(NOTES_COLUMNS):
            vals += [""] * (len(NOTES_COLUMNS) - len(vals))
        if not any(v.strip() for v in vals):
            continue
        out.append({
            "row": start + index,
            "date": vals[0].strip(), "author": vals[1].strip(),
            "client": vals[2].strip(), "debtor": vals[3].strip(),
            "case_no": vals[4].strip(), "content": vals[5].strip(),
            "sheet": vals[6].strip(), "src_row": vals[7].strip(),
        })
    return out


def _notes_index_load() -> dict:
    """读取本地流水索引；文件不存在或损坏时返回空索引。

    Returns:
        dict: {"sheet_id", "indexed_row", "entries"}。
    """
    try:
        with open(NOTES_INDEX_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"sheet_id": "", "indexed_row": 0, "entries": []}
    except (OSError, ValueError):
        _quarantine_file(NOTES_INDEX_PATH)
        return {"sheet_id": "", "indexed_row": 0, "entries": []}
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        _quarantine_file(NOTES_INDEX_PATH)
        return {"sheet_id": "", "indexed_row": 0, "entries": []}
    try:
        data["indexed_row"] = int(data.get("indexed_row") or 0)
    except (TypeError, ValueError):
        data["indexed_row"] = 0
    data["sheet_id"] = str(data.get("sheet_id") or "")
    return data


def _notes_index_save(data: dict) -> None:
    """原子写回索引；写盘失败只记日志，不影响读取备注。"""
    tmp = NOTES_INDEX_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, NOTES_INDEX_PATH)
    except OSError as error:
        _log_error("流水索引落盘", error)


def _notes_index_refresh(sheet_id: str, force: bool = False) -> dict:
    """增量刷新本地流水索引，返回最新索引。

    只读上次读过之后新增的行，因此日常每次只发一次 cells get；首次使用、
    切换文档或线上删行（表尾变短）时整表重建。备注总量因此不再受单次
    读取行数限制，也不会随记录增长而越读越慢。

    Args:
        sheet_id: 流水子表 ID。
        force: 为 True 时忽略本地索引，整表重建。

    Returns:
        dict: {"sheet_id", "indexed_row", "entries"}，entries 按行号升序。
    """
    with _NOTES_INDEX_LOCK:
        idx = _NOTES_INDEX if _NOTES_INDEX.get("entries") else _notes_index_load()
        if idx.get("sheet_id") != sheet_id:
            force = True
        # 子表清单有缓存，刚追加过会拿到旧的数据范围，先失效再取
        _clear_workbook_cache()
        last = max(_notes_last_row(sheet_id), 1)
        if force or last < int(idx.get("indexed_row") or 0):
            idx = {"sheet_id": sheet_id, "indexed_row": 0, "entries": []}
        # 在副本上累加：中途读取失败时不会把半截结果留在内存索引里，
        # 否则下次会重复读取同一段，产生重复记录
        entries = list(idx.get("entries") or [])
        changed = bool(force)
        # 线上删过行时清掉越界的旧记录，避免索引里残留已经删除的备注
        kept = [rec for rec in entries if int(rec.get("row") or 0) <= last]
        if len(kept) != len(entries):
            entries = kept
            changed = True
        start = max(int(idx.get("indexed_row") or 0) + 1, 2)
        while start <= last:
            end = min(start + NOTES_CHUNK_ROWS - 1, last)
            entries.extend(_notes_read_chunk(sheet_id, start, end))
            start = end + 1
            changed = True
        idx = {"sheet_id": sheet_id, "entries": entries,
               "indexed_row": max(int(idx.get("indexed_row") or 0), last)}
        if changed:
            _notes_index_save(idx)
        _NOTES_INDEX.clear()
        _NOTES_INDEX.update(idx)
        return idx


def _notes_same_business(rec: dict, ident: dict) -> bool | None:
    """判断一条流水记录是否属于当前业务行。

    优先用「案号」或「客户名称 + 债务人」判断：有人在线上插入或删除行导致
    行号整体位移后，历史备注仍能挂回正确的客户，而不是串到别家。

    Args:
        rec: 流水记录。
        ident: 当前业务行身份信息（row / client / debtor / case_no）。

    Returns:
        True 属于本行；False 明确不属于；None 信息不足，由调用方按行号判断。
    """
    if not any(rec.get(k) for k in ("case_no", "client", "debtor")):
        return None
    if not any(ident.get(k) for k in ("client", "debtor", "case_no")):
        return None
    if rec.get("case_no") and ident.get("case_no"):
        return rec["case_no"] == ident["case_no"]
    if (rec.get("client") and ident.get("client")
            and rec.get("debtor") and ident.get("debtor")):
        return rec["client"] == ident["client"] and rec["debtor"] == ident["debtor"]
    return None


def _notes_matches(rec: dict, sheet_name: str, ident: dict) -> bool:
    """一条流水记录是否属于某个业务行（身份优先、行号兜底）。"""
    if rec.get("sheet") != sheet_name:
        return False
    verdict = _notes_same_business(rec, ident)
    if verdict is None:
        return rec.get("src_row") == str(ident.get("row"))
    return verdict


def _note_ident(sheet_name: str, row_no: int, entry: dict | None = None) -> dict:
    """取某业务行的身份信息，用于把流水记录挂回客户。

    Args:
        sheet_name: 业务子表名。
        row_no: 行号。
        entry: 本地快照里的子表条目；为空时自行读取。

    Returns:
        dict: {"row", "client", "debtor", "case_no"}。
    """
    if entry is None:
        entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name) or {}
    return {
        "row": row_no,
        "client": _note_cell_value(entry, row_no, TARGET_COLS.get("client")),
        "debtor": _note_cell_value(entry, row_no, TARGET_COLS.get("debtor")),
        "case_no": _note_cell_value(entry, row_no, TARGET_COLS.get("case_no")),
    }


def _note_summary(date_text: str, author: str, content: str) -> str:
    """生成写进业务行备注列的摘要：日期 + 写备注人 + 正文（超长截断）+ 指向流水表。"""
    tail = "（详见「%s」表）" % _notes_sheet_name()
    head = "%s %s：" % (date_text, author)
    room = max(20, NOTES_SUMMARY_LIMIT - len(head) - len(tail))
    text = content if len(content) <= room else content[:max(1, room - 1)] + "…"
    return head + text + tail


def _note_is_summary(text: str) -> bool:
    """判断备注列现有内容是否为本程序写入的摘要。

    摘要固定以「（详见「跟进记录」表）」结尾；不是这种结尾的视为人工手写内容，
    首次写备注时要先迁入流水表，避免被摘要直接覆盖丢失。
    """
    return str(text or "").strip().endswith("（详见「%s」表）" % _notes_sheet_name())


def _notes_write_summary(sheet_name: str, row_no: int, letter: str, summary: str) -> None:
    """把摘要写入业务行备注列（单格覆盖），并同步本地快照。"""
    run_cli({"docid": CONFIG["docid"], "sheet": sheet_name,
             "range": "%s%d" % (letter, row_no), "cell": {"value": summary}},
            "sheet cells set")
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        entry = (cache.get("sheets") or {}).get(sheet_name)
        if entry:
            entry.setdefault("rows", {}).setdefault(str(row_no), {})[letter] = summary
            _save_sheet_cache(cache)


def local_note_add(sheet_name: str, row, content: str, date_text: str = "",
                   nonce: str = "") -> dict:
    """给某业务行追加一条跟踪备注。

    完整记录写入「跟进记录」子表（一行一条，append 不覆盖他人记录），
    业务行备注列只更新最新一条摘要，避免单格超过 500 字。

    两处写入不是事务：流水写成功而摘要写失败时返回 ok 并带 warning，
    由界面提示「备注已保存、摘要待更新」，用户重试也不会产生重复记录。

    Args:
        sheet_name: 业务子表名（主表 / 待完结 / 完结表 / 律所三方）。
        row: 业务行行号。
        content: 备注正文，1~500 字。
        date_text: 备注日期，支持 2026-12-12 / 2026.12.12；留空取当天。
        nonce: 同一份草稿的提交凭据，重复提交时只写一次。

    Returns:
        dict: {"ok", "row", "summary", "author", "date", "migrated",
            "migrated_text", "summary_written", "warning"}。

    Raises:
        ValueError: 子表未知、行号非法、内容为空或超长、日期不存在。
        RuntimeError: 快照缺失、行归属人不符、流水表不存在或写入失败。
    """
    sheet_name = str(sheet_name or "").strip()
    content = str(content or "").strip()
    if sheet_name not in (CONFIG.get("business_sheets") or []):
        raise ValueError("未知子表：%s" % sheet_name)
    if not content:
        raise ValueError("备注内容不能为空")
    if len(content) > NOTES_TEXT_LIMIT:
        raise ValueError("单条备注最多 %d 字（当前 %d 字），请拆成多条记录"
                         % (NOTES_TEXT_LIMIT, len(content)))
    try:
        row_no = int(row)
    except (TypeError, ValueError):
        raise ValueError("行号无效：%s" % row)
    date_text = _note_normalize_date(date_text)
    author = _note_author()
    if _storage_mode() == "crm":
        # 切库后：备注直接写数据库（追加跟进记录 + 备注列摘要）
        return _crm_note_add(sheet_name, row_no, content, date_text, author, nonce)
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        entry = (cache.get("sheets") or {}).get(sheet_name)
        if not entry:
            raise RuntimeError("《%s》尚未同步到本地，请先点「同步线上」" % sheet_name)
        if _owner_locked(sheet_name, entry, str(row_no)):
            raise RuntimeError("该行归属人不是当前操作人，不能写备注")
        ident = _note_ident(sheet_name, row_no, entry)
        headers = entry.get("headers") or []
        letter = _note_letter(sheet_name, headers)
        old_text = ""
        if letter:
            old_text = str(((entry.get("rows") or {}).get(str(row_no)) or {})
                           .get(letter, "") or "").strip()
    if nonce and _note_nonce_seen(nonce):
        # 同一份草稿被重复提交（连点、超时重试）：不重复写流水，只补摘要
        summary = _note_summary(date_text, author, content)
        if letter:
            _notes_write_summary(sheet_name, row_no, letter, summary)
        return {"ok": True, "row": row_no, "summary": summary,
                "author": author, "date": date_text, "migrated": False,
                "migrated_text": "", "summary_written": True, "warning": ""}
    sheet_id = _notes_sheet_id()
    recent = _notes_index_refresh(sheet_id)["entries"][-NOTES_DEDUPE_TAIL:]
    # 备注列原有的手写内容先作为一条记录迁入流水表，再写新摘要，避免历史被覆盖；
    # 迁移记录正常只会有一条，摘要写失败后重试时按内容去重，不会重复迁入
    migrated = ""
    if old_text and not _note_is_summary(old_text):
        migrated = old_text[:NOTES_TEXT_LIMIT]
        already = any(r.get("author") == "原备注迁入" and r.get("content") == migrated
                      and _notes_matches(r, sheet_name, ident) for r in recent)
        if not already:
            _notes_append(sheet_id, [date_text, "原备注迁入", ident["client"],
                                     ident["debtor"], ident["case_no"],
                                     migrated, sheet_name, str(row_no)])
    _notes_append(sheet_id, [date_text, author, ident["client"], ident["debtor"],
                             ident["case_no"], content, sheet_name, str(row_no)])
    summary = _note_summary(date_text, author, content)
    warning = ""
    summary_written = False
    if letter:
        try:
            _notes_write_summary(sheet_name, row_no, letter, summary)
            summary_written = True
        except RuntimeError as error:
            # 流水已是权威记录，摘要失败不回滚，只提示，避免用户重试写出重复记录
            _log_error("备注摘要写入", error)
            warning = ("备注已记入「%s」，但备注列摘要未更新（%s）；"
                       "稍后重新打开该客户再保存一次即可补上"
                       % (_notes_sheet_name(), error))
    _append_log("%s\t%s\t第%d行\t跟踪备注\t%s\t%s\n" % (
        _now(), sheet_name, row_no, author, content[:200]))
    return {"ok": True, "row": row_no, "summary": summary,
            "author": author, "date": date_text,
            "migrated": bool(migrated), "migrated_text": migrated,
            "summary_written": summary_written, "warning": warning}


def _note_nonce_seen(nonce: str) -> bool:
    """记录并判断提交凭据是否已处理过（10 分钟窗口，进程内）。

    Args:
        nonce: 前端为同一份草稿生成的随机串。

    Returns:
        bool: True 表示这份草稿已经写过，本次应视为重复提交。
    """
    now = time.time()
    for key in [k for k, ts in _NOTE_NONCES.items() if now - ts > NOTE_NONCE_TTL]:
        _NOTE_NONCES.pop(key, None)
    if nonce in _NOTE_NONCES:
        return True
    _NOTE_NONCES[nonce] = now
    return False


def local_note_list(sheet_name: str, row, offset=0, limit=5) -> dict:
    """取某业务行的跟踪备注，按时间倒序分页返回（最新在前）。

    Args:
        sheet_name: 业务子表名。
        row: 业务行行号。
        offset: 起始下标，0 表示从最新一条开始。
        limit: 本次返回条数，默认 5 条，上限 200。

    Returns:
        dict: {"ok", "sheet", "row", "items", "total", "offset", "has_more"}；
            items 每项含 date / author / content / row。
    """
    sheet_name = str(sheet_name or "").strip()
    try:
        row_no = int(row)
    except (TypeError, ValueError):
        raise ValueError("行号无效：%s" % row)
    try:
        offset = max(0, int(offset or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        limit = max(1, min(int(limit or 5), 200))
    except (TypeError, ValueError):
        limit = 5
    if _storage_mode() == "crm":
        return _crm_note_list(sheet_name, row_no, offset, limit)
    sheet_id = _notes_sheet_id()
    ident = _note_ident(sheet_name, row_no)
    index = _notes_index_refresh(sheet_id)
    items = [rec for rec in index["entries"]
             if _notes_matches(rec, sheet_name, ident)]
    items.reverse()
    total = len(items)
    page = items[offset:offset + limit]
    return {"ok": True, "sheet": sheet_name, "row": row_no,
            "items": page, "total": total, "offset": offset,
            "has_more": offset + len(page) < total}


def _sync_one_sheet(info, chunk_rows=200):
    """整片读取一个子表（每 200 行一次请求），落成 {行号: {列字母: 值}}。"""
    sheet_id = info["sheet_id"]
    max_row = max(int(info.get("max_row") or 3), 3)
    max_col = info.get("max_col") or "AN"
    hmap = get_header_map(sheet_id, force=True)
    headers = [{"letter": l, "title": t} for l, t in
               sorted(hmap.items(), key=lambda kv: col_index(kv[0]))]
    rows = {}
    start = 2  # 第 2 行是表头，一并读入但不作为数据行
    while start <= max_row:
        end = min(start + chunk_rows - 1, max_row)
        csv_text = cells_get_csv(sheet_id, "A%d:%s%d" % (start, max_col, end))
        grid = _parse_csv_records(csv_text)
        for i, rec in enumerate(grid):
            rno = start + i
            if rno < 3:
                continue
            vals = {}
            for j, v in enumerate(rec):
                v = "" if v is None else str(v)
                if v.strip():
                    vals[col_letter(j)] = v
            if vals:
                rows[str(rno)] = vals
        start = end + 1
    # 行颜色随同步拉取：A 列背景色即代表行色（写时整行涂色），失败不阻塞同步
    entry = {"sheet_id": sheet_id, "max_row": max_row, "max_col": max_col,
             "headers": headers, "rows": rows, "synced_at": _now(),
             "row_colors": _fetch_row_colors(sheet_id, max_row)}
    return entry


def sync_local_sheets(names=None):
    """同步业务子表到本地。返回 {子表名: 行数 / 错误信息}。"""
    if _storage_mode() == "crm":
        return crm_sync_sheets(names)
    with _SYNC_LOCK:
        _SYNC_STATE.update({"running": True, "started_at": time.time()})
        try:
            targets = names or CONFIG.get("business_sheets") or []
            infos = [i for i in workbook_get() if i["name"] in targets]
            cache = _load_sheet_cache()
            result = {}
            for info in infos:
                name = info["name"]
                try:
                    entry = _sync_one_sheet(info)
                    with _SHEET_CACHE_LOCK:
                        # 本地尚未上传的修改覆盖到快照上，避免同步后把用户改的内容冲掉
                        dirty_rows = (cache.get("dirty") or {}).get(name) or {}
                        for rkey, cmap in dirty_rows.items():
                            for letter, d in cmap.items():
                                entry["rows"].setdefault(rkey, {})[letter] = d.get("new", "")
                        # 行颜色只在顶层存一份（界面读这里）；读取失败（None）时保留旧值
                        fetched_colors = entry.pop("row_colors", None)
                        if fetched_colors is not None:
                            cache.setdefault("row_colors", {})[name] = fetched_colors
                        cache["sheets"][name] = entry
                    result[name] = {"rows": len(entry["rows"])}
                except Exception as e:
                    result[name] = {"error": str(e)[:200]}
            with _SHEET_CACHE_LOCK:
                cache["synced_at"] = _now()
                cache["docid"] = CONFIG.get("docid", "")
                _save_sheet_cache(cache)
            _clear_name_index()  # 快照变了，名称索引必须重建
            return result
        finally:
            _SYNC_STATE["running"] = False


def _mapped_letters(sheet_name, headers):
    """该表所有映射字段对应的列字母（含只读匹配键），用于判定「程序填过数据的行」。"""
    hmap = {h["letter"]: h.get("title", "") for h in (headers or [])}
    out = set()
    for _field, header in ((CONFIG.get("mappings") or {}).get(sheet_name) or {}).items():
        letter = find_col_in(hmap, [header])
        if letter:
            out.add(letter)
    return out


def _row_filled(sheet_name, entry, rkey, mapped_letters):
    """行是否「填入过识别数据」：任一映射列在本地快照里有值即视为已填。"""
    vals = (entry.get("rows") or {}).get(str(rkey)) or {}
    return any(str(vals.get(l, "") or "").strip() for l in mapped_letters)


def _owner_rule(sheet_name):
    """该表的归属人规则：(列字母, 允许的归属人名单)。未配置返回 ("", [])。"""
    owner = (CONFIG.get("permissions") or {}).get("owner") or {}
    cfg = (owner.get("sheets") or {}).get(sheet_name)
    if isinstance(cfg, dict):
        letter = str(cfg.get("letter") or "")
        names = [str(x).strip() for x in (cfg.get("names") or []) if str(x).strip()]
        return letter, names
    # 兼容旧配置：单个列字母 + 全局当前操作人
    letter = str(cfg or "")
    name = str(owner.get("name") or "").strip()
    return letter, ([name] if name else [])


def _owner_locked(sheet_name, entry, rkey):
    """归属人锁定：该行「归属人列」的值不在允许名单里时，整行只读。"""
    owner = (CONFIG.get("permissions") or {}).get("owner") or {}
    if not owner.get("enabled"):
        return False
    letter, names = _owner_rule(sheet_name)
    if not letter or not names:
        return False
    vals = (entry.get("rows") or {}).get(str(rkey)) or {}
    return str(vals.get(letter, "") or "").strip() not in names


def _row_locked(sheet_name, entry, rkey, mapped_letters):
    """行锁定：未填入系统数据的行，或归属人不是当前操作人的行。"""
    if _owner_locked(sheet_name, entry, rkey):
        return True
    if not ((CONFIG.get("local_table") or {}).get("lock_unfilled")):
        return False
    if not mapped_letters:  # 未配置映射的表无法判定，一律不锁
        return False
    return not _row_filled(sheet_name, entry, rkey, mapped_letters)


def permission_allowed_fields(sheet_name, hmap=None):
    """启用列权限后，该表允许写入的标准字段集合；未启用返回 None（整表放开）。

    以「列字母白名单」为准：字段经 mappings 定位到列字母后判断是否放行，
    与本地表格的 columns 判定保持同一口径，不再依赖旧的 sheets 字段白名单
    （设置页现在只保存 columns，旧口径会导致卡片写表被整表拒绝）。
    """
    perm = CONFIG.get("permissions") or {}
    if not perm.get("enabled"):
        return None
    cols = (perm.get("columns") or {}).get(sheet_name)
    mapping = (CONFIG.get("mappings") or {}).get(sheet_name) or {}
    if isinstance(cols, list):
        allowed = set(cols)
        hm = hmap if hmap is not None else get_header_map(sheet_name)
        out = set()
        for field, header in mapping.items():
            if field not in WRITABLE_FIELDS or not header:
                continue
            letter = find_col_in(hm, [header])
            if letter in allowed:
                out.add(field)
        return out
    # 兼容旧配置：没细到列时，与本地表格一致——字段白名单为空代表整表映射字段放开
    legacy = set((perm.get("sheets") or {}).get(sheet_name) or [])
    if not legacy:
        return {f for f in mapping if f in WRITABLE_FIELDS and mapping.get(f)}
    return legacy


def permissions_payload():
    """给前端的权限配置：附带按字段换算好的可写清单，避免前端各自猜列。

    只读本地缓存的表头换算，不在这个高频接口里调用 CLI；缓存缺失时下发给前端
    的清单为空，前端不做隐藏，实际写入仍由服务端逐字段强制校验。
    """
    perm = copy.deepcopy(CONFIG.get("permissions") or {})
    fields = {}
    if perm.get("enabled"):
        cached = (_load_sheet_cache().get("sheets") or {})
        for name in (CONFIG.get("business_sheets") or []):
            entry = cached.get(name) or {}
            hmap = {h.get("letter"): h.get("title", "")
                    for h in (entry.get("headers") or [])}
            if not hmap:
                continue
            try:
                allowed = permission_allowed_fields(name, hmap)
            except Exception:
                continue
            if allowed is not None:
                fields[name] = sorted(allowed)
    perm["fields"] = fields
    return perm


def _allowed_letters(sheet_name, headers):
    """按列权限返回可写列字母集合；返回 None 表示整表放开。"""
    perm = CONFIG.get("permissions") or {}
    if not perm.get("enabled"):
        return None
    cols = (perm.get("columns") or {}).get(sheet_name)
    if isinstance(cols, list):
        return set(cols)
    # 兼容旧配置：只勾了识别字段，按字段反查列字母
    hmap = {h["letter"]: h.get("title", "") for h in (headers or [])}
    allowed = set((perm.get("sheets") or {}).get(sheet_name) or [])
    out = set()
    for field, header in ((CONFIG.get("mappings") or {}).get(sheet_name) or {}).items():
        if field in WRITABLE_FIELDS and (not allowed or field in allowed):
            letter = find_col_in(hmap, [header])
            if letter:
                out.add(letter)
    return out


def local_editable_letters(sheet_name, headers):
    """可编辑列：按设置页的列权限决定（覆盖全部列）。

    未启用权限时整表放开；已映射到识别字段的列保留字段名
    （上传比对时日期等字段可容忍写法差异），其余列按纯文本比对。
    """
    hmap = {h["letter"]: h.get("title", "") for h in (headers or [])}
    mapping = (CONFIG.get("mappings") or {}).get(sheet_name) or {}
    field_of_letter = {}
    for field, header in mapping.items():
        if field not in WRITABLE_FIELDS:
            continue
        letter = find_col_in(hmap, [header])
        if letter:
            field_of_letter.setdefault(letter, field)
    allowed = _allowed_letters(sheet_name, headers)
    # 备注列只读：统一走「跟踪备注」弹窗写入，保证每条记录都带日期与写备注人
    note_letter = _note_letter(sheet_name, headers)
    out = {}
    for letter in hmap:
        if allowed is not None and letter not in allowed:
            continue
        if note_letter and letter == note_letter:
            continue
        out[letter] = field_of_letter.get(letter, "")
    return out


def permission_columns():
    """权限设置页用：每张业务子表当前的所有列（来自本地快照表头，不走网络）。"""
    cache = _load_sheet_cache()
    out = []
    for name in CONFIG.get("business_sheets") or []:
        entry = (cache.get("sheets") or {}).get(name) or {}
        headers = entry.get("headers") or []
        out.append({"name": name, "synced": bool(headers),
                    "columns": local_column_layout(name, headers) if headers else []})
    return {"sheets": out}


def permission_column_values(sheet_name, letter):
    """某列去重后的非空值，供「归属人」多选使用。"""
    cache = _load_sheet_cache()
    entry = (cache.get("sheets") or {}).get(sheet_name) or {}
    rows = entry.get("rows") or {}
    seen, out = set(), []
    for rk in rows:
        v = str((rows.get(rk) or {}).get(letter, "") or "").strip()
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    out.sort()
    return {"values": out[:300]}


def local_sheets_overview():
    cache = _load_sheet_cache()
    out = []
    for name in CONFIG.get("business_sheets") or []:
        entry = (cache.get("sheets") or {}).get(name) or {}
        dirty = (cache.get("dirty") or {}).get(name) or {}
        out.append({
            "name": name,
            "synced": bool(entry.get("rows")),
            "rows": len(entry.get("rows") or {}),
            "synced_at": entry.get("synced_at", ""),
            "dirty": sum(len(v or {}) for v in dirty.values()),
        })
    return {"synced_at": cache.get("synced_at", ""), "syncing": _SYNC_STATE["running"],
            "corrupt": bool(_SHEET_CACHE_STATE.get("corrupt")), "sheets": out}


# 列名统一：线上表头常带说明后缀（如「----各业务经理负责」），展示时去掉；
# 再和识别字段的简称对齐，方便和卡片里的核对信息一一对应。
HEADER_DISPLAY_ALIASES = {
    "欠款金额": "债权金额",
    "材料邮寄时间": "邮寄时间",
    "邮寄单号": "快递单号",
    "立案提交日期": "立案申请时间",
    "判决生效日": "判决生效时间",
    "判决书生效时间": "判决生效时间",
    "案件号": "案号",
    "启动服务日期": "启动日期",
    "是否发律师函": "是否法律函",
    "管护经理": "管户经理",
    "债务人名称": "债务人名称",
}

# 默认不展示的列：都是各业务经理各自维护、和本程序写入无关的字段
DEFAULT_HIDDEN_KEYWORDS = [
    "合同类型", "简要情况", "启动服务日期", "已服务天数", "是否发律师函",
    "是否同意立案", "立案进度", "案件执行情况", "服务结果", "管户经理",
    "管护经理", "服务机构", "审核意见",
]


def _clean_header(title):
    t = str(title or "").strip()
    t = re.split(r"[（(]|[-—]{2,}", t)[0]
    return t.strip(" -—\t")


def local_column_layout(sheet_name, headers):
    """返回列的展示名与是否显示。

    显示与否优先取用户在「列设置」里保存的结果；没有保存过时按默认规则隐藏无关列。
    """
    titles = [h.get("title", "") for h in headers]
    saved = ((CONFIG.get("local_table") or {}).get("hidden") or {}).get(sheet_name)
    if saved is None:
        hidden = {t for t in titles
                  if any(k in t for k in DEFAULT_HIDDEN_KEYWORDS)}
    else:
        hidden = set(saved)
    out = []
    for h in headers:
        raw = h.get("title", "")
        clean = _clean_header(raw)
        label = HEADER_DISPLAY_ALIASES.get(clean, clean)
        # 已映射到识别字段的列，直接用卡片里的字段简称
        for field, header in ((CONFIG.get("mappings") or {}).get(sheet_name) or {}).items():
            if header == raw and field in STD_FIELD_LABELS:
                label = STD_FIELD_LABELS[field]
                break
        out.append({"letter": h.get("letter", ""), "title": raw,
                    "display": label or raw, "visible": raw not in hidden})
    return out


def _local_sort_compare(rkey_a, rkey_b, rows, dirty, letter, sort_dir):
    """比较两行在指定列上的大小，供表头点击排序使用。

    Args:
        rkey_a: 行键 A（字符串行号）。
        rkey_b: 行键 B（字符串行号）。
        rows: 该子表的行字典 {行号: {列字母: 值}}。
        dirty: 该子表的未提交修改 {行号: {列字母: {"old": str, "new": str}}}。
        letter: 排序列字母。
        sort_dir: "asc" 或 "desc"。

    Returns:
        int: 负数表示 A 在前，正数表示 B 在前，0 表示两者相等。

    Notes:
        空值不参与升降序，始终排在最后；能解析为数字的按数值比较（支持千分位），
        否则按文本（不区分大小写）比较。
    """
    def value_of(rkey: str) -> str:
        vals = rows.get(rkey) or {}
        change = (dirty.get(rkey) or {}).get(letter)
        raw = change.get("new", "") if change else vals.get(letter, "")
        return "" if raw is None else str(raw)

    def as_number(text: str):
        cleaned = text.strip().replace(",", "").replace("，", "")
        if not cleaned:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None

    va, vb = value_of(rkey_a), value_of(rkey_b)
    blank_a, blank_b = not va.strip(), not vb.strip()
    if blank_a or blank_b:
        return (1 if blank_a else 0) - (1 if blank_b else 0)
    na, nb = as_number(va), as_number(vb)
    if na is not None and nb is not None:
        diff = (na > nb) - (na < nb)
    else:
        sa, sb = va.casefold(), vb.casefold()
        diff = (sa > sb) - (sa < sb)
    return -diff if sort_dir == "desc" else diff


def local_sheet_view(sheet_name, keyword="", limit=200, offset=0, hide_locked=False,
                     focus_row=0, sort_letter="", sort_dir=""):
    cache = _load_sheet_cache()
    entry = (cache.get("sheets") or {}).get(sheet_name)
    if not entry:
        raise RuntimeError("《%s》尚未同步到本地，请点「同步线上」" % sheet_name)
    headers = entry.get("headers") or []
    editable = local_editable_letters(sheet_name, headers)
    rows = entry.get("rows") or {}
    dirty = (cache.get("dirty") or {}).get(sheet_name) or {}
    kw = re.sub(r"\s+", "", keyword or "").lower()
    picked = []
    for rkey in sorted(rows, key=lambda x: int(x)):
        vals = rows[rkey] or {}
        if kw and not any(kw in re.sub(r"\s+", "", str(v)).lower() for v in vals.values()):
            continue
        picked.append(rkey)
    lock_on = bool((CONFIG.get("local_table") or {}).get("lock_unfilled"))
    owner_on = bool(((CONFIG.get("permissions") or {}).get("owner") or {}).get("enabled"))
    mapped = _mapped_letters(sheet_name, headers) if (lock_on or owner_on) else set()
    # 「不显示锁定行」：默认开启，过滤后再分页，保证页码与总数正确
    hidden_locked = 0
    if hide_locked:
        kept = []
        for rkey in picked:
            if (_row_locked(sheet_name, entry, rkey, mapped)
                    or _owner_locked(sheet_name, entry, rkey)):
                hidden_locked += 1
            else:
                kept.append(rkey)
        picked = kept
    total = len(picked)
    # 点击表头排序：必须在分页前对全部命中行排序，否则跨页顺序会错乱
    if sort_letter and sort_dir in ("asc", "desc"):
        valid_letters = {h.get("letter") for h in headers}
        if sort_letter in valid_letters:
            picked.sort(key=functools.cmp_to_key(
                lambda a, b: _local_sort_compare(a, b, rows, dirty, sort_letter, sort_dir)))
    size = max(1, int(limit or 200))
    if focus_row:
        # 从搜索结果或「未提交变动」清单跳转：把页码定位到包含目标行的那一页
        try:
            fi = picked.index(str(int(focus_row)))
        except ValueError:
            fi = -1
        if fi >= 0:
            offset = (fi // size) * size
    page = picked[offset:offset + size]
    out_rows = []
    letters = [h["letter"] for h in headers]
    for rkey in page:
        vals = rows[rkey] or {}
        cells = {l: vals.get(l, "") for l in letters}
        for l in cells:
            d = (dirty.get(rkey) or {}).get(l)
            if d:
                cells[l] = d.get("new", "")
        out_rows.append({"row": int(rkey), "cells": cells,
                         "locked": _row_locked(sheet_name, entry, rkey, mapped),
                         "lock_owner": _owner_locked(sheet_name, entry, rkey)})
    dirty_cells = []
    for rkey, cmap in dirty.items():
        for letter, d in (cmap or {}).items():
            dirty_cells.append({"row": int(rkey), "letter": letter,
                                "old": d.get("old", ""), "new": d.get("new", "")})
    return {"name": sheet_name, "headers": local_column_layout(sheet_name, headers),
            "rows": out_rows,
            "total": total, "offset": offset, "limit": limit,
            "hidden_locked": hidden_locked,
            "editable": editable,
            "dirty": dirty_cells,
            "row_colors": _row_colors_map(sheet_name),
            "note_letter": _note_letter(sheet_name, headers),
            "synced_at": entry.get("synced_at", "")}


def local_edit_cell(sheet_name, row, letter, value):
    # 编辑只改本地快照，加锁避免与同步/保存并发改同一份数据
    with _SHEET_CACHE_LOCK:
        return _local_edit_cell_impl(sheet_name, row, letter, value)


def _local_edit_cell_impl(sheet_name, row, letter, value):
    cache = _load_sheet_cache()
    entry = (cache.get("sheets") or {}).get(sheet_name)
    if not entry:
        raise RuntimeError("《%s》尚未同步到本地，请先点「同步」" % sheet_name)
    if _owner_locked(sheet_name, entry, row):
        raise RuntimeError("该行归属人不是当前操作人，已锁定只读")
    if _row_locked(sheet_name, entry, row, _mapped_letters(sheet_name, entry.get("headers") or [])):
        raise RuntimeError("该行未填入系统数据，已锁定（可在「设置 → 权限设置」里关闭行锁定）")
    editable = local_editable_letters(sheet_name, entry.get("headers") or [])
    if letter not in editable:
        raise RuntimeError("该列未开放写入权限（可在「设置 → 权限设置」调整）")
    rkey = str(int(row))
    vals = entry.setdefault("rows", {}).setdefault(rkey, {})
    dirty = cache.setdefault("dirty", {}).setdefault(sheet_name, {}).setdefault(rkey, {})
    original = dirty.get(letter, {}).get("old", vals.get(letter, ""))
    new = "" if value is None else str(value)
    if new == original:
        dirty.pop(letter, None)
        if not dirty:
            cache["dirty"][sheet_name].pop(rkey, None)
        if original:
            vals[letter] = original
        else:
            vals.pop(letter, None)
    else:
        dirty[letter] = {"old": original, "new": new}
        if new:
            vals[letter] = new
        else:
            vals.pop(letter, None)
    _save_sheet_cache(cache)
    return {"ok": True, "cell_dirty": letter in dirty,
            "dirty": sum(len(v or {}) for v in
                         (cache["dirty"].get(sheet_name) or {}).values())}


def local_revert(sheet_name=None):
    # 撤销会同时改快照与待上传队列，必须与编辑/同步/保存互斥
    with _SHEET_CACHE_LOCK:
        return _local_revert_impl(sheet_name)


def _local_revert_impl(sheet_name=None):
    cache = _load_sheet_cache()
    dirty = cache.get("dirty") or {}
    targets = [sheet_name] if sheet_name else list(dirty.keys())
    for name in targets:
        cmap = dirty.get(name) or {}
        entry = (cache.get("sheets") or {}).get(name) or {}
        rows = entry.get("rows") or {}
        for rkey, cells in cmap.items():
            for letter, d in (cells or {}).items():
                old = d.get("old", "")
                if old:
                    rows.setdefault(rkey, {})[letter] = old
                else:
                    (rows.get(rkey) or {}).pop(letter, None)
                if rows.get(rkey) == {}:
                    rows.pop(rkey, None)
        dirty.pop(name, None)
    cache["dirty"] = dirty
    _save_sheet_cache(cache)
    return {"ok": True}


def local_queue_writes(sheet_name, row_no, letter_values, src="workbench"):
    """把字段改动排入本地待上传队列（只改本地快照，不直接写线上）。

    Args:
        sheet_name: 子表名称。
        row_no: 目标行号。
        letter_values: 列字母到新值的映射。
        src: 改动来源标记，workbench=工作台写入，manual=本地手工编辑。

    Returns:
        包含本次入队数量与当前待上传总数的字典。

    Raises:
        RuntimeError: 本地快照中没有该子表时抛出。
    """
    if not letter_values:
        return {"queued": 0, "pending": local_pending_count()}
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        entry = (cache.get("sheets") or {}).get(sheet_name)
        if not entry:
            raise RuntimeError("《%s》尚未同步到本地" % (sheet_name or "目标表"))
        rkey = str(int(row_no))
        vals = entry.setdefault("rows", {}).setdefault(rkey, {})
        dirty_rows = cache.setdefault("dirty", {}).setdefault(sheet_name, {})
        cells = dirty_rows.setdefault(rkey, {})
        queued = 0
        for letter, value in letter_values.items():
            new = "" if value is None else str(value)
            old = str(cells.get(letter, {}).get("old", vals.get(letter, "")) or "")
            if new == old:
                # 与该格线上原值一致，无需上传
                cells.pop(letter, None)
                if old:
                    vals[letter] = old
                else:
                    vals.pop(letter, None)
                continue
            cells[letter] = {"old": old, "new": new, "src": src, "time": _now()}
            if new:
                vals[letter] = new
            else:
                vals.pop(letter, None)
            queued += 1
        if not cells:
            dirty_rows.pop(rkey, None)
        if not dirty_rows:
            cache["dirty"].pop(sheet_name, None)
        _save_sheet_cache(cache)
        pending = sum(len(cm or {}) for rows in (cache.get("dirty") or {}).values()
                      for cm in (rows or {}).values())
    return {"queued": queued, "pending": pending}


def local_pending_count():
    """统计本地所有子表待上传的格子数量。"""
    cache = _load_sheet_cache()
    return sum(len(cm or {}) for rows in (cache.get("dirty") or {}).values()
               for cm in (rows or {}).values())


def local_pending_list():
    """汇总所有待上传变动，供前端清单展示与定位。

    Returns:
        {"count": 总数, "items": [{sheet,row,letter,header,old,new,src,time,row_key}]}。
    """
    cache = _load_sheet_cache()
    sheets = cache.get("sheets") or {}
    dirty = cache.get("dirty") or {}
    items = []
    for name, rows in dirty.items():
        entry = sheets.get(name) or {}
        hmap = {h["letter"]: (h.get("display") or clean_header(h.get("title")) or h["letter"])
                for h in (entry.get("headers") or [])}
        for rkey, cmap in (rows or {}).items():
            vals = (entry.get("rows") or {}).get(rkey) or {}
            # 定位用的关键字：优先取客户名称 / 债务人名称 / 案号，便于在表格中搜索到该行
            row_key = ""
            for kws in (TARGET_COLS.get("client"), TARGET_COLS.get("debtor"),
                        TARGET_COLS.get("case_no")):
                letter = find_col_in(hmap, kws or [])
                if letter and str(vals.get(letter, "")).strip():
                    row_key = str(vals.get(letter, "")).strip()
                    break
            for letter, d in (cmap or {}).items():
                items.append({
                    "sheet": name, "row": int(rkey), "letter": letter,
                    "header": hmap.get(letter, letter),
                    "old": d.get("old", ""), "new": d.get("new", ""),
                    "src": d.get("src", "manual"), "time": d.get("time", ""),
                    "row_key": row_key,
                })
    items.sort(key=lambda x: (x["sheet"], x["row"], col_index(x["letter"])))
    return {"count": len(items), "items": items}


def _search_core_fields(vals, hmap):
    """提取搜索结果的核心识别字段，便于在列表里区分同一客户的多个案件。

    覆盖立案到判决的关键环节（法院、案号、各阶段日期）与责任人，
    找不到的列自动跳过，不会出现空字段。

    Args:
        vals: 该行单元格字典 {列字母: 值}，已合并待上传的新值。
        hmap: 列字母到展示名的映射。

    Returns:
        list[dict]: 形如 [{"label": "债务人", "value": "张××"}]，只含有值的字段。
    """
    wanted = (
        ("债务人", TARGET_COLS.get("debtor")),
        ("金额", TARGET_COLS.get("amount")),
        ("法院", TARGET_COLS.get("court")),
        ("案号", TARGET_COLS.get("case_no")),
        ("立案", TARGET_COLS.get("filing_date")),
        ("缴费", ["缴纳诉讼费", "缴费时间"]),
        ("开庭", TARGET_COLS.get("hearing")),
        ("判决", ["判决/调解", "判决日", "判决日期", "判决调解日"]),
        ("管户经理", ["管户经理", "管护经理"]),
        ("业务经理", ["业务经理"]),
    )
    core = []
    for label, keys in wanted:
        letter = find_col_in(hmap, keys or [])
        if not letter:
            continue
        value = re.sub(r"\s+", " ", str(vals.get(letter, ""))).strip()
        if value:
            # 去掉 Excel 日期带出来的零点时间，如「2026/11/6 0:00」
            value = re.sub(r"\s+0{1,2}:0{1,2}(?::0{1,2})?$", "", value)
            core.append({"label": label, "value": value})
    return core


# 右键「业务信息」卡片：标准字段 → 展示名 + 表头关键字（只展示有值的字段，空值整行不出现）
ROW_INFO_FIELDS = (
    ("client_name", "客户名称", ["客户名称"]),
    ("debtor_name", "债务人", ["债务人名称", "债务人"]),
    ("amount", "债权金额", ["欠款金额", "债权金额", "欠款总额", "标的额"]),
    ("case_no", "案号", ["案件号", "案号"]),
    ("filing_date", "立案时间", ["立案提交日期", "线上立案时间"]),
    ("court", "受理法院", ["立案法院", "受理法院"]),
    ("filing_pass_date", "立案通过时间", ["立案通过时间", "通过时间"]),
    ("mail_date", "邮寄时间", ["材料邮寄时间", "邮寄时间"]),
    ("tracking_no", "邮寄单号", ["邮寄单号", "快递单号"]),
    ("fee_date", "缴费时间", ["缴纳诉讼费", "缴费时间"]),
    ("hearing_date", "开庭时间", ["开庭时间"]),
    ("judgment_date", "判决/调解日", ["判决/调解", "判决日期", "判决调解日", "判决日"]),
    ("judgment_result", "判决结果", ["判决结果"]),
    ("effective_date", "判决生效时间", ["判决生效日", "判决书生效时间", "判决生效时间", "生效时间"]),
)


def _letter_by_header(headers, title):
    """按配置里的表头名找出对应列字母（忽略表头里的责任人后缀）。

    Args:
        headers: 子表表头列表，元素含 letter/title/display。
        title: 配置里保存的表头名，如「材料邮寄时间----小乐」。

    Returns:
        str: 列字母；找不到返回空串。
    """
    want = clean_header(title)
    if not want:
        return ""
    for h in headers or []:
        if clean_header(h.get("title")) == want or (h.get("display") or "").strip() == want:
            return h.get("letter") or ""
    return ""


def _field_letters(sheet_name, headers):
    """解析子表各标准字段对应的列字母（业务卡片与重要事项提醒共用）。

    优先按「设置 → 列映射」配置的表头名定位，未配置时用表头关键字兜底；
    展示名（已去掉责任人后缀）优先匹配，再回退原始表头名，兼容「判决日→判决/调解日」这类差异。

    Args:
        sheet_name: 业务子表名。
        headers: 子表表头列表，元素含 letter/title/display。

    Returns:
        dict: {标准字段: 列字母}，未找到的字段不出现在结果中。
    """
    mapping = (CONFIG.get("mappings") or {}).get(sheet_name) or {}
    hmap_disp = {h.get("letter"): (h.get("display") or clean_header(h.get("title")) or h.get("letter"))
                 for h in headers if h.get("letter")}
    hmap_title = {h.get("letter"): clean_header(h.get("title"))
                  for h in headers if h.get("letter")}
    out = {}
    for field, _label, keywords in ROW_INFO_FIELDS:
        letter = _letter_by_header(headers, mapping.get(field))
        if not letter:
            letter = find_col_in(hmap_disp, keywords) or find_col_in(hmap_title, keywords)
        if letter:
            out[field] = letter
    return out


def _row_values(cache, sheet_name, row_no):
    """取某行的单元格值，并把未上传的本地修改合并进来（与界面所见一致）。

    Args:
        cache: 本地表格快照（_load_sheet_cache 的返回值）。
        sheet_name: 业务子表名。
        row_no: 表格行号（1 基）。

    Returns:
        dict: {列字母: 值}
    """
    entry = (cache.get("sheets") or {}).get(sheet_name) or {}
    vals = dict((entry.get("rows") or {}).get(str(row_no)) or {})
    dirty_row = ((cache.get("dirty") or {}).get(sheet_name) or {}).get(str(row_no)) or {}
    for letter, d in dirty_row.items():
        vals[letter] = d.get("new", "")
    return vals


def local_row_info(sheet_name, row_no):
    """汇总某一行的业务信息，供右键卡片展示、复制或截屏给客户。

    只返回有值的字段：没有填写内容的字段整行不出现，避免客户误以为资料缺失。

    Args:
        sheet_name: 业务子表名。
        row_no: 表格行号（1 基，与界面「行」列一致）。

    Returns:
        dict: {"sheet", "row", "fields": [{"label", "value", "letter"}], "count"}
    """
    cache = _load_sheet_cache()
    entry = (cache.get("sheets") or {}).get(sheet_name) or {}
    headers = entry.get("headers") or []
    letters = _field_letters(sheet_name, headers)
    vals = _row_values(cache, sheet_name, row_no)
    fields = []
    used = set()
    for field, label, _keywords in ROW_INFO_FIELDS:
        letter = letters.get(field, "")
        if not letter or letter in used:
            continue
        value = re.sub(r"\s+", " ", str(vals.get(letter, "") or "")).strip()
        if not value:
            continue
        used.add(letter)
        fields.append({"label": label, "value": value, "letter": letter})
    return {"sheet": sheet_name, "row": row_no, "fields": fields, "count": len(fields)}


# 重要事项提醒规则：base=上一环节（已发生的时间），target=下一环节（仍为空才提醒）
REMIND_RULES = {
    "filing": {"label": "立案结果核查", "base_label": "立案时间",
               "base": ["filing_date"], "target": ["filing_pass_date"],
               "text": "立案 %d 天未通过，请核查"},
    "mail": {"label": "邮寄超期", "base_label": "立案通过",
             "base": ["filing_pass_date"], "target": ["mail_date", "tracking_no"],
             "text": "立案通过 %d 天未邮寄"},
    "fee": {"label": "诉讼费超期", "base_label": "邮寄时间",
            "base": ["mail_date"], "target": ["fee_date"],
            "text": "已邮寄 %d 天未缴诉讼费"},
    "hearing": {"label": "开庭排期", "base_label": "缴费时间",
                "base": ["fee_date"], "target": ["hearing_date"],
                "text": "缴费 %d 天未排庭"},
    "judgment": {"label": "判决跟进", "base_label": "开庭时间",
                 "base": ["hearing_date"], "target": ["judgment_date", "effective_date"],
                 "text": "开庭 %d 天未出判决"},
}
REMIND_RULE_ORDER = ("filing", "mail", "fee", "hearing", "judgment")
REMIND_MAX_ITEMS = 1000   # 单次最多返回条数，防极端数据把响应撑爆
REMIND_BAD_SAMPLES = 8    # 日期录错行的提示条数上限


def local_remind_list():
    """计算「重要事项」提醒：上一环节已过 X 天、下一环节仍为空的行。

    口径（已与用户确认）：
    1. 只提醒真正待办的事——下一环节任一字段已填就自动消警；
    2. 基准日期为空则跳过（没立案不提醒邮寄），避免全表飘红；
    3. 按自然日计算，超出配置天数才提醒；已忽略的条目在基准日期变化后自动恢复。

    Returns:
        dict: {"enabled", "color_rows", "today", "count", "items": [...],
               "rule_counts": 各规则件数, "truncated": 是否超上限, "bad_dates": 日期录错行样例}
    """
    cfg = CONFIG.get("remind") or {}
    color_rows = bool(cfg.get("color_rows", True))
    today = datetime.date.today()
    if not cfg.get("enabled", True):
        return {"enabled": False, "color_rows": color_rows,
                "today": today.strftime("%Y-%m-%d"), "count": 0, "items": [],
                "rule_counts": {k: 0 for k in REMIND_RULE_ORDER},
                "truncated": False, "bad_dates": []}
    cache = _load_sheet_cache()
    ignore = set(str(x) for x in (cfg.get("ignore") or []))
    rules_cfg = cfg.get("rules") or {}
    items = []
    bad_dates = []   # 日期明显录错的行（如 20206.8.07 被解析成 0206 年），不参与提醒但要提示用户修数
    for sheet_name in cfg.get("sheets") or []:
        entry = (cache.get("sheets") or {}).get(sheet_name) or {}
        headers = entry.get("headers") or []
        letters = _field_letters(sheet_name, headers)
        client_l = letters.get("client_name", "")
        debtor_l = letters.get("debtor_name", "")
        for row_key in (entry.get("rows") or {}):
            vals = _row_values(cache, sheet_name, row_key)
            for rule_key in REMIND_RULE_ORDER:
                rule = REMIND_RULES[rule_key]
                conf = rules_cfg.get(rule_key) or {}
                if not conf.get("on", True):
                    continue
                try:
                    days_limit = max(0, int(conf.get("days", 7)))
                except (TypeError, ValueError):
                    days_limit = 7
                base_letter = next((letters[f] for f in rule["base"] if letters.get(f)), "")
                if not base_letter:
                    continue
                base_raw = str(vals.get(base_letter, "") or "").strip()
                base_date = _parse_date_like(base_raw)
                if not base_date:
                    continue
                # 年份明显错误的（如把 2026 录成 20206、或纯数字被当成 Excel 序列号）跳过，
                # 否则会算出几十万天的离谱逾期，反而把真正要办的事淹掉
                if base_date.year < 2000:
                    if len(bad_dates) < REMIND_BAD_SAMPLES:
                        bad_dates.append("%s 第%s行 %s「%s」" % (
                            sheet_name, row_key, rule["base_label"], base_raw))
                    continue
                # 下一环节任一字段已填 → 不再提醒（自动消警）
                if any(str(vals.get(letters[t], "") or "").strip()
                       for t in rule["target"] if letters.get(t)):
                    continue
                over = (today - base_date).days
                if over <= days_limit:
                    continue
                try:
                    row_no = int(row_key)
                except (TypeError, ValueError):
                    continue
                ignore_key = "%s|%d|%s|%s" % (sheet_name, row_no, rule_key, base_raw)
                if ignore_key in ignore:
                    continue
                items.append({
                    "key": ignore_key,
                    "sheet": sheet_name,
                    "row": row_no,
                    "rule": rule_key,
                    "label": rule["label"],
                    "base_label": rule["base_label"],
                    "base_date": base_date.strftime("%Y-%m-%d"),
                    "client": str(vals.get(client_l, "") or "").strip() if client_l else "",
                    "debtor": str(vals.get(debtor_l, "") or "").strip() if debtor_l else "",
                    "days": over,
                    "over": over - days_limit,
                    "text": rule["text"] % over,
                })
    items.sort(key=lambda it: (-it["days"], it["sheet"], it["row"]))
    rule_counts = {k: 0 for k in REMIND_RULE_ORDER}
    for it in items:
        rule_counts[it["rule"]] += 1
    return {"enabled": True, "color_rows": color_rows,
            "today": today.strftime("%Y-%m-%d"),
            "count": len(items), "items": items[:REMIND_MAX_ITEMS],
            "rule_counts": rule_counts,
            "truncated": len(items) > REMIND_MAX_ITEMS,
            "bad_dates": bad_dates}


def _remind_save(req):
    """保存提醒设置（总开关、行标色、各规则开关与天数）。

    Args:
        req: 请求体，形如 {"enabled": True, "color_rows": True, "rules": {"filing": {"on": True, "days": 7}}}。

    Returns:
        dict: {"ok": True, "remind": 最新提醒列表}
    """
    cfg = CONFIG.get("remind")
    if not isinstance(cfg, dict):
        cfg = CONFIG["remind"] = copy.deepcopy(DEFAULT_CONFIG["remind"])
    cfg["enabled"] = bool(req.get("enabled", True))
    cfg["color_rows"] = bool(req.get("color_rows", True))
    rules_in = req.get("rules") or {}
    rules_cfg = cfg.get("rules")
    if not isinstance(rules_cfg, dict):
        rules_cfg = cfg["rules"] = {}
    for rule_key in REMIND_RULE_ORDER:
        conf = rules_cfg.get(rule_key)
        if not isinstance(conf, dict):
            conf = rules_cfg[rule_key] = {}
        item = rules_in.get(rule_key) or {}
        conf["on"] = bool(item.get("on", conf.get("on", True)))
        try:
            conf["days"] = min(365, max(0, int(item.get("days", conf.get("days", 7)))))
        except (TypeError, ValueError):
            conf["days"] = int(conf.get("days", 7))
    save_config()
    return {"ok": True, "remind": local_remind_list()}


def _remind_ignore(req):
    """忽略一条提醒；该行基准日期变化后自动恢复提醒。

    Args:
        req: 请求体，形如 {"key": "主表|12|filing|2026.11.20"}。

    Returns:
        dict: {"ok": True, "remind": 最新提醒列表}
    """
    key = str(req.get("key") or "").strip()
    if not key:
        return {"ok": False, "error": "缺少忽略标识"}
    cfg = CONFIG.get("remind")
    if not isinstance(cfg, dict):
        cfg = CONFIG["remind"] = copy.deepcopy(DEFAULT_CONFIG["remind"])
    ignore = cfg.get("ignore")
    if not isinstance(ignore, list):
        ignore = cfg["ignore"] = []
    if key not in ignore:
        ignore.append(key)
    # 只保留最近 500 条，避免配置无限膨胀
    cfg["ignore"] = ignore[-500:]
    save_config()
    return {"ok": True, "remind": local_remind_list()}


def local_search(keyword, limit=300):
    """跨全部子表（整个工作簿）检索关键字。

    Args:
        keyword: 搜索词，去空白后不区分大小写做子串匹配。
        limit: 最多返回的命中行数，超出时标记 truncated。

    Returns:
        {"keyword": 原搜索词, "count": 命中行数, "truncated": 是否截断,
         "sheets": [{"name": 子表名, "items": [{row,row_key,hits,hit_count}]}]}。
    """
    kw = re.sub(r"\s+", "", keyword or "").lower()
    if not kw:
        return {"keyword": keyword or "", "count": 0, "truncated": False, "sheets": []}
    cache = _load_sheet_cache()
    sheets = cache.get("sheets") or {}
    dirty = cache.get("dirty") or {}
    result = []
    total = 0
    truncated = False
    for name, entry in sheets.items():
        headers = entry.get("headers") or []
        # 展示名优先用 display（去掉归属人后缀），避免出现「立案法院---某某」
        hmap = {h["letter"]: (h.get("display") or clean_header(h.get("title")) or h["letter"])
                for h in headers}
        rows = entry.get("rows") or {}
        sheet_dirty = dirty.get(name) or {}
        items = []
        for rkey in sorted(rows, key=lambda x: int(x)):
            vals = dict(rows.get(rkey) or {})
            # 待上传的新值也要参与搜索
            for letter, d in (sheet_dirty.get(rkey) or {}).items():
                vals[letter] = d.get("new", "")
            hits = []
            for letter, value in vals.items():
                if kw in re.sub(r"\s+", "", str(value)).lower():
                    hits.append({"letter": letter, "header": hmap.get(letter, letter),
                                 "value": str(value)})
            if not hits:
                continue
            # 定位用关键字：优先客户名称 / 债务人名称 / 案号
            row_key = ""
            for kws in (TARGET_COLS.get("client"), TARGET_COLS.get("debtor"),
                        TARGET_COLS.get("case_no")):
                letter = find_col_in(hmap, kws or [])
                if letter and str(vals.get(letter, "")).strip():
                    row_key = str(vals.get(letter, "")).strip()
                    break
            items.append({"row": int(rkey), "row_key": row_key,
                          "core": _search_core_fields(vals, hmap),
                          "hits": hits[:3], "hit_count": len(hits)})
            total += 1
            if total >= limit:
                truncated = True
                break
        if items:
            result.append({"name": name, "items": items})
        if truncated:
            break
    return {"keyword": keyword, "count": total, "truncated": truncated,
            "sheets": result}


def _ensure_local_row(sheet_name, row_no):
    """确保本地快照包含该子表与目标行，缺失时自动同步一次（只读）。"""
    if not sheet_name:
        raise RuntimeError("缺少目标子表名称")
    rkey = str(int(row_no))
    entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name)
    if entry and rkey in (entry.get("rows") or {}):
        return
    sync_local_sheets([sheet_name])
    entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name)
    if not entry:
        raise RuntimeError("自动同步后仍没有该子表")
    if rkey not in (entry.get("rows") or {}):
        raise RuntimeError("本地快照中没有第 %d 行，请先在「本地表格」页同步" % int(row_no))


def _local_row_values(sheet_name, row_no):
    """读取本地快照中某一行的当前值（已含待上传的新值）。"""
    entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name) or {}
    return (entry.get("rows") or {}).get(str(int(row_no))) or {}


_CONTEXT_COLS = (
    ("client", ("客户名称", "债权人", "委托人", "委托方")),
    ("debtor", ("债务人", "被执行人", "借款人")),
    ("amount", ("欠款金额", "债权金额", "欠款总额", "标的额", "金额", "欠款")),
    ("court", ("立案法院", "受理法院", "法院")),
    ("case_no", ("案号", "案件号")),
)


def _row_context(entry, row_no):
    """取该行用于上传前核对的关键信息（客户/债务人/金额/法院/案号）。

    Args:
        entry: 子表本地快照，含 headers 与 rows。
        row_no: 行号。

    Returns:
        dict: 字段键到该行文本值，仅包含非空字段。
    """
    headers = entry.get("headers") or []
    hmap = {h["letter"]: (h.get("display") or clean_header(h.get("title")) or h["letter"])
            for h in headers}
    vals = (entry.get("rows") or {}).get(str(int(row_no))) or {}
    ctx = {}
    for key, keywords in _CONTEXT_COLS:
        for kw in keywords:
            letter = find_col_in(hmap, [kw])
            if not letter:
                continue
            text = str(vals.get(letter, "") or "").strip()
            if text:
                ctx[key] = text
                break
    return ctx


def _cmp_text(field, a, b):
    """比较两个单元格值是否一致；日期字段容忍不同写法。"""
    if field in _DATE_FIELD_KEYS:
        try:
            if values_equal(field, a, b):
                return True
        except Exception:
            pass
    return str(a or "").strip() == str(b or "").strip()


def local_upload(dry_run=True, overwrite=None, include=None):
    # 上传与同步互斥，避免同时读写本地快照
    with _SYNC_LOCK:
        return _local_upload_impl(dry_run, overwrite, include)


def _local_upload_impl(dry_run=True, overwrite=None, include=None):
    """把本地修改批量回写线上。

    先按连续行分组，回读目标矩形区域，和修改前的旧值比对：
    线上被别人改过的格子记为冲突，交前端逐格确认；其余格子用 batchset 一次写入。
    """
    if _storage_mode() == "crm":
        return _crm_upload_impl(dry_run, overwrite, include)
    overwrite = set(overwrite or [])
    # 勾选上传：只处理 include 中的格子，未勾选的继续留在本地待上传
    picked_ids = {str(x) for x in (include or [])}
    cache = _load_sheet_cache()
    dirty_all = cache.get("dirty") or {}
    conflicts, written, errors, changes = [], 0, [], []
    skipped_locked, batch_cells, drift_rows = 0, [], []
    lock_on = bool((CONFIG.get("local_table") or {}).get("lock_unfilled"))
    owner_on = bool(((CONFIG.get("permissions") or {}).get("owner") or {}).get("enabled"))
    for sheet_name in list(dirty_all.keys()):
        entry = (cache.get("sheets") or {}).get(sheet_name)
        if not entry:
            continue
        editable = local_editable_letters(sheet_name, entry.get("headers") or [])
        mapped = _mapped_letters(sheet_name, entry.get("headers") or []) if (lock_on or owner_on) else set()
        cell_map, fields = {}, {}
        for rkey, cmap in (dirty_all.get(sheet_name) or {}).items():
            # 行锁定开启时，锁定行上的待上传修改一并跳过（不上传）
            if _row_locked(sheet_name, entry, rkey, mapped):
                skipped_locked += sum(1 for l in (cmap or {}) if l in editable)
                continue
            for letter, d in (cmap or {}).items():
                if letter not in editable:
                    continue
                cid = "%s|%s|%s" % (sheet_name, rkey, letter)
                # 只上传用户在核对清单里勾选的格子
                if picked_ids and cid not in picked_ids:
                    continue
                cell_map[(int(rkey), letter)] = d
                fields[letter] = editable[letter]
                changes.append({"sheet": sheet_name, "row": int(rkey),
                                "letter": letter, "id": cid,
                                "header": _header_of(entry, letter),
                                "old": d.get("old", ""), "new": d.get("new", "")})
        if not cell_map:
            continue
        # 连续行合并成段（间隔 8 行内并入，减少请求次数），单段不超过 4500 格
        row_nos = sorted({r for r, _ in cell_map})
        groups, cur = [], [row_nos[0]]
        for rno in row_nos[1:]:
            if rno - cur[-1] <= 8:
                cur.append(rno)
            else:
                groups.append(cur)
                cur = [rno]
        groups.append(cur)
        for rows_group in groups:
            group = [k for k in cell_map if k[0] in rows_group]
            letters = sorted({l for _, l in group}, key=col_index)
            lo, hi = col_index(letters[0]), col_index(letters[-1])
            r_lo, r_hi = min(rows_group), max(rows_group)
            if (r_hi - r_lo + 1) * (hi - lo + 1) > 4500:
                # 拆成按行的单段，保证不超过 batchset 上限
                for rno in rows_group:
                    sub = [k for k in group if k[0] == rno]
                    if sub:
                        res = _upload_group(sheet_name, entry, sub, fields,
                                            dry_run, overwrite, cache)
                        written += res["written"]
                        conflicts += res["conflicts"]
                        errors += res["errors"]
                        drift_rows += res.get("drift") or []
                        batch_cells += [{"sheet": sheet_name, **c}
                                        for c in res.get("cells", [])]
                continue
            res = _upload_group(sheet_name, entry, group, fields,
                                dry_run, overwrite, cache)
            written += res["written"]
            conflicts += res["conflicts"]
            errors += res["errors"]
            drift_rows += res.get("drift") or []
            batch_cells += [{"sheet": sheet_name, **c} for c in res.get("cells", [])]
    # 为核对清单补充行上下文（客户/债务人/金额/法院/案号），同一行只计算一次
    ctx_memo = {}
    for item in changes + conflicts:
        memo_key = (item["sheet"], item["row"])
        if memo_key not in ctx_memo:
            row_entry = (cache.get("sheets") or {}).get(item["sheet"]) or {}
            ctx_memo[memo_key] = _row_context(row_entry, item["row"])
        item["ctx"] = ctx_memo[memo_key]
    if drift_rows:
        # 行已漂移的格子不参与本次上传，也不出现在核对清单里
        drifted = {(d["sheet"], d["row"]) for d in drift_rows}
        changes = [c for c in changes if (c["sheet"], c["row"]) not in drifted]
    if not dry_run:
        # 成功写入的批次记入历史，供「错传回拨」恢复
        if batch_cells:
            hist = cache.setdefault("history", [])
            # 每次上传分配稳定批次 id：前端回拨按 id 定位，避免列表位置变化后错拨
            batch_id = "B%d%s" % (int(time.time() * 1000), os.urandom(2).hex())
            hist.insert(0, {"id": batch_id, "time": _now(), "cells": batch_cells})
            del hist[30:]
        _save_sheet_cache(cache)
    return {"ok": True, "dry_run": dry_run, "written": written,
            "conflicts": conflicts, "errors": errors, "changes": changes,
            "skipped_locked": skipped_locked, "drift_rows": drift_rows,
            "pending": sum(len(v or {}) for rows in dirty_all.values()
                           for v in (rows or {}).values())}


def _upload_group(sheet_name, entry, group, fields, dry_run, overwrite, cache):
    """写入一组格子：回读线上 → 冲突/行漂移判定 → 只对改动格所在矩形执行 batchset。"""
    sheet_id = entry["sheet_id"]
    rows_group = sorted({r for r, _ in group})
    letters = sorted({l for _, l in group}, key=col_index)
    r_lo, r_hi = min(rows_group), max(rows_group)
    c_lo, c_hi = letters[0], letters[-1]
    rng = "%s%d:%s%d" % (c_lo, r_lo, c_hi, r_hi)
    try:
        grid = _parse_csv_records(cells_get_csv(sheet_id, rng))
    except Exception as e:
        return {"written": 0, "conflicts": [],
                "errors": [{"sheet": sheet_name, "error": "回读线上失败：%s" % str(e)[:120]}]}
    width = col_index(c_hi) - col_index(c_lo) + 1
    rows_n = r_hi - r_lo + 1
    table = []
    for i in range(rows_n):
        rec = grid[i] if i < len(grid) else []
        rec = list(rec) + [""] * (width - len(rec))
        table.append(rec[:width] if width else [])
    dirty = (cache.get("dirty") or {}).get(sheet_name) or {}
    conflicts, to_write, noop = [], {}, []
    for key in group:
        rno, letter = key
        d = dirty.get(str(rno), {}).get(letter)
        if not d:
            continue
        row_vals = table[rno - r_lo] if 0 <= rno - r_lo < len(table) else []
        idx = col_index(letter) - col_index(c_lo)
        remote = row_vals[idx] if 0 <= idx < len(row_vals) else ""
        field = fields.get(letter, "")
        new = d.get("new", "")
        if _cmp_text(field, new, remote):
            noop.append((rno, letter, new))
            continue
        if not _cmp_text(field, d.get("old", ""), remote):
            cid = "%s|%d|%s" % (sheet_name, rno, letter)
            conflicts.append({"sheet": sheet_name, "row": rno, "letter": letter,
                              "header": _header_of(entry, letter),
                              "old": d.get("old", ""), "remote": remote, "new": new,
                              "id": cid, "selected": cid in overwrite})
            if cid not in overwrite:
                continue
        to_write[(rno, letter)] = new
    if dry_run:
        # 预检同样做行漂移校验，让用户在核对清单里提前看到
        return {"written": 0, "conflicts": conflicts, "errors": [],
                "drift": _check_row_drift(sheet_name, entry, rows_group, to_write, cache)}
    # 线上已是目标值的修改直接清掉，避免“上传”后一直显示待上传
    for rno, letter, expect_new in noop:
        cmap = dirty.get(str(rno)) or {}
        cur = cmap.get(letter)
        # 回读期间用户可能又改了这格：只有仍等于本次判定值时才能清理
        if cur is None or cur.get("new") != expect_new:
            continue
        cmap.pop(letter, None)
        if not cmap:
            dirty.pop(str(rno), None)
    if not to_write:
        return {"written": 0, "conflicts": conflicts, "errors": [], "drift": []}
    # 行漂移校验：线上被插入/删除行后，行号会错位到别的案件上
    drift = _check_row_drift(sheet_name, entry, rows_group, to_write, cache)
    if drift:
        for rno in {d["row"] for d in drift}:
            for k in [k for k in to_write if k[0] == rno]:
                to_write.pop(k, None)
    if not to_write:
        return {"written": 0, "conflicts": conflicts, "errors": [], "drift": drift}
    # 只写真正改动的格子：按「行 → 连续列段」切矩形，避免把未修改的格子
    # （可能是公式）整片回写，也缩小覆盖他人并发修改的时间窗口
    rects = {}
    for rno in sorted({r for r, _ in to_write}):
        ls = sorted([l for (r, l) in to_write if r == rno], key=col_index)
        start = prev = ls[0]
        for l in ls[1:]:
            if col_index(l) == col_index(prev) + 1:
                prev = l
                continue
            rects.setdefault((start, prev), []).append(rno)
            start = prev = l
        rects.setdefault((start, prev), []).append(rno)
    written, errors, cells = 0, [], []
    for (run_lo, run_hi), rnos in rects.items():
        lo_i, hi_i = col_index(run_lo), col_index(run_hi)
        run_letters = [l for l in letters if lo_i <= col_index(l) <= hi_i]
        for chunk in _chunk_rows_by_size(sorted(rnos), run_letters, to_write):
            r0, r1 = chunk[0], chunk[-1]
            rng2 = "%s%d:%s%d" % (run_lo, r0, run_hi, r1)
            out = [[to_write.get((rno, l), "") for l in run_letters] for rno in chunk]
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(out)
            try:
                run_cli({"docid": CONFIG["docid"], "sheet": sheet_id, "range": rng2,
                         "csv_data": buf.getvalue(), "verify": True}, "sheet cells batchset")
            except Exception as e:
                errors.append({"sheet": sheet_name, "range": rng2, "error": str(e)[:200]})
                continue
            for rno in chunk:
                for letter in run_letters:
                    if (rno, letter) not in to_write:
                        continue
                    val = to_write[(rno, letter)]
                    rows_cache = entry.setdefault("rows", {}).setdefault(str(rno), {})
                    if val:
                        rows_cache[letter] = val
                    else:
                        rows_cache.pop(letter, None)
                    # 只清理与本批次写入值一致的队列项：CLI 执行期间用户可能又改了这格，
                    # 无条件清理会把新改动连同脏标记一起丢掉（表现为“改了但没上传”）
                    cur_map = (cache.get("dirty") or {}).get(sheet_name) or {}
                    cur = (cur_map.get(str(rno)) or {}).get(letter)
                    if cur is not None and cur.get("new") == val:
                        cmap = cur_map.get(str(rno)) or {}
                        cmap.pop(letter, None)
                        if cmap:
                            cur_map[str(rno)] = cmap
                        else:
                            cur_map.pop(str(rno), None)
                    elif cur is not None:
                        # 上传期间被重新编辑：保留新改动，并把比对基准更新为刚写入线上
                        # 的值，否则下一轮预检会把这一格误报成“线上被他人改过”
                        cur["old"] = val
                    try:
                        audit_write(sheet_name, rno, fields.get(letter, letter),
                                    "LOCAL_UPLOAD", "%s=%s" % (letter, val))
                    except Exception:
                        pass
                    # 记录写入前的线上值，供「按批次回拨」恢复
                    idx = col_index(letter) - col_index(c_lo)
                    prev = table[rno - r_lo][idx] if (0 <= rno - r_lo < rows_n and 0 <= idx < width) else ""
                    cells.append({"row": rno, "letter": letter, "prev": prev, "new": val})
                    written += 1
    if not (cache.get("dirty") or {}).get(sheet_name):
        cache.get("dirty", {}).pop(sheet_name, None)
    return {"written": written, "conflicts": conflicts, "errors": errors,
            "cells": cells, "drift": drift}


def _chunk_rows_by_size(rows, run_letters, to_write):
    """按行连续性 + 估算字符数切块，避免 batchset 范围与数据行数不一致。

    行列不连续时必须拆成多块：batchset 的 range 是矩形，若把 100、105 两行
    合进 Q100:Q105，接口会收到 6 行范围却只有 2 行数据，可能写错行。
    """
    limit = _cli_payload_limit()
    chunks, cur, chars = [], [], 0
    for rno in rows:
        cost = sum(len(str(to_write.get((rno, l), ""))) + 6 for l in run_letters)
        if cur and (rno != cur[-1] + 1 or chars + cost > limit):
            chunks.append(cur)
            cur, chars = [], 0
        cur.append(rno)
        chars += cost
        if len(cur) * max(len(run_letters), 1) >= 4000:
            chunks.append(cur)
            cur, chars = [], 0
    if cur:
        chunks.append(cur)
    return chunks


def _batchset_cells(sheet_id, to_write, letters):
    """把改动格按连续矩形写入线上，返回 (写入格数, 错误列表)。

    Args:
        sheet_id: 子表 ID。
        to_write: {(行号, 列字母): 目标值}。
        letters: 本批次涉及的列字母，用于限定矩形列范围。

    Returns:
        tuple: (written, errors, written_keys)，errors 元素含 range/error；
        written_keys 为确实写入成功的 {(行号, 列字母)} 集合。
    """
    rects = {}
    for rno in sorted({r for r, _ in to_write}):
        ls = sorted([l for (r, l) in to_write if r == rno], key=col_index)
        start = prev = ls[0]
        for l in ls[1:]:
            if col_index(l) == col_index(prev) + 1:
                prev = l
                continue
            rects.setdefault((start, prev), []).append(rno)
            start = prev = l
        rects.setdefault((start, prev), []).append(rno)
    written, errors, written_keys = 0, [], []
    for (run_lo, run_hi), rnos in rects.items():
        lo_i, hi_i = col_index(run_lo), col_index(run_hi)
        run_letters = [l for l in letters if lo_i <= col_index(l) <= hi_i]
        for chunk in _chunk_rows_by_size(sorted(rnos), run_letters, to_write):
            r0, r1 = chunk[0], chunk[-1]
            rng = "%s%d:%s%d" % (run_lo, r0, run_hi, r1)
            out = [[to_write.get((rno, l), "") for l in run_letters] for rno in chunk]
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(out)
            try:
                run_cli({"docid": CONFIG["docid"], "sheet": sheet_id, "range": rng,
                         "csv_data": buf.getvalue(), "verify": True}, "sheet cells batchset")
            except Exception as e:
                errors.append({"range": rng, "error": str(e)[:200]})
                continue
            keys = [(rno, l) for rno in chunk for l in run_letters if (rno, l) in to_write]
            written_keys.extend(keys)
            written += len(keys)
    return written, errors, written_keys


def _cli_payload_limit():
    _, use_shell = _cli_cmd("")
    return (CLI_MAX_PAYLOAD_CHARS_SHELL if use_shell else CLI_MAX_PAYLOAD_CHARS) - 1500


_KEY_FIELD_COLS = (
    ("client_name", ("客户名称", "债权人", "委托方", "委托人")),
    ("debtor_name", ("债务人名称", "债务人", "被执行人")),
    ("case_no", ("案号", "案件号")),
)


def _key_letters(sheet_name, headers):
    """匹配键（客户/债务人/案号）对应的列字母，用于上传前的行漂移校验。

    优先用设置页显式配置的 mappings[子表][字段]，未配置时按表头关键字
    （客户/债权人、债务人、案号）自动定位，避免防护在真实配置下空转。
    """
    hmap = {h.get("letter"): (h.get("display") or h.get("title", ""))
            for h in (headers or [])}
    mapping = (CONFIG.get("mappings") or {}).get(sheet_name) or {}
    out = {}
    for field, keywords in _KEY_FIELD_COLS:
        header = mapping.get(field)
        letter = find_col_in(hmap, [header]) if header else None
        if not letter:
            letter = find_col_in(hmap, list(keywords))
        if letter:
            out[field] = letter
    return out


def _check_row_drift(sheet_name, entry, rows_group, to_write, cache=None):
    """上传前复核匹配键：线上该行的客户/债务人/案号与本地不一致即视为行漂移。

    典型场景是有人在线上插行/删行，导致本地行号指向了另一个案件；此时即使被修改
    的格子旧值为空、回读比对不出变化，也会被拦下，避免把数据写到别人的行上。

    比对基准取「本地认为线上现在的值」：待上传队列里的格子用入队时记录的 old
    （真正最后见过的线上值），未改动的格子用快照值。这样用户自己改了客户/债务人/
    案号列不会被误判成行漂移。
    """
    letters = _key_letters(sheet_name, entry.get("headers") or [])
    if not letters or not to_write:
        return []
    sheet_id = entry.get("sheet_id", "")
    cached_rows = entry.get("rows") or {}
    if cache is None:
        cache = _load_sheet_cache()
    dirty_map = (cache.get("dirty") or {}).get(sheet_name) or {}
    rows = sorted({r for r, _ in to_write})

    def _expect(r, letter):
        """本地认为的线上现值：优先用待上传队列里的 old。"""
        d = (dirty_map.get(str(r)) or {}).get(letter) or {}
        old = d.get("old")
        value = old if old is not None else (cached_rows.get(str(r)) or {}).get(letter, "")
        return str(value or "").strip()

    online = {}
    for field, letter in letters.items():
        need = [r for r in rows if _expect(r, letter)]
        if not need:
            continue
        lo_r, hi_r = min(need), max(need)
        try:
            vals = _parse_csv_records(
                cells_get_csv(sheet_id, "%s%d:%s%d" % (letter, lo_r, letter, hi_r)))
        except Exception:
            continue  # 读不到就不阻断上传，仍由原回读冲突判定兜底
        for i, r in enumerate(range(lo_r, hi_r + 1)):
            rec = vals[i] if i < len(vals) else []
            online[(r, letter)] = rec[0] if rec else ""
    drift = []
    for r in rows:
        for field, letter in letters.items():
            expect = _expect(r, letter)
            if not expect or (r, letter) not in online:
                continue
            remote = str(online[(r, letter)]).strip()
            if remote != expect:
                drift.append({"sheet": sheet_name, "row": r,
                              "field": STD_FIELD_LABELS.get(field, field),
                              "expect": expect, "remote": remote})
                break
    return drift


def _header_of(entry, letter):
    for h in entry.get("headers") or []:
        if h.get("letter") == letter:
            return h.get("title", "")
    return ""


def local_history():
    """上传历史批次列表（新在上），供回拨界面选择。"""
    cache = _load_sheet_cache()
    hist = cache.get("history") or []
    out = []
    for i, batch in enumerate(hist):
        per_sheet = {}
        for c in batch.get("cells") or []:
            per_sheet[c.get("sheet", "")] = per_sheet.get(c.get("sheet", ""), 0) + 1
        out.append({"index": i, "id": batch.get("id") or "",
                    "time": batch.get("time", ""),
                    "count": len(batch.get("cells") or []),
                    "sheets": [{"sheet": s, "count": n} for s, n in per_sheet.items()]})
    return {"history": out}


def local_rollback(index=0, overwrite=None, batch_id=""):
    """把某个上传批次写回前的线上值恢复回去（错传回拨）。

    优先按 batch_id 定位批次（列表位置会因新上传而变），未提供时兼容 index。
    每个格子先回读线上当前值：仍是本批次写入的值才回拨；
    线上已被他人改动的格子记为冲突，由用户确认是否强制恢复。
    """
    if _storage_mode() == "crm":
        raise RuntimeError("当前为数据库存储模式，不支持回拨到线上表格")
    with _SYNC_LOCK:
        return _local_rollback_impl(index, overwrite, batch_id)


def _check_rollback_drift(sheet_name, entry, cache, cells):
    """回拨前复核匹配键，防止批次写入后线上插删行导致回拨改到别人行上。

    期望值取值规则：该格本身在批次内时用批次写入的新值（线上应仍是它），
    否则沿用待上传队列的 old / 本地快照值。

    Args:
        sheet_name: 子表名称。
        entry: 本地快照中的子表条目。
        cache: 本地快照数据。
        cells: 批次格子列表 [(行号, 列字母, 旧值, 新值)]。

    Returns:
        list[dict]: 漂移行信息，元素含 sheet/row/field/expect/remote；无漂移时为空。
    """
    letters = _key_letters(sheet_name, entry.get("headers") or [])
    if not letters or not cells:
        return []
    sheet_id = entry.get("sheet_id", "")
    cached_rows = entry.get("rows") or {}
    dirty_map = (cache.get("dirty") or {}).get(sheet_name) or {}
    batch_new = {(rno, letter): new for rno, letter, _prev, new in cells}
    rows = sorted({rno for rno, *_ in cells})

    def _expect(r, letter):
        """本地认为的线上现值。"""
        if (r, letter) in batch_new:
            return str(batch_new[(r, letter)] or "").strip()
        d = (dirty_map.get(str(r)) or {}).get(letter) or {}
        old = d.get("old")
        value = old if old is not None else (cached_rows.get(str(r)) or {}).get(letter, "")
        return str(value or "").strip()

    online = {}
    for _field, letter in letters.items():
        need = [r for r in rows if _expect(r, letter)]
        if not need:
            continue
        lo_r, hi_r = min(need), max(need)
        try:
            vals = _parse_csv_records(
                cells_get_csv(sheet_id, "%s%d:%s%d" % (letter, lo_r, letter, hi_r)))
        except Exception:
            continue  # 读不到就不阻断，仍由逐格回读冲突判定兜底
        for i, r in enumerate(range(lo_r, hi_r + 1)):
            rec = vals[i] if i < len(vals) else []
            online[(r, letter)] = rec[0] if rec else ""
    drift = []
    for r in rows:
        for field, letter in letters.items():
            expect = _expect(r, letter)
            if not expect or (r, letter) not in online:
                continue
            remote = str(online[(r, letter)]).strip()
            if remote != expect:
                drift.append({"sheet": sheet_name, "row": r,
                              "field": STD_FIELD_LABELS.get(field, field),
                              "expect": expect, "remote": remote})
                break
    return drift


def _local_rollback_impl(index=0, overwrite=None, batch_id=""):
    overwrite = set(overwrite or [])
    cache = _load_sheet_cache()
    hist = cache.get("history") or []
    if not hist:
        raise RuntimeError("没有可回拨的上传记录")
    if batch_id:
        matched = [i for i, b in enumerate(hist) if str(b.get("id") or "") == str(batch_id)]
        if not matched:
            raise RuntimeError("回拨批次不存在（可能已被回拨）")
        index = matched[0]
    if index < 0 or index >= len(hist):
        raise RuntimeError("回拨批次不存在（可能已被回拨）")
    batch = hist[index]
    by_sheet = {}
    for c in batch.get("cells") or []:
        by_sheet.setdefault(c.get("sheet", ""), []).append(
            (int(c.get("row") or 0), c.get("letter", ""),
             str(c.get("prev") or ""), str(c.get("new") or "")))
    conflicts, rolled, errors, drift_rows = [], 0, [], []
    for sheet_name, cells in by_sheet.items():
        entry = (cache.get("sheets") or {}).get(sheet_name)
        if not entry:
            errors.append({"sheet": sheet_name, "error": "本地快照缺少该表，无法回拨"})
            continue
        sheet_id = entry["sheet_id"]
        dirty = (cache.get("dirty") or {}).get(sheet_name) or {}
        # 行漂移校验：批次写入后线上可能插删过行，此时行号已指向别的案件，
        # 直接回拨会把旧值写到别人的行上，必须先拦下
        sheet_drift = _check_rollback_drift(sheet_name, entry, cache, cells)
        if sheet_drift:
            drift_rows.extend(sheet_drift)
            bad_rows = {d["row"] for d in sheet_drift}
            cells = [c for c in cells if c[0] not in bad_rows]
            for d in sheet_drift:
                errors.append({
                    "sheet": sheet_name,
                    "error": "第 %d 行匹配键已变化（本地认为 %s，线上为 %s），已跳过回拨"
                             % (d["row"], d["expect"] or "（空）", d["remote"] or "（空）"),
                })
            if not cells:
                continue
        # 连续行合并（间隔 8 行内并入），与上传同一策略
        row_nos = sorted({r for r, *_ in cells})
        groups, cur = [], [row_nos[0]]
        for rno in row_nos[1:]:
            if rno - cur[-1] <= 8:
                cur.append(rno)
            else:
                groups.append(cur)
                cur = [rno]
        groups.append(cur)
        for rows_group in groups:
            grp = [c for c in cells if c[0] in rows_group]
            letters = sorted({c[1] for c in grp}, key=col_index)
            r_lo, r_hi = min(c[0] for c in grp), max(c[0] for c in grp)
            c_lo, c_hi = letters[0], letters[-1]
            rng = "%s%d:%s%d" % (c_lo, r_lo, c_hi, r_hi)
            try:
                grid = _parse_csv_records(cells_get_csv(sheet_id, rng))
            except Exception as e:
                errors.append({"sheet": sheet_name, "error": "回读线上失败：%s" % str(e)[:120]})
                continue
            width = col_index(c_hi) - col_index(c_lo) + 1
            rows_n = r_hi - r_lo + 1
            table = []
            for i in range(rows_n):
                rec = grid[i] if i < len(grid) else []
                rec = list(rec) + [""] * (width - len(rec))
                table.append(rec[:width] if width else [])
            to_write = {}
            for (rno, letter, prev, new) in grp:
                idx = col_index(letter) - col_index(c_lo)
                remote = table[rno - r_lo][idx] if (0 <= rno - r_lo < rows_n and 0 <= idx < width) else ""
                if str(remote).strip() == str(new).strip():
                    to_write[(rno, letter)] = prev  # 线上仍是误传值，恢复旧值
                elif str(remote).strip() == str(prev).strip():
                    continue  # 已经是旧值（之前回拨过），跳过
                else:
                    cid = "RB|%s|%d|%s" % (sheet_name, rno, letter)
                    conflicts.append({"sheet": sheet_name, "row": rno, "letter": letter,
                                      "header": _header_of(entry, letter),
                                      "old": new, "remote": remote, "new": prev,
                                      "id": cid, "selected": cid in overwrite})
                    if cid in overwrite:
                        to_write[(rno, letter)] = prev
            if not to_write:
                continue
            # 只回写真正需要恢复的格子：按连续矩形切分，避免整片覆盖中间行/列的公式
            written, errs, ok_keys = _batchset_cells(
                sheet_id, to_write,
                sorted({letter for _, letter in to_write}, key=col_index))
            for err in errs:
                err["sheet"] = sheet_name
            errors.extend(errs)
            # 只把确实写回成功的格子同步进本地快照：失败的分片保持原样，供用户重试
            for (rno, letter) in ok_keys:
                val = to_write.get((rno, letter), "")
                rows_cache = entry.setdefault("rows", {}).setdefault(str(rno), {})
                if val:
                    rows_cache[letter] = val
                else:
                    rows_cache.pop(letter, None)
                try:
                    audit_write(sheet_name, rno, letter, "ROLLBACK", "%s=%s" % (letter, val))
                except Exception:
                    pass
            rolled += len(ok_keys)
            _ = dirty  # 回拨不动用户的本地修改
    # 无未处理冲突/失败即视为该批次已处理完（含“线上已是旧值”），从历史移除避免反复出现
    if not conflicts and not errors:
        hist.pop(index)
    _save_sheet_cache(cache)
    return {"ok": True, "rolled": rolled, "conflicts": conflicts, "errors": errors,
            "drift_rows": drift_rows, "time": batch.get("time", "")}


def cache_apply_writes(sheet_id, row_no, letter_values):
    """普通写入成功后同步本地快照，避免匹配/核对还看到旧值。"""
    if not letter_values:
        return
    name = _sheet_name_by_id(sheet_id)
    if not name:
        return
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        entry = (cache.get("sheets") or {}).get(name)
        if not entry:
            return
        vals = entry.setdefault("rows", {}).setdefault(str(row_no), {})
        for letter, value in letter_values.items():
            if value:
                vals[letter] = value
            else:
                vals.pop(letter, None)
        # 同一格若还有本地待上传的修改，以刚写入线上的值为准清掉
        dirty_rows = cache.setdefault("dirty", {}).setdefault(name, {})
        dirty_cells = dirty_rows.get(str(row_no)) or {}
        for letter in letter_values:
            dirty_cells.pop(letter, None)
        if dirty_cells:
            dirty_rows[str(row_no)] = dirty_cells
        else:
            dirty_rows.pop(str(row_no), None)
        if not dirty_rows:
            cache["dirty"].pop(name, None)
        _save_sheet_cache(cache)


def _auto_sync_local():
    """启动后自动把线上表格同步一次（授权未就绪时跳过）。"""
    time.sleep(6)
    try:
        if _storage_mode() == "crm":
            # 切库后：直接同步数据库，不再依赖微信表格授权
            sync_local_sheets()
            return
        if not auth_status().get("authorized"):
            return
        sync_local_sheets()
    except Exception as e:
        _log_error("本地表格自动同步", e)


def col_index(letter):
    n = 0
    for ch in letter:
        n = n * 26 + (ord(ch) - 64)
    return n

def verify_row_keys(sheet, row_no, match, hmap=None):
    """写入前复核：匹配键（客户/债务人/案号）是否仍指向同一行。
    白天有人插行/删行/改行时，行号会整体漂移，写入前必须再确认一次。
    返回 (ok, diffs)；match 为空时直接通过（兼容旧调用）。"""
    if not isinstance(match, dict):
        return True, []
    if hmap is None:
        hmap = get_header_map(sheet)
    keys = CONFIG.get("match_keys") or ["client_name", "debtor_name", "case_no"]
    checks = []
    if "client_name" in keys and match.get("client"):
        checks.append(("client", str(match["client"]), TARGET_COLS["client"]))
    if "debtor_name" in keys and match.get("debtor"):
        checks.append(("debtor", str(match["debtor"]), TARGET_COLS["debtor"]))
    if "case_no" in keys and match.get("case_no"):
        checks.append(("case_no", str(match["case_no"]), TARGET_COLS["case_no"]))
    if not checks:
        return True, []
    diffs = []
    for role, expect, kws in checks:
        letter = find_col_in(hmap, kws)
        if not letter:
            continue
        try:
            cur = read_cell(sheet, "%s%d" % (letter, row_no)) or ""
        except Exception:
            continue
        if role == "case_no":
            same = _normalize_case_no(cur) == _normalize_case_no(expect)
        else:
            ce, cc = core_name(expect), core_name(cur)
            # 线上该行为空时视为行已漂移：空串会命中 `"" in ce`，绝不能算一致
            same = bool(ce) and bool(cc) and (ce == cc or ce in cc or cc in ce)
        if not same:
            diffs.append({"role": role, "expect": expect, "current": cur})
    return (not diffs), diffs

# ---------------- 格式化铁律 ----------------

def normalize_date(v):
    if not v:
        return ""
    s = str(v).strip()
    s = re.sub(r"[年月/.．-]", ".", s.replace("日", ""))
    m = re.search(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", s)
    if m:
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return ""  # 非法日期（如 2026.13.45、2026.02.30）不得写入表格
        return "%04d.%02d.%02d" % (d.year, d.month, d.day)
    m8 = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)
    if m8:
        # 兼容 20261211 这类 8 位写法
        try:
            d = datetime.date(int(m8.group(1)), int(m8.group(2)), int(m8.group(3)))
        except ValueError:
            return ""
        return "%04d.%02d.%02d" % (d.year, d.month, d.day)
    m = re.search(r"(\d{1,2})\.(\d{1,2})", s)
    if m:
        # 缺年份时按"不晚于今天"推断年份：1 月处理去年 12 月的文书不会被写成今年
        today = datetime.date.today()
        try:
            d = datetime.date(today.year, int(m.group(1)), int(m.group(2)))
            if d > today:
                d = datetime.date(today.year - 1, int(m.group(1)), int(m.group(2)))
            return "%04d.%02d.%02d" % (d.year, d.month, d.day)
        except ValueError:
            return ""
    return str(v).strip()

def normalize_hearing_datetime(v):
    """开庭时间：日期 + 时分（YYYY.MM.DD HH:MM），原文只有日期时退化为日期。

    开庭时间必须精确到时分，不能只到日；原文写“下午三时三十分”换算成 15:30。
    """
    if not v:
        return ""
    s = str(v).strip()
    date = normalize_date(s)
    if not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", date or ""):
        return date or s
    t = _parse_time_like(s)
    if not t:
        return date
    return "%s %02d:%02d" % (date, t[0], t[1])


def normalize_tracking(v):
    if not v:
        return ""
    s = str(v).upper()
    m = re.search(r"(\d{13})", s)
    if m:
        return "EMS" + m.group(1)
    digits = re.sub(r"\D", "", s)
    return ("EMS" + digits) if digits else s

def normalize_court(v):
    if not v:
        return ""
    s = str(v).strip()
    s = re.sub(r"\s+", "", s)
    if s.endswith("人民法院"):
        return s
    if "人民法院" in s:
        # 名称中已含"人民法院"（如"寿县人民法院寿春法庭"），不重复追加后缀
        return s
    if s.endswith("法院"):
        return s[:-2] + "人民法院"
    s = s.rstrip("人民") + "人民法院"
    return s

def normalize_value(field, value):
    # 兼容标准字段名与旧列键两套叫法；开庭时间要精确到时分
    if field in ("hearing", "hearing_date"):
        return normalize_hearing_datetime(value)
    if field in ("mail_date", "effective", "effective_date",
                 "fee_date", "judgment_date"):
        return normalize_date(value)
    if field == "tracking_no":
        return normalize_tracking(value)
    if field == "court":
        return normalize_court(value)
    return str(value).strip() if value else ""

# ---------------- 标准数据契约（Schema）----------------
# 识别引擎（大模型/OCR/未来任何引擎）的输出只是"原材料"，必须先过 normalize_recognized()
# 归一化成这份标准 schema，匹配与写入层只认标准 schema，禁止直接消费引擎原生输出。
# 这样：换识别模型、换图片类型，只要标准化层适配一下，下游全部不动。

STD_DOC_TYPES = ["ems_shipping", "summons", "judgment", "court_notice", "payment",
                 "filing_apply", "filing_pass", "chat", "other"]

# 标准字段名（唯一合法的中间表示）
STD_FIELDS = ["doc_type", "client_name", "debtor_name", "case_no", "court", "tracking_no",
              "mail_date", "hearing_date", "judgment_date", "judgment_result", "effective_date", "fee_date",
              "filing_date", "filing_pass_date", "notes"]

# 标准字段中文名（schema 自描述，前端直接消费，不再自己硬编码）
STD_FIELD_LABELS = {
    "doc_type": "图片类型", "client_name": "客户名称", "debtor_name": "债务人名称",
    "case_no": "案号", "court": "立案法院", "tracking_no": "快递单号",
    "mail_date": "邮寄时间", "hearing_date": "开庭时间", "judgment_date": "判决/调解日",
    "judgment_result": "判决结果",
    "effective_date": "判决生效时间", "fee_date": "缴纳诉讼费时间",
    "filing_date": "立案申请时间", "filing_pass_date": "立案通过时间", "notes": "备注(不入表)",
    "filing_progress": "立案进度",
}

# 可授予写入的流程字段：权限矩阵只允许勾选这些（匹配键/金额/合同日期永远只读）
WRITABLE_FIELDS = ["filing_date", "filing_pass_date", "court", "hearing_date",
                   "mail_date", "tracking_no", "judgment_date",
                   "effective_date", "fee_date", "filing_progress"]

# 文书类型中文名（日报按类型汇总用）
DOC_TYPE_LABELS = {
    "ems_shipping": "快递单", "summons": "开庭传票", "judgment": "判决/调解书",
    "court_notice": "法院公告", "payment": "缴费通知", "filing_apply": "立案申请",
    "filing_pass": "立案通过", "chat": "聊天记录", "other": "其他",
}

# 各引擎字段名差异 → 标准字段名（别名收口处：换模型只改这里）
FIELD_ALIASES = {
    "judgment_effective_date": "effective_date",
    "effective": "effective_date",
    "hearing": "hearing_date",
    "open_time": "hearing_date",
    "opening_date": "hearing_date",
    "mail_time": "mail_date",
    "send_date": "mail_date",
    "express_no": "tracking_no",
    "tracking": "tracking_no",
    "fee_time": "fee_date",
    "pay_date": "fee_date",
    "apply_date": "filing_date",
    "filing_time": "filing_date",
    "register_date": "filing_date",
    "case_filing_date": "filing_date",
    "pass_date": "filing_pass_date",
    "approve_date": "filing_pass_date",
    "filing_approved_date": "filing_pass_date",
    "register_pass_date": "filing_pass_date",
}

def _normalize_case_no(v):
    if not v:
        return ""
    s = str(v).strip()
    s = s.replace("（", "(").replace("）", ")").replace(" ", "")
    return s

# 各字段值归一化器（识别层产出的值在这里统一成格式铁律）
FIELD_VALUE_NORMALIZERS = {
    "mail_date": normalize_date, "hearing_date": normalize_hearing_datetime,
    "judgment_date": normalize_date,
    "effective_date": normalize_date, "fee_date": normalize_date,
    "filing_date": normalize_date,
    "filing_pass_date": normalize_date,
    "tracking_no": normalize_tracking, "court": normalize_court,
    "case_no": _normalize_case_no,
}

# doc_type → 应写入的标准字段（写入规则唯一来源，rules 配置即此结构）
DEFAULT_WRITE_RULES = {
    "ems_shipping": ["mail_date", "tracking_no"],   # 快递单 → 邮寄时间 + 快递单号
    "summons": ["hearing_date"],                    # 开庭传票 → 开庭时间
    "court_notice": ["effective_date", "court"],    # 法院公告 → 生效时间 + 法院
    "judgment": ["judgment_date", "effective_date"],  # 判决书 → 判决日 + 生效日（未给生效日时按规则推算）
    "payment": ["fee_date"],                        # 开庭交付/缴费通知书 → 缴费时间
    "filing_apply": ["filing_date", "court"],       # 立案申请截图 → 立案提交日期 + 立案法院
    "filing_pass": ["filing_pass_date"],            # 立案通过截图 → 立案通过时间列
    "chat": [], "other": [],
}

# 标准字段 → 写入层列定位键（TARGET_COLS 的键）
FIELD_TO_TARGET = {
    "mail_date": "mail_date", "tracking_no": "tracking_no",
    "hearing_date": "hearing",
    "judgment_date": "judgment", "effective_date": "effective",
    "fee_date": "fee_date", "court": "court",
    "filing_date": "filing_date",
    "filing_pass_date": "filing_pass_date",
}

def _effective_rule(std):
    """按文书内容判定生效日的推算规则。

    调解书签收即生效、二审/终审作出即生效、裁定 10 日、一审判决 15 日上诉期。

    Args:
        std: 标准化后的识别结果（用到 judgment_result / notes）。

    Returns:
        tuple: (需要加的天数, 规则说明)；无法判断时返回 (None, "")。
    """
    text = " ".join(str(std.get(k) or "") for k in ("judgment_result", "notes"))
    if "调解" in text:
        return 0, "调解书签收即生效"
    if "二审" in text or "终审" in text:
        return 0, "二审/终审作出即生效"
    if "裁定" in text:
        return 10, "裁定书10日上诉期"
    return 15, "判决书15日上诉期"


def normalize_recognized(fields, doc_type_hint=None):
    """任何识别引擎的输出 → 标准schema。返回 (std_fields, warnings)。"""
    std, warnings = {}, []
    for k, v in (fields or {}).items():
        if k.startswith("_"):        # 内部字段（如 _ocr_lines）不进 schema
            continue
        sk = FIELD_ALIASES.get(k, k)
        if sk in STD_FIELD_LABELS and v not in (None, "", []):
            norm = FIELD_VALUE_NORMALIZERS.get(sk)
            std[sk] = norm(v) if norm else str(v).strip()
    # 用户导入时指定了类型 → 强制覆盖识别出的类型（分类管理）
    if doc_type_hint in STD_DOC_TYPES:
        if std.get("doc_type") and std["doc_type"] != doc_type_hint and std.get("notes"):
            warnings.append("已按你指定的类型「%s」处理；识别引擎提示：%s" % (
                {"ems_shipping":"快递单","summons":"开庭传票","judgment":"判决/调解书","court_notice":"法院公告",
                 "payment":"缴费通知","filing_apply":"立案申请","filing_pass":"立案通过",
                 "chat":"聊天记录","other":"其他"}.get(doc_type_hint, doc_type_hint),
                std["notes"][:80]))
        std["doc_type"] = doc_type_hint
    if std.get("doc_type") not in STD_DOC_TYPES:
        if std.get("doc_type"):
            warnings.append("图片类型「%s」不在标准枚举内，按 other 处理" % std["doc_type"])
        std["doc_type"] = "other"
    # 开庭传票：被传唤人通常就是我方委托人（原告/债权人）。
    # 识别若只给了 debtor_name 没给 client_name，默认归入我方客户。
    if std.get("doc_type") == "summons" and not std.get("client_name") and std.get("debtor_name"):
        std["client_name"] = std.pop("debtor_name")
        warnings.append("传票的被传唤人已按我方客户/债权人处理；如实际是被告，请手动调整")
    # 裁判文书：只有落款日时按文书类型推算生效日（人工可改）
    if std.get("doc_type") == "judgment" and std.get("judgment_date") and not std.get("effective_date"):
        extra_days, rule_text = _effective_rule(std)
        if extra_days is not None:
            try:
                base = datetime.datetime.strptime(std["judgment_date"], "%Y.%m.%d")
                std["effective_date"] = (base + datetime.timedelta(
                    days=extra_days)).strftime("%Y.%m.%d")
                warnings.append("生效日按%s推算为%s，如送达方式不同请人工修正" % (
                    rule_text, std["effective_date"]))
            except ValueError:
                pass
    # 定位键检查
    if not any(std.get(k) for k in ("client_name", "debtor_name", "case_no")):
        warnings.append("未识别出定位键（客户/债务人/案号），无法自动定位业务行，需人工指定")
    return std, warnings

# ---------------- 识别结果与原文交叉校验 ----------------
# 大模型偶发“编造日期”，用原文文本反查一遍：日期在原文中找不到就给出黄色提示（不拦截）。

_DATE_CHECK_FIELDS = ["mail_date", "hearing_date", "judgment_date", "fee_date",
                      "filing_date", "filing_pass_date"]

def _date_variants(value):
    m = re.match(r"(\d{4})\.(\d{2})\.(\d{2})", str(value or ""))
    if not m:
        return []
    y, mo, d = m.group(1), m.group(2), m.group(3)
    mi, di = int(mo), int(d)
    return ["%s.%s.%s" % (y, mo, d), "%s年%s月%s日" % (y, mo, d),
            "%s-%s-%s" % (y, mo, d), "%s/%s/%s" % (y, mo, d),
            "%s%s%s" % (y, mo, d), "%s年%d月%d日" % (y, mi, di),
            "%s.%d.%d" % (y, mi, di), "%s-%d-%d" % (y, mi, di)]

def _time_in_text(t, text):
    """原文里是否出现该时分，兼容 09:30 / 9时30分 / 九时三十分 / 下午三时半 等写法。"""
    h, m = t
    cn_h, cn_m = _int_to_cn(h), _int_to_cn(m)
    variants = ["%02d:%02d" % (h, m), "%d:%02d" % (h, m),
                "%d时%d分" % (h, m), "%d时%d" % (h, m), "%d点%d分" % (h, m),
                cn_h + "时" + cn_m + "分", cn_h + "时" + cn_m, cn_h + "时", cn_h + "点"]
    if m == 30:
        variants.append(cn_h + "时半")
    if h > 12:
        variants += ["下午" + _int_to_cn(h - 12) + "时", "下午%d时" % (h - 12)]
    return any(v in text for v in variants)


def cross_check_dates(fields, text):
    """用原文核对日期字段是否真实出现；原文为空时跳过（如纯图片视觉识别）。

    PDF 抽出的文字常在数字与“年月日”之间夹空格（如“2026 年12 月22 日08:30”），
    同时用去空白后的文本比对，避免误报“未在原文中找到”。
    """
    if not text:
        return []
    flat = re.sub(r"\s+", "", str(text))
    out = []
    for k in _DATE_CHECK_FIELDS:
        v = (fields or {}).get(k)
        if not v:
            continue
        variants = _date_variants(v)
        if variants and not any((p in text or p in flat) for p in variants):
            out.append("「%s」%s 未在原文中找到，请核对" % (STD_FIELD_LABELS.get(k, k), v))
            continue
        # 开庭时间要精确到时分：原文连时间都找不到时提示人工核对
        if k == "hearing_date":
            t = _parse_time_like(v)
            if t and not (_time_in_text(t, text) or _time_in_text(t, flat)):
                out.append("「开庭时间」的时分 %02d:%02d 未在原文中找到，请核对" % t)
    return out

def _text_recognize_checked(text, doc_type_hint):
    """文本类文件（PDF文本/Word/Excel/TXT）识别后追加原文核对。"""
    r = _text_recognize(text, doc_type_hint)
    w = cross_check_dates(r.get("fields") or {}, text)
    if w:
        r["warnings"] = (r.get("warnings") or []) + w
    return r

# ---------------- 识别引擎链：API 优先，RapidOCR 兜底 ----------------

RECOGNIZE_PROMPT = """你是法务助理。从图片中提取诉讼案件的登记信息，只输出严格 JSON，不要输出任何其他文字。
输出字段名必须严格使用以下英文名（标准schema，不得自造别名）：
- doc_type: 图片类型，枚举 ems_shipping(快递单/快递下单页/寄件截图) / summons(开庭传票) / judgment(判决书/裁定书/调解书) / court_notice(法院公告) / payment(缴纳诉讼费通知/开庭交付通知书/应诉通知书/缴费凭证) / filing_apply(在线立案申请截图,状态待审核/已提交) / filing_pass(立案通过截图,状态已立案/已通过) / chat(聊天记录) / other
- client_name: 客户名称（我方委托人/原告；开庭传票的“被传唤人”默认按我方客户/债权人填入此处）
- debtor_name: 债务人名称（对方/被告；传票场景下不要填被传唤人，除非明确标注为被告）
- case_no: 案号，如 (2026)皖0191民初11778号
- court: 法院名称，如 肥东县人民法院
- tracking_no: 快递单号（13位数字，如有）
- mail_date: 邮寄日期 yyyy.mm.dd（如下单日期）
- hearing_date: 开庭时间，精确到时分，格式 yyyy.mm.dd HH:MM（如 2026.12.22 09:30）。原文写“上午九时”填 09:00，“下午三时三十分”填 15:30；确实只有日期没有时间时才只填 yyyy.mm.dd
- judgment_date: 判决日 yyyy.mm.dd（判决书落款/作出日期，仅判决书有）
- judgment_result: 判决结果（仅判决/裁定/调解书；用一句话概括裁判主文，如“被告支付原告货款5580元及利息”“驳回原告诉讼请求”；只依据文书内容，不要编造）
- effective_date: 判决生效日期 yyyy.mm.dd（推算规则：公告送达按 公告日+30日视为送达 再+15日上诉期；普通送达按 判决日+15日上诉期 推算，并在 notes 注明推算依据）
- fee_date: 缴纳诉讼费日期 yyyy.mm.dd（缴费/交付通知书上的缴费期限或缴纳日期）
- filing_date: 立案申请时间 yyyy.mm.dd（在线立案截图上的「申请日期」就是它，无条件必须提取；即使OCR有缺损也给出最可能的完整日期并在notes注明，绝不留空）
- filing_pass_date: 立案通过时间 yyyy.mm.dd（立案通过截图上的「通过日期/立案日期」就是它；这类截图必须提取，OCR有缺损也要给出最可能的完整日期并在notes注明）
- notes: 其他需要人工注意的信息
规则：图片中没有的字段一律填 null；日期一律 yyyy.mm.dd（开庭时间额外精确到时分）；单号只保留数字；不确定的信息填 null 并在 notes 说明。"""

# 用户导入时指定类型 → 给大模型的范围限定（分类管理，提升针对性）
DOC_TYPE_HINT_TEXT = {
    "ems_shipping": "快递单/快递下单页截图。业务规则：寄件人（邮寄人）绝大部分情况就是我方客户/债权人，其姓名务必填入 client_name（即使电话打码，姓名通常可见）；收件方一般是法院，填入 court；债务人名称通常不出现在快递单上，无则 null。只需要提取：快递单号(tracking_no)、邮寄时间/下单时间(mail_date)、client_name、court、案号(case_no如有)。其余字段一律 null。",
    "summons": "开庭传票。业务规则：被传唤人通常就是我方委托人（原告/债权人），其姓名填入 client_name；只有当传票同时出现明确的原告/被告且被传唤人是被告时，才填 debtor_name。只需要提取：开庭时间(hearing_date)、案号(case_no)、法院(court)、被传唤人→client_name。其余字段一律 null。",
    "judgment": "判决书/裁定书/调解书等裁判文书。只需要提取：裁判落款日(judgment_date，注意不是正文中的调解日/立案日等事件日期)、判决结果(judgment_result，用一句话概括裁判主文，如“被告支付原告货款5580元及利息”)、生效日(effective_date，按规则推算)、案号(case_no)、法院(court)、当事人名称(client_name/debtor_name)。其余字段一律 null。",
    "court_notice": "法院公告。只需要提取：公告刊登日与送达推算依据(notes)、生效日(effective_date)、案号(case_no)、法院(court)、当事人名称(client_name/debtor_name)。其余字段一律 null。",
    "payment": "缴纳诉讼费通知/开庭交付通知书/缴费凭证。只需要提取：缴费时间或缴费期限(fee_date)、案号(case_no)、法院(court)、当事人名称(client_name/debtor_name)。其余字段一律 null。",
    "filing_apply": "法院在线立案申请截图（人民法院在线服务/微法院等平台的案件卡片，状态为待审核/已提交）。核心规则：filing_date 必须填，截图上的「申请日期」就是立案提交日期，无条件原样提取填入（统一格式 yyyy.mm.dd），即使OCR有缺损也给出最可能的完整日期并在notes注明；案件状态、案由等差异只写进 notes，不影响 filing_date 的填写。其他提取：法院(court)、原告=client_name、被告=debtor_name、案号(case_no如有)。其余字段一律 null。",
    "filing_pass": "法院立案通过截图（人民法院在线服务/微法院等平台的案件卡片，状态为已立案/已通过/立案成功）。核心规则：filing_pass_date 必须填——截图上的「通过日期/立案日期/审核通过时间」就是立案通过时间；如果只显示「申请日期」而没有通过日期，则把申请日期填入 filing_date，filing_pass_date 填 null 并在 notes 注明「截图未显示通过日期」。两者不要混淆、不要互相替代。其他提取：法院(court)、原告=client_name、被告=debtor_name、案号(case_no如有)。其余字段一律 null。",
    "chat": "微信/QQ聊天记录截图。只提取当事人昵称(client_name/debtor_name)和关键信息摘要(notes)。其余字段一律 null。",
}

def doc_type_hint_prompt(hint):
    if hint not in DOC_TYPE_HINT_TEXT:
        return ""
    return ("\n\n【用户已指定】这张图片是《%s》。doc_type 必须填 %s，不要输出与该类型无关的字段（没有就填 null）；"
            "只有当图片内容明显不是该类型时，才把 doc_type 填为 other 并在 notes 里说明实际是什么。" % (
                DOC_TYPE_HINT_TEXT[hint].split("。")[0], hint))

# 文本大模型提取 prompt：输入是本地 OCR 的文本行（非视觉模型也能跑）
RECOGNIZE_PROMPT_TEXT = """你是法务助理。下面内容是用 OCR 从一张图片中提取的文本行，可能存在错字、漏字、重复或乱序，请先在脑中纠错并理解全文，再提取诉讼案件登记信息。只输出严格 JSON，不要输出任何其他文字。
输出字段名必须严格使用以下英文名（标准schema，不得自造别名）：
- doc_type: 图片类型，枚举 ems_shipping(快递单/快递下单页/寄件截图) / summons(开庭传票) / judgment(判决书/裁定书/调解书) / court_notice(法院公告) / payment(缴纳诉讼费通知/开庭交付通知书/应诉通知书/缴费凭证) / filing_apply(在线立案申请截图,状态待审核/已提交) / filing_pass(立案通过截图,状态已立案/已通过) / chat(聊天记录) / other
- client_name: 客户名称（我方委托人/原告/申请人；快递单场景下寄件人就是我方客户/债权人；传票的“被传唤人”默认为我方客户/债权人）
- debtor_name: 债务人名称（对方/被告/被申请人；传票场景下不要填被传唤人，除非明确标注为被告）
- case_no: 案号，如 (2026)皖0111民特3638号
- court: 法院名称，保留全称并带"人民法院"，如 安徽省合肥市包河区人民法院
- tracking_no: 快递单号（13位数字，如有）
- mail_date: 邮寄日期 yyyy.mm.dd（如下单日期）
- hearing_date: 开庭时间，精确到时分，格式 yyyy.mm.dd HH:MM（如 2026.12.22 09:30）。原文写“上午九时”填 09:00，“下午三时三十分”填 15:30；确实只有日期没有时间时才只填 yyyy.mm.dd
- judgment_date: 裁判文书落款日 yyyy.mm.dd（判决书/裁定书落款处的作出日期。注意区分：正文中提到的"于X日经调解/受理/立案"等事件日期不是落款日，没有落款日就填 null）
- judgment_result: 判决结果（仅判决/裁定/调解书；用一句话概括裁判主文，如“被告支付原告货款5580元及利息”“驳回原告诉讼请求”；只依据文书内容，不要编造）
- effective_date: 判决生效日期 yyyy.mm.dd（推算规则：公告送达按 公告日+30日视为送达 再+15日上诉期；普通送达按 落款日+15日上诉期 推算，并在 notes 注明推算依据）
- fee_date: 缴纳诉讼费日期 yyyy.mm.dd（缴费/交付通知书上的缴费期限或缴纳日期）
- filing_date: 立案申请时间 yyyy.mm.dd（在线立案截图上的「申请日期」就是它，无条件必须提取；即使OCR有缺损也给出最可能的完整日期并在notes注明，绝不留空）
- filing_pass_date: 立案通过时间 yyyy.mm.dd（立案通过截图上的「通过日期/立案日期」就是它；这类截图必须提取，OCR有缺损也要给出最可能的完整日期并在notes注明）
- notes: 其他需要人工注意的信息
规则：文本中没有的字段一律填 null；日期一律 yyyy.mm.dd（开庭时间额外精确到时分）；单号只保留数字；不确定的信息填 null 并在 notes 说明。"""

def _llm_extra_params(model=None, base_url=None):
    """按服务商补齐请求参数。

    DeepSeek 自 2026-09-10 的 deepseek-flash 起默认开启思考模式：思维链先消耗
    completion token，抽取类任务既慢又贵，token 限额小的时候正文会被挤成空串。
    识别/测试属于确定性抽取，统一关闭思考（实测关思考后 4 token 即完成）。
    其他服务商不认识该字段，故只在命中 DeepSeek 时注入。
    """
    cfg = CONFIG.get("llm", {})
    name = str(model or cfg.get("model") or "").strip().lower()
    url = str(base_url or cfg.get("base_url") or "").strip().lower()
    if "deepseek" in name or "deepseek.com" in url:
        return {"thinking": {"type": "disabled"}}
    return {}


def _chat_completion(payload):
    cfg = CONFIG["llm"]
    api_key = cfg.get("api_key") or os.environ.get("LLM_API_KEY", "")
    payload.update(_llm_extra_params(payload.get("model")))
    req = Request(cfg["base_url"], data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                  headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key})
    with urlopen(req, timeout=120) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    text = body["choices"][0]["message"].get("content") or ""
    if not text.strip():
        finish = body["choices"][0].get("finish_reason")
        raise RuntimeError("模型未返回正文（finish_reason=%s）；若为 DeepSeek 请确认思考模式已关闭" % finish)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError("识别返回无法解析: " + text[:300])
    return json.loads(m.group(0))

def llm_ready():
    return bool(CONFIG["llm"].get("api_key") or os.environ.get("LLM_API_KEY"))

def llm_recognize(image_b64, mime, doc_type_hint=None):
    api_key = CONFIG["llm"].get("api_key") or os.environ.get("LLM_API_KEY", "")
    if not api_key:
        raise RuntimeError("未配置识别 API Key")
    data_url = "data:%s;base64,%s" % (mime, image_b64)
    payload = {
        "model": CONFIG["llm"]["model"],
        "temperature": 0.1,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": data_url}},
                {"type": "text", "text": RECOGNIZE_PROMPT + doc_type_hint_prompt(doc_type_hint)},
            ],
        }],
    }
    return _chat_completion(payload)

def llm_parse_text(lines, doc_type_hint=None):
    """两级模式第二级：把本地 OCR 文本行交给线上文本大模型提取字段（不要求视觉模型）。"""
    api_key = CONFIG["llm"].get("api_key") or os.environ.get("LLM_API_KEY", "")
    if not api_key:
        raise RuntimeError("未配置识别 API Key")
    text = "\n".join(lines)
    payload = {
        "model": CONFIG["llm"]["model"],
        "temperature": 0.1,
        "messages": [{"role": "user",
                      "content": RECOGNIZE_PROMPT_TEXT + doc_type_hint_prompt(doc_type_hint) + "\n\nOCR文本行：\n" + text}],
    }
    return _chat_completion(payload)


def llm_test_connection(model=None, base_url=None, api_key=None):
    """用最小请求验证大模型接入（不落盘、不影响当前配置）。

    api_key 留空时使用已保存的 Key，便于只改模型名/地址后直接测试。
    """
    cfg = CONFIG["llm"]
    model_name = str(model or cfg.get("model") or "").strip()
    url = str(base_url or cfg.get("base_url") or "").strip()
    key = str(api_key or "").strip() or cfg.get("api_key") or os.environ.get("LLM_API_KEY", "")
    if not model_name:
        return {"ok": False, "error": "请先填写模型名"}
    if not url.startswith("http"):
        return {"ok": False, "error": "接口地址无效"}
    if not key:
        return {"ok": False, "error": "请先填写 API Key"}
    payload = {
        "model": model_name,
        "temperature": 0,
        "max_tokens": 64,
        "messages": [{"role": "user", "content": "只回复两个字母：OK"}],
    }
    payload.update(_llm_extra_params(model_name, url))
    req = Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                  headers={"Content-Type": "application/json",
                           "Authorization": "Bearer " + key})
    started = time.time()
    try:
        with urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        reply = str(body["choices"][0]["message"].get("content") or "").strip()
        if not reply:
            return {"ok": False, "elapsed_ms": int((time.time() - started) * 1000),
                    "error": "接口通了但没有返回正文（模型名是否填对？DeepSeek 旧模型名 deepseek-chat 已停用，请改用 deepseek-flash）"}
        return {"ok": True, "elapsed_ms": int((time.time() - started) * 1000),
                "reply": reply[:40], "model": model_name}
    except Exception as e:
        detail = str(e)
        code = getattr(e, "code", None)
        if code is not None:
            try:
                raw = e.read().decode("utf-8", "ignore")
                # 提取服务商返回的友好文案（error.message / message），取不到再退回原文
                try:
                    j = json.loads(raw)
                    msg = (j.get("error") or {}).get("message") or j.get("message") or ""
                except ValueError:
                    msg = ""
                detail = ("HTTP %s：%s" % (code, msg)) if msg else ("HTTP %s：%s" % (code, raw[:300]))
            except Exception:
                detail = "HTTP %s" % code
        return {"ok": False, "elapsed_ms": int((time.time() - started) * 1000),
                "error": detail[:500]}

_OCR = None
_OCR_LOCK = threading.Lock()

def _get_ocr():
    global _OCR
    with _OCR_LOCK:
        if _OCR is None:
            from rapidocr_onnxruntime import RapidOCR
            _OCR = RapidOCR()
        return _OCR

def _get_pil_np():
    """懒加载 PIL/numpy（多尺度OCR用，缺库时降级为单尺度）。"""
    global _PILNP
    if _PILNP is None:
        try:
            from PIL import Image
            import numpy as np
            _PILNP = (Image, np)
        except Exception:
            _PILNP = (None, None)
    return _PILNP

_PILNP = None

def _guess_doc_type(text):
    t = text.replace(" ", "")
    # 顺序即优先级：判决书里可能提到"缴纳诉讼费"，所以判决优先于缴费；
    # "开庭交付通知书"不能被"开庭"二字抢先判成传票，故传票用强特征"传票/出庭"
    if re.search(r"判决|裁定", t):
        return "judgment"
    if re.search(r"传票|如期到庭|出庭|开庭传票", t):
        return "summons"
    if re.search(r"公告", t):
        return "court_notice"
    # 在线立案平台截图：状态标签区分申请/通过，界面特征先于缴费判断
    if re.search(r"待审核|立案申请撤回|已提交", t):
        return "filing_apply"
    if re.search(r"已立案|立案通过|立案成功|已通过", t):
        return "filing_pass"
    if re.search(r"案件空间|复制立案|在线立案|网上立案|申请日期", t):
        return "filing_apply"
    if re.search(r"诉讼费|缴费|预交|交付通知|应诉通知|缴纳", t):
        return "payment"
    if re.search(r"邮政|EMS|快递|邮件号|寄件", t, re.I):
        return "ems_shipping"
    if re.search(r"开庭|审理", t):
        return "summons"
    return "other"

def ocr_parse_fields(img_bytes=None, lines=None):
    """RapidOCR 本地兜底识别：提取文本行 -> 正则解析结构化字段。

    也可直接传入 lines（PDF 文字、Word、Excel 等已提取的文本），复用同一套正则。
    """
    if lines is None:
        ocr = _get_ocr()
        result, _ = ocr(img_bytes)
        lines = []
        if result:
            for item in result:
                lines.append(str(item[1]))
    text = "\n".join(lines)
    compact = text.replace(" ", "")
    fields = {"doc_type": _guess_doc_type(compact)}
    # 快递单号：独立13位数字（前后不能再是数字，防止从18位身份证号里拦腰截取）
    m = re.search(r"(?<!\d)\d{13}(?!\d)", compact)
    if m:
        fields["tracking_no"] = m.group(0)
    # 当事人：裁定书/判决书里的"原告/申请人""被告/被申请人"（兜底定位用，抓到即受益）
    m = re.search(r"(?:原告|申请人|申请再审人)[:：]\s*([^，。；;\n]{2,25})", text)
    if m:
        fields["client_name"] = m.group(1).strip()
    m = re.search(r"(?:被告|被申请人|被执行人|被上诉人|复议申请人)[:：]\s*([^，。；;\n]{2,25})", text)
    if m:
        fields["debtor_name"] = m.group(1).strip()
    # 开庭传票的"被传唤人"默认就是我方委托人（原告/债权人），归入 client_name
    if not fields.get("client_name"):
        m = re.search(r"被传唤人[:：]?\s*([^，。；;\n]{2,25})", text)
        if m:
            fields["client_name"] = m.group(1).strip()
    # 法院：去掉行首标签（收件：/地址：等），截取到"法院"为止的纯净名称
    for ln in lines:
        if "法院" in ln:
            s = re.sub(r"^[^：]*[:：]", "", ln)
            m = re.search(r"[^，。；\s]*?(?:人民法院|法院)", s)
            if m:
                name = m.group(0)
                # 排除正文句式："向/由/到人民法院申请执行"里的"人民法院"不是法院名
                stem = name[:-4] if name.endswith("人民法院") else name[:-2]
                if stem[-1:] not in ("向", "由", "到", "在", "从"):
                    fields["court"] = name
                    break
    # 案号
    m = re.search(r"[（(]\s*\d{4}\s*[）)][^，。\s]{2,25}?\d+号", compact)
    if m:
        fields["case_no"] = m.group(0)
    # 日期（先抹掉"出生"上下文的日期，防止把出生日期当判决日；按 doc_type 归属）
    compact2 = re.sub(r"(\d{4})[年.\-/.](\d{1,2})[月.\-/.](\d{1,2})日?(?=出生)", "", compact)
    dates = re.findall(r"(\d{4})[年.\-/.](\d{1,2})[月.\-/.](\d{1,2})", compact2)
    fmt = ["%04d.%02d.%02d" % (int(y), int(mo), int(d)) for y, mo, d in dates]
    if fmt:
        dt = fields["doc_type"]
        if dt == "ems_shipping" and "tracking_no" in fields:
            fields["mail_date"] = fmt[0]
        elif dt == "summons":
            v = fmt[0]
            # 传票必须精确到时分：在日期后 24 个字符内找“上午九时三十分 / 9:30”
            m3 = re.search(r"(\d{4})[年.\-/.](\d{1,2})[月.\-/.](\d{1,2})", compact2)
            if m3:
                v = normalize_hearing_datetime(v + " " + compact2[m3.end():m3.end() + 24])
            fields["hearing_date"] = v
        elif dt == "payment":
            fields["fee_date"] = fmt[0]
        elif dt == "judgment":
            # 落款日只在文末落款区找（最后约40字符窗口），正文里的事件日期一律不算；
            # 找不到就宁可留空提示人工补，绝不拿正文日期凑数
            m2 = re.search(r"(\d{4})[年.\-/.](\d{1,2})[月.\-/.](\d{1,2})", compact2[-40:])
            if m2:
                fields["judgment_date"] = "%04d.%02d.%02d" % tuple(int(x) for x in m2.groups())
            else:
                fields["notes"] = "未识别到文末落款日，请人工补填判决落款日期"
        elif dt == "court_notice":
            fields["notes"] = "OCR识别到日期 %s，公告类请人工核对生效日期" % fmt[0]
        elif dt in ("filing_apply", "filing_pass"):
            # 优先抓日期标签旁的日期（申请日期 / 通过日期），抓不到再用第一个日期
            label = ("申请日期|提交日期|申请时间" if dt == "filing_apply"
                     else "通过日期|立案日期|审批日期|通过时间|立案时间")
            m2 = re.search(r"(?:%s)[^\d]{0,12}(\d{4})[年.\-/.](\d{1,2})[月.\-/.](\d{1,2})"
                           % label, compact2)
            if m2:
                val = "%04d.%02d.%02d" % tuple(int(x) for x in m2.groups())
            else:
                val = fmt[0]
            fields["filing_date" if dt == "filing_apply" else "filing_pass_date"] = val
    fields["notes"] = (fields.get("notes", "") + "；本地OCR兜底识别，请逐项核对").strip("；")
    fields["_ocr_lines"] = lines[:40]
    return fields

def recognize_chain(image_b64, mime, doc_type_hint=None):
    """识别链（两级可配）：
    vision=true  → 视觉大模型直读图片（需 glm-4.5v 这类视觉模型）；
    vision=false → 本地OCR全文 → 线上文本大模型提取（任意便宜文本模型即可）；
    大模型失败或未配置 → 本地 RapidOCR 正则兜底（仅应急，结果需逐项核对）。
    doc_type_hint：用户导入时指定的图片类型，限定提取范围（分类管理）。"""
    engine, fields, error = "", None, ""
    if llm_ready():
        use_vision = bool(CONFIG["llm"].get("vision", True))
        if use_vision:
            try:
                fields = llm_recognize(image_b64, mime, doc_type_hint)
                engine = "llm"
            except Exception as e:
                error = "视觉大模型识别失败(%s)，转本地OCR" % str(e)[:120]
        else:
            try:
                img_bytes = base64.b64decode(image_b64)
                lines = _ocr_lines_multiscale(img_bytes)
                if not lines:
                    raise RuntimeError("OCR未提取到文本")
                fields = llm_parse_text(lines, doc_type_hint)
                # 模型对UI截图类型保守（说other）时，用OCR文本里的高精度界面特征再判一次
                if not doc_type_hint and fields.get("doc_type") in (None, "", "other"):
                    g = _guess_doc_type(" ".join(lines))
                    if g != "other":
                        fields["doc_type"] = g
                        fields.setdefault("notes", "类型由界面特征自动判定为%s" % g)
                engine = "llm_text"
            except Exception as e:
                error = "OCR+大模型提取失败(%s)，转本地正则兜底" % str(e)[:120]
    if fields is None:
        try:
            img_bytes = base64.b64decode(image_b64)
            fields = ocr_parse_fields(img_bytes)
            engine = "ocr"
        except Exception as e:
            raise RuntimeError(error or str(e))
        if doc_type_hint in STD_DOC_TYPES:
            fields["doc_type"] = doc_type_hint  # 兜底正则的类型猜测也被用户指定覆盖
    # 统一标准化：无论哪个引擎产出，先归一化成标准 schema 才允许往下走
    fields, warnings = normalize_recognized(fields, doc_type_hint)
    bump_stat("recognized")
    bump_stat("engine_" + ("llm" if engine.startswith("llm") else "ocr"))
    bump_stat("type_" + str(fields.get("doc_type") or "other"))
    return {"fields": fields, "warnings": warnings, "engine": engine,
            "notice": error, "need_confirm": True}

SUPPORTED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
SUPPORTED_DOC_EXT = {".pdf", ".docx", ".xlsx", ".xls", ".csv", ".txt", ".md"}
WORK_FILE_EXTS = SUPPORTED_IMAGE_EXT | SUPPORTED_DOC_EXT
MAX_FILE_BYTES = 20 * 1024 * 1024   # 单文件 20MB 上限
_SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information", "__pycache__", "node_modules"}

def scan_work_folder():
    """递归扫描工作文件夹，跳过已处理（且未修改）的文件。"""
    folder = _work_folder()
    if not folder:
        return {"ok": False, "error": "未设置工作文件夹，请先到设置 → 业务设置中配置"}
    if not os.path.isdir(folder):
        return {"ok": False, "error": "工作文件夹不存在：%s" % folder}
    processed = _processed_map()
    files = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _SKIP_DIRS]
        for name in names:
            ext = os.path.splitext(name)[1].lower()
            if ext not in WORK_FILE_EXTS:
                continue
            p = os.path.join(root, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_size > MAX_FILE_BYTES:
                continue
            rec = processed.get(_norm_path(p))
            if rec is not None and float(rec) >= st.st_mtime:
                continue
            files.append({"path": p, "name": name, "ext": ext,
                          "size": st.st_size, "mtime": int(st.st_mtime)})
    files.sort(key=lambda x: (x["mtime"], x["name"]))
    return {"ok": True, "folder": folder, "count": len(files), "files": files}

def recognize_path(path, doc_type_hint=None):
    """直接识别工作文件夹内的文件（无需前端传 base64）。"""
    real = os.path.abspath(str(path or ""))
    if not path:
        raise RuntimeError("未指定文件路径")
    if not _in_work_folder(real):
        raise RuntimeError("只允许读取工作文件夹内的文件")
    if not os.path.isfile(real):
        raise RuntimeError("文件不存在：%s" % real)
    with open(real, "rb") as f:
        data = f.read()
    if len(data) > MAX_FILE_BYTES:
        raise RuntimeError("文件大小超过 20MB 上限：%s" % os.path.basename(real))
    r = recognize_file(base64.b64encode(data).decode(), os.path.basename(real),
                       mimetypes.guess_type(real)[0] or "", doc_type_hint)
    r["source_path"] = real
    return r

def read_work_file(path):
    """读取工作文件夹内的原始文件（用于队列缩略图预览）。"""
    real = os.path.abspath(str(path or ""))
    if not _in_work_folder(real) or not os.path.isfile(real):
        raise RuntimeError("文件不可访问")
    if os.path.getsize(real) > MAX_FILE_BYTES:
        raise RuntimeError("文件过大")
    with open(real, "rb") as f:
        return f.read(), mimetypes.guess_type(real)[0] or "application/octet-stream"
MAX_PDF_PAGES = 20                  # PDF 页数上限（防止大文件卡死）
MAX_SHEET_ROWS = 2000               # 每个工作表最多读取行数


def _file_ext(filename):
    """从文件名取小写扩展名。"""
    return os.path.splitext(str(filename or ""))[1].lower()


def _norm_image_b64(data):
    """把任意常见图片规范化为 JPEG（修正方向、限长边 2400），返回 base64。"""
    from PIL import Image, ImageOps
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    if getattr(img, "is_animated", False):
        img.seek(0)  # GIF 只取首帧
    img = img.convert("RGB")
    img.thumbnail((2400, 2400))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _pdf_page_jpeg(page, dpi=110):
    """把 PDF 单页渲染成 JPEG base64（预览用 110dpi，识别用 200dpi）。"""
    import fitz
    from PIL import Image
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0))
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _pdf_extract(data):
    """解析 PDF：文字型直接抽文字；扫描型渲染为多页图片。"""
    import fitz
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        pages = doc.page_count
        if pages > MAX_PDF_PAGES:
            raise RuntimeError("PDF 共 %d 页，超过 %d 页上限，请拆分后再导入" % (pages, MAX_PDF_PAGES))
        texts = [(p.get_text("text") or "").strip() for p in doc]
        text = "\n".join(t for t in texts if t)
        preview = _pdf_page_jpeg(doc[0], dpi=110)
        images = []
        if len(re.sub(r"\s", "", text)) < 30:  # 文字过少，判定为扫描件
            images = [_pdf_page_jpeg(p, dpi=200) for p in doc]
        return {"pages": pages, "text": text, "preview": preview, "images": images}
    finally:
        doc.close()


def _docx_extract(data):
    """读取 Word 正文与表格文字。"""
    import docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for row in tb.rows[:MAX_SHEET_ROWS]:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append("\t".join(cells))
    return "\n".join(parts)


def _sheet_extract(data, ext):
    """读取 Excel/CSV 文本：xlsx 用 openpyxl，xls 用 xlrd，csv 用标准库。"""
    parts = []
    if ext == ".csv":
        import csv
        try:
            txt = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            txt = data.decode("gbk", errors="ignore")
        for i, row in enumerate(csv.reader(io.StringIO(txt))):
            if i >= MAX_SHEET_ROWS:
                break
            cells = [c.strip() for c in row if c.strip()]
            if cells:
                parts.append("\t".join(cells))
        return "\n".join(parts)
    if ext == ".xls":
        import xlrd
        book = xlrd.open_workbook(file_contents=data)
        for sh in book.sheets():
            parts.append("【工作表】" + sh.name)
            for r in range(min(sh.nrows, MAX_SHEET_ROWS)):
                cells = [str(sh.cell_value(r, c)).strip() for c in range(sh.ncols)
                         if str(sh.cell_value(r, c)).strip()]
                if cells:
                    parts.append("\t".join(cells))
        return "\n".join(parts)
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            parts.append("【工作表】" + ws.title)
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= MAX_SHEET_ROWS:
                    break
                cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if cells:
                    parts.append("\t".join(cells))
    finally:
        wb.close()
    return "\n".join(parts)


def _txt_extract(data):
    """读取纯文本，兼容 UTF-8 与 GBK。"""
    for enc in ("utf-8-sig", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _text_recognize(text, doc_type_hint=None):
    """文本型文档识别：文本大模型提取，失败/未配置时走正则兜底。"""
    lines = [x.strip() for x in text.splitlines() if x.strip()][:600]
    if not lines:
        raise RuntimeError("文档中没有可识别的文本内容")
    engine, fields, error = "", None, ""
    if llm_ready():
        try:
            fields = llm_parse_text(lines, doc_type_hint)
            engine = "doc_text"
        except Exception as e:
            error = "文本大模型提取失败(%s)，转正则兜底" % str(e)[:100]
    if fields is None:
        fields = ocr_parse_fields(lines=lines)
        engine = "ocr"
    if not doc_type_hint and fields.get("doc_type") in (None, "", "other"):
        g = _guess_doc_type(" ".join(lines))
        if g != "other":
            fields["doc_type"] = g
    fields, warnings = normalize_recognized(fields, doc_type_hint)
    bump_stat("recognized")
    bump_stat("engine_" + ("llm" if engine.startswith("llm") or engine == "doc_text" else "ocr"))
    bump_stat("type_" + str(fields.get("doc_type") or "other"))
    return {"fields": fields, "warnings": warnings, "engine": engine, "notice": error}


def _scanned_pdf_recognize(images_b64, doc_type_hint=None):
    """扫描版 PDF：多页 OCR 文本合并后统一提取（一份 PDF 视为一份文书）。"""
    lines = []
    for b in images_b64:
        try:
            lines.extend(_ocr_lines_multiscale(base64.b64decode(b)))
        except Exception:
            continue
    if not lines:
        raise RuntimeError("扫描版 PDF 未能提取到文本，请确认页面清晰后重试")
    engine, fields, error = "", None, ""
    if llm_ready():
        try:
            fields = llm_parse_text(lines, doc_type_hint)
            engine = "llm_text"
        except Exception as e:
            error = "多页 OCR + 大模型失败(%s)，转正则兜底" % str(e)[:100]
    if fields is None:
        fields = ocr_parse_fields(lines=lines)
        engine = "ocr"
    if not doc_type_hint and fields.get("doc_type") in (None, "", "other"):
        g = _guess_doc_type(" ".join(lines))
        if g != "other":
            fields["doc_type"] = g
    fields, warnings = normalize_recognized(fields, doc_type_hint)
    bump_stat("recognized")
    bump_stat("engine_" + ("llm" if engine.startswith("llm") else "ocr"))
    bump_stat("type_" + str(fields.get("doc_type") or "other"))
    return {"fields": fields, "warnings": warnings, "engine": engine, "notice": error}


def preview_pdf_page(file_b64: str, filename: str, page: int = 0) -> dict:
    """按需渲染 PDF 指定页，供前端分页预览。

    Args:
        file_b64: PDF 文件内容的 base64 编码。
        filename: 原始文件名，用于校验扩展名。
        page: 页码，0 起始。

    Returns:
        dict: {"preview_b64": JPEG 的 base64, "page": 当前页码, "pages": 总页数}

    Raises:
        RuntimeError: 内容为空、非 PDF、解码失败或页码越界时抛出。
    """
    if not file_b64:
        raise RuntimeError("未收到文件内容")
    if _file_ext(filename) != ".pdf":
        raise RuntimeError("仅 PDF 支持分页预览")
    try:
        data = base64.b64decode(file_b64)
    except Exception:
        raise RuntimeError("文件内容解码失败，请重新选择文件")
    import fitz
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        pages = doc.page_count
        idx = int(page or 0)
        if idx < 0 or idx >= pages:
            raise RuntimeError("页码超出范围（共 %d 页）" % pages)
        return {"preview_b64": _pdf_page_jpeg(doc[idx], dpi=120),
                "page": idx, "pages": pages}
    finally:
        doc.close()


def recognize_file(file_b64, filename, mime, doc_type_hint=None):
    """按文件类型分流识别，统一返回字段、预览图与文本预览。"""
    if not file_b64:
        raise RuntimeError("未收到文件内容")
    try:
        data = base64.b64decode(file_b64)
    except Exception:
        raise RuntimeError("文件内容解码失败，请重新选择文件")
    if len(data) > MAX_FILE_BYTES:
        raise RuntimeError("文件大小超过 20MB 上限，请压缩后再导入")
    ext = _file_ext(filename) or {  # 粘贴/无文件名时按 mime 推断
        "image/jpeg": ".jpg", "image/png": ".png", "application/pdf": ".pdf"
    }.get(str(mime or ""), "")
    src = _save_source_file(data, filename or "")
    if ext in SUPPORTED_IMAGE_EXT:
        b64 = _norm_image_b64(data)
        r = recognize_chain(b64, "image/jpeg", doc_type_hint=doc_type_hint)
        r.update({"preview_b64": b64, "pages": 1, "kind": "image", "text_preview": "",
                  "file_ref": src})
        return r
    if ext == ".pdf":
        info = _pdf_extract(data)
        if info["images"]:
            r = _scanned_pdf_recognize(info["images"], doc_type_hint)
            r["kind"] = "pdf_scan"
        else:
            r = _text_recognize_checked(info["text"], doc_type_hint)
            r["kind"] = "pdf_text"
        r.update({"preview_b64": info["preview"], "pages": info["pages"],
                  "text_preview": info["text"][:1200], "file_ref": src})
        return r
    if ext == ".docx":
        text = _docx_extract(data)
        r = _text_recognize_checked(text, doc_type_hint)
        r.update({"preview_b64": "", "pages": 1, "kind": "docx", "text_preview": text[:1200],
                  "file_ref": src})
        return r
    if ext in (".xlsx", ".xls", ".csv"):
        text = _sheet_extract(data, ext)
        r = _text_recognize_checked(text, doc_type_hint)
        r.update({"preview_b64": "", "pages": 1, "kind": "sheet", "text_preview": text[:1200],
                  "file_ref": src})
        return r
    if ext in (".txt", ".md"):
        text = _txt_extract(data)
        r = _text_recognize_checked(text, doc_type_hint)
        r.update({"preview_b64": "", "pages": 1, "kind": "text", "text_preview": text[:1200],
                  "file_ref": src})
        return r
    raise RuntimeError("暂不支持该文件类型（%s），请使用图片、PDF、Word(docx)、Excel(xlsx/xls/csv) 或 TXT"
                       % (ext or "未知"))


def schema_info():
    """标准契约自描述：前端与集成方从这里取字段定义，不自己硬编码。"""
    return {
        "doc_types": STD_DOC_TYPES,
        "fields": STD_FIELD_LABELS,
        "write_rules": CONFIG.get("rules", DEFAULT_WRITE_RULES),
        "match_keys": CONFIG.get("match_keys", []),
        "field_to_target": FIELD_TO_TARGET,
        "write_target_labels": TARGET_COL_LABELS,
    }

# ---------------- 日报 ----------------

def _report_records(day=None):
    """读取指定日期（默认今天）的 writes.log 记录，供日报与明细 CSV 使用。

    日志超过 5MB 会轮转到 writes.log.1，跨天的记录可能落在旧文件里，需要一起读。
    """
    day = day or _today()
    recs = []
    for path in (LOG_PATH + ".1", LOG_PATH):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                for ln in f:
                    parts = ln.rstrip("\n").split("\t")
                    if not parts or not parts[0].startswith(day):
                        continue
                    parts += [""] * (6 - len(parts))
                    recs.append({"time": parts[0][11:16], "sheet": parts[1], "addr": parts[2],
                                 "value": parts[3], "status": parts[4], "detail": parts[5]})
        except OSError as e:
            _log_error("读取写入日志", e)
    return recs


def _record_category(r):
    """把一行日志归类，供日报统计与明细 CSV 使用。"""
    addr, st = r["addr"], r["status"]
    if addr == "archive":
        return "微盘归档"
    if addr == "fallback":
        return "本地兜底"
    if addr == "issue":
        return "识别/定位问题"
    if st in ("OK", "VERIFY_MISMATCH"):
        return "写表"
    if st == "DENY":
        return "权限拦截"
    if st in ("NOT_CONFIGURED", "COLUMN_NOT_FOUND"):
        return "配置问题"
    if st == "ERROR":
        return "异常"
    return "其他"


def _clean_detail(detail):
    return str(detail or "").replace("|", " · ")


def build_report_markdown():
    st = today_stats()
    recs = _report_records()
    writes_ok = sum(1 for r in recs if _record_category(r) == "写表" and r["status"] == "OK")
    writes_bad = sum(1 for r in recs if _record_category(r) == "写表" and r["status"] == "VERIFY_MISMATCH")
    arch = [r for r in recs if _record_category(r) == "微盘归档"]
    arch_ok = sum(1 for r in arch if r["status"] == "OK")
    arch_bad = sum(1 for r in arch if r["status"] == "FAIL")
    fb = [r for r in recs if _record_category(r) == "本地兜底"]
    fb_ok = sum(1 for r in fb if r["status"] == "OK")
    fb_bad = sum(1 for r in fb if r["status"] == "FAIL")

    # 需人工跟进：去重后按出现次数展示
    problems = {}
    def _add(msg):
        problems[msg] = problems.get(msg, 0) + 1
    for r in recs:
        cat, d = _record_category(r), _clean_detail(r["detail"])
        tag = "%s %s" % (r["sheet"], r["addr"])
        if cat == "权限拦截":
            _add("权限拒绝：%s — %s" % (tag, d))
        elif cat == "配置问题":
            _add("列未配置/找不到：%s — %s" % (tag, d))
        elif cat == "写表" and r["status"] == "VERIFY_MISMATCH":
            _add("回读不一致：%s = %s（%s）" % (tag, r["value"], d))
        elif cat == "微盘归档" and r["status"] == "FAIL":
            _add("微盘上传失败：%s — %s" % (tag, d))
        elif cat == "本地兜底" and r["status"] == "OK":
            _add("未找到微盘案件文件夹，已存本地：%s" % d)
        elif cat == "本地兜底" and r["status"] == "FAIL":
            _add("本地兜底也失败：%s — %s" % (tag, d))
        elif cat == "识别/定位问题":
            _add("%s：%s" % (r["status"], d))
        elif cat == "异常":
            _add("写入异常：%s" % d)

    md = ["## 📋 工作台日报 %s" % _today(), ""]
    md.append("**一、概览**")
    md.append("- 识别材料：%d 份（大模型 %d / 本地OCR兜底 %d）" % (
        st.get("recognized", 0), st.get("engine_llm", 0), st.get("engine_ocr", 0)))
    md.append("- 写表：成功 %d 格，回读不一致 %d 格" % (writes_ok, writes_bad))
    md.append("- 微盘归档：成功 %d 份，本地兜底 %d 份，失败 %d 份" % (arch_ok, fb_ok, arch_bad + fb_bad))
    try:
        pending = pending_archive_list()
        if pending:
            md.append("- 本地待归档：累计 %d 份尚未归档（其中超过提醒期限 %d 份），请在工作台底部状态栏「待归档」中重试或人工处理" % (
                len(pending), len([x for x in pending if x.get("overdue")])))
    except Exception as e:
        _log_error("日报统计待归档", e)
    try:
        folder = scan_work_folder()
        if folder.get("ok"):
            md.append("- 工作文件夹剩余未处理：%d 份" % folder.get("count", 0))
    except Exception:
        pass

    types = [(k, st.get("type_" + k, 0)) for k in STD_DOC_TYPES if st.get("type_" + k, 0)]
    md.append("")
    md.append("**二、材料类型**")
    if types:
        md.append("- " + "｜".join("%s %d 份" % (DOC_TYPE_LABELS.get(k, k), n) for k, n in types))
    else:
        md.append("- 暂无类型统计（统计从本次更新后开始累计）")

    md.append("")
    if problems:
        md.append("**三、需人工跟进（%d 条）**" % len(problems))
        for msg, n in list(problems.items())[:20]:
            md.append("- %s%s" % (msg, (" ×%d" % n) if n > 1 else ""))
        if len(problems) > 20:
            md.append("- …另有 %d 条，见明细 CSV" % (len(problems) - 20))
    else:
        md.append("**三、需人工跟进**")
        md.append("- 今日无需人工跟进 ✅")

    # 明细 CSV（UTF-8 BOM，Excel 直接打开不乱码）
    csv_name = ""
    try:
        os.makedirs(REPORT_DIR, exist_ok=True)
        csv_name = "日报明细_%s.csv" % _today()
        with open(os.path.join(REPORT_DIR, csv_name), "w", encoding="utf-8-sig",
                  newline="") as f:
            w = csv.writer(f)
            w.writerow(["时间", "类别", "子表", "行/单元格", "内容", "状态", "说明"])
            for r in recs:
                w.writerow([r["time"], _record_category(r), r["sheet"], r["addr"],
                            r["value"], r["status"], _clean_detail(r["detail"])])
    except OSError:
        csv_name = ""

    md.append("")
    md.append("**四、明细**")
    if csv_name:
        md.append("- 全部 %d 条明细已保存：daily_report\\%s" % (len(recs), csv_name))
    md.append("")
    md.append("（本日报由工作台自动生成）")
    return "\n".join(md), {"stats": st, "writes": writes_ok + writes_bad, "ok": writes_ok,
                           "fail": writes_bad, "records": len(recs), "csv": csv_name,
                           "archive_ok": arch_ok, "fallback": fb_ok,
                           "archive_fail": arch_bad + fb_bad,
                           "problems": len(problems)}

def sessions_list():
    data = run_cli({}, "message aibot sessions list")
    return data.get("sessions", [])

def export_recognized_csv():
    """把已积累的识别台账（recognized/*.jsonl）合并导出为 CSV，供 Excel 透视统计。"""
    import glob
    files = sorted(glob.glob(os.path.join(RECOGNIZED_DIR, "识别结果_*.jsonl")))
    rows = []
    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        pass
        except Exception:
            pass
    if not rows:
        return {"ok": False, "error": "还没有识别台账数据（识别后会逐条记录）"}
    os.makedirs(REPORT_DIR, exist_ok=True)
    out = os.path.join(REPORT_DIR, "识别台账_%s.csv" %
                       datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    cols = ["time", "source", "doc_type"] + [k for k in STD_FIELDS if k != "doc_type"]
    labels = {"time": "识别时间", "source": "源文件", "doc_type": "文书类型"}
    try:
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow([labels.get(c, STD_FIELD_LABELS.get(c, c)) for c in cols])
            for r in rows:
                w.writerow([r.get(c, "") for c in cols])
    except Exception as e:
        return {"ok": False, "error": "导出失败：%s" % e}
    return {"ok": True, "path": out, "count": len(rows)}

def backup_state_files():
    """启动时备份 state.json / aliases.json，保留最近 7 天，防止状态文件损坏丢失积累数据。"""
    import shutil
    try:
        bdir = os.path.join(ROOT, "backup")
        os.makedirs(bdir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d")
        for name in ("state.json", "aliases.json"):
            src = os.path.join(ROOT, name)
            if os.path.exists(src):
                dst = os.path.join(bdir, "%s.%s.bak" % (name, stamp))
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
        cutoff = time.time() - 7 * 86400
        for fn in os.listdir(bdir):
            fp = os.path.join(bdir, fn)
            try:
                if os.path.isfile(fp) and os.path.getmtime(fp) < cutoff:
                    os.remove(fp)
            except OSError:
                pass
    except Exception:
        pass

def _cleanup_old_data(days=90):
    """启动时清理识别台账/日报目录里超过 90 天的文件，避免长期占用磁盘。"""
    cutoff = time.time() - max(int(days), 1) * 86400
    for d in (RECOGNIZED_DIR, REPORT_DIR):
        if not os.path.isdir(d):
            continue
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            p = os.path.join(d, name)
            try:
                if os.path.isfile(p) and os.path.getmtime(p) < cutoff:
                    os.remove(p)
            except OSError:
                pass


def _prune_processed_files():
    """清理已处理记录里指向已不存在文件的条目（文件被移走/删除后不再累积）。"""
    with _STATE_LOCK:
        st = _load_state_unlocked()
        pf = st.get("processed_files") or {}
        gone = [k for k in pf if not os.path.exists(k)]
        if not gone:
            return
        for k in gone:
            pf.pop(k, None)
        st["processed_files"] = pf
        try:
            _save_state(st)
        except OSError:
            pass


def resolve_chat_id():
    rep = CONFIG["report"]
    if rep.get("chat_id"):
        return rep["chat_id"]
    if rep.get("chat_name"):
        for s in sessions_list():
            if s.get("chat_name") == rep["chat_name"]:
                rep["chat_id"] = s["chat_id"]
                save_config()
                return rep["chat_id"]
        raise RuntimeError("会话列表中找不到群「%s」，请到日报页重新选择" % rep["chat_name"])
    raise RuntimeError("未配置日报推送群，请到日报页选择")

def send_report():
    md, info = build_report_markdown()
    chat_id = resolve_chat_id()
    run_cli({"chat_id": chat_id, "msg_type": "markdown",
             "markdown": {"content": md[:20000]}}, "message aibot send")
    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, "日报_%s.txt" % _today())
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    with _STATE_LOCK:
        st = _load_state_unlocked()
        st["last_report_date"] = _today()
        _save_state(st)
    return {"ok": True, "chat_id": chat_id, "saved": path, "markdown": md, "info": info}

_REPORT_SCHED = {"started": False, "fail": 0}

def _report_scheduler():
    """每日定时推送线程。失败按 5/15/60 分钟退避重试，异常写入 errors.log。"""
    backoff = [300, 900, 3600]
    while True:
        delay = 30
        try:
            rep = CONFIG.get("report", {})
            if rep.get("enabled") and rep.get("time") and (rep.get("chat_id") or rep.get("chat_name")):
                hh, mm = rep["time"].split(":")
                now = datetime.datetime.now()
                if (now.hour, now.minute) >= (int(hh), int(mm)):
                    st = _load_state()
                    if st.get("last_report_date") != _today():
                        send_report()
            _REPORT_SCHED["fail"] = 0
        except Exception as e:
            n = _REPORT_SCHED.get("fail", 0)
            _log_error("日报调度", e)
            _REPORT_SCHED["fail"] = n + 1
            delay = backoff[min(n, len(backoff) - 1)]
        time.sleep(delay)

def _start_report_scheduler():
    """在服务启动后拉起日报线程（避免模块导入即起线程，测试/打包时行为不可控）。"""
    if _REPORT_SCHED.get("started"):
        return
    _REPORT_SCHED["started"] = True
    threading.Thread(target=_report_scheduler, daemon=True, name="report-scheduler").start()

# ---------------- 开机自启 ----------------
# 定时日报依赖程序运行，因此提供「开机自启」开关：
# 在用户的 Windows 启动文件夹放一个批处理，登录系统后自动拉起 start.bat。

# 更名前遗留的自启批处理：升级后必须删除，否则开机会把旧目录的程序一起拉起
_LEGACY_STARTUP_BATS: tuple[str, ...] = ("日志自动化系统.bat",)


def _startup_dir() -> str:
    appdata = os.environ.get("APPDATA") or ""
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu",
                        "Programs", "Startup")


def _startup_bat_path() -> str:
    return os.path.join(_startup_dir(), "工作台.bat")


def _remove_legacy_startup_bats() -> None:
    """删除旧版本名下的自启批处理，避免更名后开机双启。"""
    for name in _LEGACY_STARTUP_BATS:
        path = os.path.join(_startup_dir(), name)
        if not os.path.exists(path):
            continue
        try:
            os.remove(path)
        except OSError:
            # 文件被占用时忽略，下次切换自启开关或重启后会再清理
            pass


def autostart_status():
    return {"enabled": os.path.exists(_startup_bat_path())}

def set_autostart(enabled):
    p = _startup_bat_path()
    if not p:
        return {"ok": False, "error": "无法定位 Windows 启动文件夹"}
    try:
        if enabled:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            # 批处理用 GBK 写，兼容中文路径下的 cmd 解析
            with open(p, "w", encoding="gbk") as f:
                f.write('@echo off\r\nstart "" /min "%s"\r\n'
                        % os.path.join(ROOT, "start.bat"))
            _remove_legacy_startup_bats()
        elif os.path.exists(p):
            os.remove(p)
        return {"ok": True, "enabled": os.path.exists(p)}
    except OSError as e:
        return {"ok": False, "error": str(e)}

# ---------------- HTTP 服务 ----------------

def post_content_ok(ctype):
    """POST 只接受 JSON / 表单上传，挡住跨站页面用普通表单伪造本机请求。"""
    return (ctype or "").split(";")[0].strip().lower() in ("application/json", "multipart/form-data")


def court_search_allowed():
    """立案账号模糊查询是否开放（设置 → 权限设置里的总开关）。

    Returns:
        bool: True 表示允许模糊检索；False 时界面只能手输，接口也拒绝。
    """
    block = (CONFIG.get("permissions") or {}).get("court_search")
    return bool(isinstance(block, dict) and block.get("enabled"))


def apply_write_request(req):
    """写入台账的核心实现（``/api/write`` 与立案回填共用）：改动只进本地待上传队列。

    依次做归属人锁定、行号漂移、列权限与覆盖校验，全部通过才写入本地快照；
    线上表格由用户在「客户台账」页统一上传时才更新。

    Args:
        req: sheet_id、sheet_name、row、updates（[{field, value}]）、match（匹配键）、
            overwrite（是否覆盖已有内容）、archive_on、source_path。

    Returns:
        dict: ok、queued、results；校验不通过时 ok=False 并带原因（need_confirm /
            need_relocate 等），由调用方直接返回给前端。
    """
    req = req if isinstance(req, dict) else {}
    sheet = req.get("sheet_id")
    row_no = int(req.get("row"))
    updates = req.get("updates", [])
    overwrite = bool(req.get("overwrite"))
    # 列映射唯一来源：设置页按子表保存的 mappings[子表名][标准字段] → 表头
    sheet_name = resolve_sheet_name(sheet, req.get("sheet_name") or "")
    mapping = (CONFIG.get("mappings") or {}).get(sheet_name) or {}
    # 写入前强制刷新一次表头并复核目标列标题；读取失败时退回缓存，避免误写相邻列
    fresh_headers = get_header_map(sheet, force=True) or get_header_map(sheet)
    # 归属人锁定：启用后工作台同样不能写入非本人负责的行（本地表格原本已拦）
    if ((CONFIG.get("permissions") or {}).get("owner") or {}).get("enabled"):
        owner_entry = (_load_sheet_cache().get("sheets") or {}).get(sheet_name) or {}
        if owner_entry and _owner_locked(sheet_name, owner_entry, str(row_no)):
            audit_write(sheet_name, row_no, "-", "DENY", "归属人锁定")
            return {
                "ok": False,
                "error": "第 %d 行归属人不是当前操作人，该行已锁定，不能写入。" % row_no}
    # 行号漂移防护：写入前用匹配键复核该行，若已被插行/改行则拒绝写入
    ok_row, drift = verify_row_keys(sheet, row_no, req.get("match"),
                                    hmap=fresh_headers)
    if not ok_row:
        audit_write(sheet_name, row_no, "-", "ROW_DRIFT",
                    "匹配信息已变化")
        return {
            "ok": False, "need_relocate": True, "drift": drift,
            "error": "第 %d 行的客户/债务人/案号已与匹配时不一致（可能有人插行或改行），"
                     "已停止写入以避免写错行。请重新匹配后再写。" % row_no,
            "snapshot": row_snapshot(sheet, row_no)}
    # 列写入权限：启用后按子表校验，服务端强制，前端被绕过也写不进去。
    # 白名单以「列」为准（columns），字段经映射定位到列后判断。
    allowed = permission_allowed_fields(sheet_name, fresh_headers)
    if allowed is not None:
        denied = [STD_FIELD_LABELS.get(u.get("field"), u.get("field"))
                  for u in updates if u.get("field") not in allowed]
        if denied:
            audit_write(sheet_name, row_no, "-", "DENY",
                        "未开放列 %s" % ",".join(denied))
            return {"ok": False,
                    "error": "《%s》未开放写入：%s（可在「设置 → 权限设置」调整）" %
                             (sheet_name or "目标表", "、".join(denied))}
    audit_write(sheet_name, row_no, "-", "REQUEST",
                ",".join(str(u.get("field")) for u in updates))
    results = []
    plan = []
    for u in updates:
        field = u.get("field")
        label = STD_FIELD_LABELS.get(field, field)
        header = mapping.get(field)
        if not header:
            audit_write(sheet_name, row_no, field, "NOT_CONFIGURED", label)
            results.append({
                "field": field, "ok": False, "error_type": "not_configured",
                "error": "《%s》未配置「%s」对应的列，请到设置③配置" % (
                    sheet_name or "目标表", label)})
            continue
        letter, want = resolve_write_column(sheet, header, hmap=fresh_headers)
        if not letter:
            audit_write(sheet_name, row_no, field, "COLUMN_NOT_FOUND", header)
            results.append({
                "field": field, "ok": False, "error_type": "column_not_found",
                "error": "《%s》表头中找不到列「%s」（表头可能刚被改动），请到设置③重新选择" % (
                    sheet_name or "目标表", want or header)})
            continue
        addr = "%s%d" % (letter, row_no)
        val = normalize_value(field, u.get("value"))
        if not val:
            audit_write(sheet_name, row_no, field, "EMPTY_VALUE", addr)
            results.append({
                "field": field, "ok": False, "error_type": "empty_value",
                "error": "「%s」的值为空，已跳过" % label})
            continue
        plan.append({"field": field, "label": label, "letter": letter,
                     "addr": addr, "value": val})
    # 多个字段共用同一列时，同一格写同一个值只写一次
    seen_cells, unique_plan = set(), []
    for p in plan:
        k = (p["addr"], p["value"])
        if k not in seen_cells:
            seen_cells.add(k)
            unique_plan.append(p)
    plan = unique_plan
    # 工作台写入一律先入本地待上传队列：确保本地快照可写（缺失时自动同步一次）
    if plan:
        try:
            _ensure_local_row(sheet_name, row_no)
        except Exception as e:
            audit_write(sheet_name, row_no, "-", "LOCAL_NOT_READY", str(e)[:200])
            return {
                "ok": False,
                "error": "《%s》本地快照不可用：%s\n请先到「本地表格」页点「同步线上」后再写入。" %
                         (sheet_name or "目标表", str(e)[:120])}
    # 覆盖校验：本地表格中目标单元格已有内容（无论是否相同）→ 先让用户确认
    if plan and not overwrite:
        local_vals = _local_row_values(sheet_name, row_no)
        conflicts = []
        for p in plan:
            cur = str(local_vals.get(p["letter"], "") or "").strip()
            if cur:
                conflicts.append({
                    "field": p["field"], "label": p["label"], "addr": p["addr"],
                    "current": cur, "new": p["value"],
                    "same": values_equal(p["field"], p["value"], cur),
                    "protected": False})
        if conflicts:
            audit_write(sheet_name, row_no, "-", "NEED_CONFIRM",
                            ",".join(x["addr"] for x in conflicts))
            return {"ok": False, "need_confirm": True,
                    "conflicts": conflicts,
                    "snapshot": row_snapshot(sheet, row_no, local=True)}
    queued = 0
    if plan:
        q = local_queue_writes(sheet_name, row_no,
                               {p["letter"]: p["value"] for p in plan})
        queued = int(q.get("queued") or 0)
        for p in plan:
            results.append({"field": p["field"], "ok": True, "queued": True,
                            "addr": p["addr"], "value": p["value"],
                            "error_type": ""})
        audit_write(sheet_name, row_no, "-", "LOCAL_QUEUED", "%d 处" % queued)
    if not updates:
        audit_write(sheet_name, row_no, "-", "NOTHING_TO_WRITE", "")
    # 本地写入成功即视为识别完成；需要归档的卡片等归档成功后再标记。
    if results and all(x.get("ok") for x in results) and not req.get("archive_on"):
        mark_processed(req.get("source_path", ""))
    return {"ok": True, "local": True, "queued": queued,
            "pending": local_pending_count(),
            "results": results,
            "snapshot": row_snapshot(sheet, row_no, local=True)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        # 禁止任何缓存：WebView2/浏览器对无缓存头的响应做启发式缓存，
        # 曾导致桌面窗口加载到旧版页面（内嵌画面代码缺失、交互全部失效）
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _request_allowed(self):
        """只接受本机页面发起的请求。

        防两类风险：1) 浏览器里任意网页跨域读取/改写本机数据（Origin 校验）；
        2) 恶意域名解析到 127.0.0.1 的 DNS 重绑定（Host 校验）。
        非浏览器客户端（无 Origin 头）不受影响，仍仅能通过本机回环访问。
        """
        port = self.server.server_address[1]
        hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
        host = (self.headers.get("Host") or "").strip().lower()
        if host and host not in hosts:
            return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin and origin not in ("http://127.0.0.1:%d" % port,
                                     "http://localhost:%d" % port):
            return False
        return True

    def do_GET(self):
        if not self._request_allowed():
            self._send(403, {"error": "forbidden"})
            return
        # 统一兜底：任何未捕获异常都返回 JSON 500，避免连接被直接掐断
        try:
            self._do_get()
        except Exception as e:
            try:
                self._send(500, {"error": str(e)[:300]})
            except Exception:
                pass

    def _do_get(self):
        # 首页允许携带查询参数（浏览器/代理可能追加 ?_=时间戳），否则会 404
        path_only = self.path.split("?", 1)[0]
        if path_only in ("/", "/index.html"):
            with open(os.path.join(STATIC_DIR, "index.html"), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/favicon.ico":
            try:
                with open(os.path.join(STATIC_DIR, "app.ico"), "rb") as f:
                    body = f.read()
            except OSError:
                body = b""
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "image/x-icon")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/schema":
            self._send(200, schema_info())
        elif self.path.startswith("/api/workfile"):
            qs = parse_qs(urlparse(self.path).query)
            path = (qs.get("path") or [""])[0]
            try:
                body, ctype = read_work_file(path)
            except Exception as e:
                self._send(404, {"error": str(e)})
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/config":
            self._send(200, {
                "doc_name": CONFIG["doc_name"], "docid": CONFIG["docid"],
                "llm_ready": llm_ready(), "auth": auth_status(),
                "report": CONFIG["report"], "rules": CONFIG["rules"],
                "mappings": CONFIG.get("mappings", {}),
                "match_keys": CONFIG.get("match_keys", []),
                "business_sheets": CONFIG.get("business_sheets", []),
                "work_folder": CONFIG.get("work_folder", ""),
                "auto_match_score": CONFIG["auto_match_score"],
                "archive": CONFIG.get("archive", {}),
                "permissions": permissions_payload(),
                # 提醒设置需要回填到前端表单，漏掉会导致天数全部显示成默认 7 天
                "remind": CONFIG.get("remind", {}),
                "admin_locked": bool(CONFIG.get("admin_password")),
                "llm": {k: CONFIG["llm"].get(k) for k in ("provider", "model", "base_url", "vision")},
            })
        elif self.path == "/api/auth/status":
            self._send(200, auth_status())
        elif self.path == "/api/local/sheets":
            self._send(200, local_sheets_overview())
        elif self.path == "/api/local/history":
            self._send(200, local_history())
        elif self.path == "/api/permissions/columns":
            self._send(200, permission_columns())
        elif self.path.startswith("/api/permissions/values"):
            qv = parse_qs(urlparse(self.path).query)
            self._send(200, permission_column_values((qv.get("sheet") or [""])[0],
                                                     (qv.get("letter") or [""])[0]))
        elif self.path.startswith("/api/local/rowinfo"):
            q = parse_qs(urlparse(self.path).query)
            try:
                row_no = int((q.get("row") or ["0"])[0] or 0)
            except ValueError:
                row_no = 0
            self._send(200, local_row_info((q.get("sheet") or [""])[0], row_no))
        elif self.path.startswith("/api/remind/list"):
            self._send(200, local_remind_list())
        elif self.path.startswith("/api/local/sheet"):
            q = parse_qs(urlparse(self.path).query)
            name = (q.get("name") or [""])[0]
            kw = (q.get("q") or [""])[0]
            limit = int((q.get("limit") or ["200"])[0] or 200)
            offset = int((q.get("offset") or ["0"])[0] or 0)
            hide_locked = (q.get("hide_locked") or ["0"])[0] in ("1", "true")
            focus_row = int((q.get("focus_row") or ["0"])[0] or 0)
            sort_letter = ((q.get("sort") or [""])[0] or "").strip().upper()
            sort_dir = ((q.get("dir") or [""])[0] or "").strip().lower()
            self._send(200, local_sheet_view(name, kw, limit, offset, hide_locked,
                                             focus_row, sort_letter, sort_dir))
        elif self.path.startswith("/api/archive/check"):
            self._send(200, archive_check(force="force=1" in self.path))
        elif self.path == "/api/auth/init/status":
            self._send(200, auth_init_status())
        elif self.path.split("?")[0] in ("/api/mappings", "/api/target_columns"):
            # 按业务子表返回真实表头 + 已保存映射 + 关键字预填建议（设置页使用）
            try:
                route = self.path.split("?")[0]
                q = parse_qs(urlparse(self.path).query)
                want = (q.get("sheet") or [""])[0]
                infos = _sheet_infos()
                if want:
                    infos = [s for s in infos if want in (s["name"], s["sheet_id"])]
                sheets = []
                for info in infos:
                    sheets.append({
                        "name": info["name"],
                        "sheet_id": info["sheet_id"],
                        "columns": header_columns(info["sheet_id"]),
                        "mapping": (CONFIG.get("mappings") or {}).get(info["name"], {}),
                        "suggested": suggest_mapping(info["sheet_id"]),
                    })
                if route == "/api/target_columns":
                    # 兼容旧前端：只返回第一张子表的列清单
                    first = sheets[0] if sheets else {"columns": []}
                    self._send(200, {"columns": first["columns"],
                                     "doc_name": CONFIG.get("doc_name", "")})
                else:
                    self._send(200, {"doc_name": CONFIG.get("doc_name", ""), "sheets": sheets})
            except Exception as e:
                self._send(500, {"error": str(e)[:300]})
        elif self.path.startswith("/api/auth/qrcode"):
            if os.path.exists(QR_PATH):
                with open(QR_PATH, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send(404, {"error": "二维码尚未生成"})
        elif self.path == "/api/env/check":
            self._send(200, env_check())
        elif self.path == "/api/autostart":
            self._send(200, autostart_status())
        elif self.path == "/api/env/install/status":
            self._send(200, env_install_status())
        elif self.path == "/api/docs/list":
            try:
                self._send(200, {"docs": docs_list()})
            except Exception as e:
                self._send(500, {"error": str(e)})
        elif self.path == "/api/report/sessions":
            try:
                self._send(200, {"sessions": sessions_list()})
            except Exception as e:
                self._send(500, {"error": str(e)})
        elif self.path == "/api/report/preview":
            md, info = build_report_markdown()
            self._send(200, {"markdown": md, "info": info})
        elif self.path == "/api/stats/export":
            self._send(200, export_recognized_csv())
        elif self.path == "/api/court/status":
            # 立案进展查看状态：前端轮询
            self._send(200, {"ok": True, **COURT.status()})
        elif self.path == "/api/court/accounts":
            # 打码账号清单（不含完整号码与密码）
            self._send(200, {"ok": True, "accounts": COURT_ACCOUNTS.list_masked()})
        elif self.path.split("?")[0] == "/api/filing/status":
            # 自动化立案任务状态：前端按 since 增量拉取日志
            qs = parse_qs(urlparse(self.path).query)
            try:
                since = int((qs.get("since") or ["0"])[0] or 0)
            except ValueError:
                since = 0
            self._send(200, {"ok": True, **FILING_TASK.status(since)})
        elif self.path == "/api/filing/history":
            # 最近立案记录（新→旧），供「立案记录」列表展示
            self._send(200, {"ok": True, "items": FILING_TASK.history()})
        elif self.path.split("?")[0] == "/api/filing/profile":
            # 读取材料目录对应的案件信息档案（选目录时自动载入）
            qs = parse_qs(urlparse(self.path).query)
            folder = (qs.get("folder") or [""])[0]
            if not folder:
                self._send(400, {"error": "缺少 folder 参数"})
                return
            self._send(200, FILING_TASK.load_profile(folder))
        elif self.path.split("?")[0] == "/api/court/accounts/search":
            # 账号模糊检索（户名/备注/账号/证件号/类型，服务端匹配，只回打码结果）
            # 权限总开关关闭时服务端也拒绝，避免绕过界面直接调接口
            if not court_search_allowed():
                self._send(403, {"error": "模糊查询未开启，请直接输入账号和密码"})
                return
            q = parse_qs(urlparse(self.path).query)
            self._send(200, {"ok": True, "accounts":
                             COURT_ACCOUNTS.search((q.get("q") or [""])[0])})
        elif self.path.startswith("/api/writes"):
            # 写入记录：按日期读取 writes.log（默认今天），供「记录」页展示
            q = parse_qs(urlparse(self.path).query)
            day = (q.get("date") or [_today()])[0]
            rows = []
            if os.path.exists(LOG_PATH):
                with open(LOG_PATH, "r", encoding="utf-8") as f:
                    for ln in f:
                        parts = ln.rstrip("\n").split("\t")
                        if len(parts) >= 5 and parts[0].startswith(day):
                            rows.append({"time": parts[0], "sheet": parts[1],
                                         "addr": parts[2], "value": parts[3],
                                         "status": parts[4],
                                         "detail": parts[5] if len(parts) > 5 else ""})
            rows.reverse()
            self._send(200, {"date": day, "rows": rows})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._request_allowed():
            self._send(403, {"error": "forbidden"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            # 请求体上限：识别接口会带 base64 文件，正常远低于该值；
            # 无上限时一个超大请求就能把进程内存打满
            if length > MAX_BODY_BYTES:
                self._send(413, {"error": "请求体过大（上限 %d MB）"
                                          % (MAX_BODY_BYTES // (1024 * 1024))})
                return
            # 只接受 JSON / 表单上传：跨站页面即便伪造请求也带不了 application/json，
            # 配合下面的 Origin 校验堵住「网页里发一个请求就能改动本机状态」的入口
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not post_content_ok(ctype):
                self._send(415, {"error": "仅接受 application/json 请求"})
                return
            req = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/api/recognize":
                hint = req.get("doc_type_hint", "")
                if req.get("file_b64"):
                    # 新入口：支持图片 / PDF / Word / Excel / TXT
                    res = recognize_file(req.get("file_b64", ""),
                                         req.get("filename", ""),
                                         req.get("mime", ""), hint)
                    log_recognized(res, req.get("filename", ""))
                    self._send(200, res)
                else:
                    # 兼容旧入口：纯图片 base64
                    img = req.get("image_b64", "")
                    mime = req.get("mime", "image/jpeg")
                    res = recognize_chain(img, mime, doc_type_hint=hint)
                    log_recognized(res, "")
                    self._send(200, res)
            elif self.path == "/api/recognize_path":
                res = recognize_path(req.get("path", ""), req.get("doc_type_hint", ""))
                log_recognized(res, req.get("path", ""))
                self._send(200, res)
            elif self.path == "/api/llm/test":
                # 识别引擎「测试连接」：用表单当前值发最小请求，不落盘
                self._send(200, llm_test_connection(
                    req.get("model"), req.get("base_url"), req.get("api_key")))
            elif self.path == "/api/workfolder/scan":
                self._send(200, scan_work_folder())
            elif self.path == "/api/preview_page":
                # PDF 分页预览：按页渲染，避免一次返回全部页面
                if req.get("path"):
                    # 工作文件夹导入的卡片没有前端 base64，直接从本地文件读取
                    p = os.path.abspath(str(req.get("path")))
                    if not _in_work_folder(p) or not os.path.isfile(p):
                        raise RuntimeError("文件不可访问")
                    with open(p, "rb") as f:
                        b64 = base64.b64encode(f.read()).decode()
                    self._send(200, preview_pdf_page(b64, os.path.basename(p),
                                                     req.get("page", 0)))
                else:
                    self._send(200, preview_pdf_page(req.get("file_b64", ""),
                                                     req.get("filename", ""),
                                                     req.get("page", 0)))
            elif self.path == "/api/open_url":
                # 用系统默认浏览器打开企微授权页（仅允许企微官方域名，防滥用）
                import webbrowser
                url = str(req.get("url", ""))
                if not url.startswith("https://work.weixin.qq.com/"):
                    self._send(400, {"error": "仅支持打开企业微信官方链接"})
                else:
                    webbrowser.open(url)
                    self._send(200, {"ok": True})
            elif self.path == "/api/auth/init":
                self._send(200, auth_init_start())
            elif self.path == "/api/auth/rebind":
                self._send(200, auth_rebind(req.get("mode", "interactive")))
            elif self.path == "/api/match":
                self._send(200, {"candidates": match_rows(req.get("fields", {}))})
            elif self.path == "/api/local/sync":
                self._send(200, {"ok": True,
                                 "result": sync_local_sheets(req.get("names") or None),
                                 "overview": local_sheets_overview()})
            elif self.path == "/api/local/columns":
                name = req.get("sheet", "")
                with _SHEET_CACHE_LOCK:
                    hidden_cfg = CONFIG.setdefault("local_table", {}).setdefault("hidden", {})
                    if req.get("reset"):
                        hidden_cfg.pop(name, None)
                    else:
                        hidden_cfg[name] = list(req.get("hidden") or [])
                    save_config()
                self._send(200, {"ok": True})
            elif self.path == "/api/local/edit":
                self._send(200, local_edit_cell(req.get("sheet", ""), req.get("row"),
                                                req.get("letter", ""), req.get("value", "")))
            elif self.path == "/api/local/rowcolor":
                # 行标色：local 模式写线上表格；crm 模式写数据库（其他人同步后同样显示）
                if _storage_mode() == "crm":
                    self._send(200, crm_row_color_set(req.get("sheet", ""), req.get("row"),
                                                      req.get("color", "none")))
                else:
                    self._send(200, local_row_color_set(req.get("sheet", ""), req.get("row"),
                                                        req.get("color", "none")))
            elif self.path == "/api/local/note/add":
                # 跟踪备注：一行一条写入「跟进记录」子表，业务行备注列只留最新摘要
                self._send(200, local_note_add(req.get("sheet", ""), req.get("row"),
                                               req.get("content", ""),
                                               req.get("date", ""),
                                               str(req.get("nonce") or "")))
            elif self.path == "/api/local/note/list":
                self._send(200, local_note_list(req.get("sheet", ""), req.get("row"),
                                                req.get("offset", 0),
                                                req.get("limit", 5)))
            elif self.path == "/api/local/revert":
                self._send(200, local_revert(req.get("sheet") or None))
            elif self.path == "/api/local/upload":
                self._send(200, local_upload(bool(req.get("dry_run", True)),
                                             req.get("overwrite") or [],
                                             req.get("include") or []))
            elif self.path == "/api/local/pending":
                # 未提交变动清单：供本地表格页一键查看与定位
                self._send(200, {"ok": True, **local_pending_list()})
            elif self.path == "/api/local/search":
                # 跨全部子表检索
                self._send(200, {"ok": True, **local_search(req.get("q", ""),
                                                             int(req.get("limit") or 300))})
            elif self.path == "/api/court/start":
                # 启动立案进展查询：凭据仅在内存中传给后台线程，不落盘
                account_type = str(req.get("account_type") or "personal")
                account = str(req.get("account") or "")
                password = str(req.get("password") or "")
                if req.get("account_id"):
                    # 已存账号：在本机解密完整凭据，前端只见过打码号码
                    resolved = COURT_ACCOUNTS.resolve(str(req["account_id"]))
                    if resolved is None:
                        self._send(400, {"error": "账号解密失败或不存在，请重新导入"})
                        return
                    account_type, account, password = resolved
                self._send(200, {"ok": True, **COURT.start(
                    account_type=account_type, account=account, password=password,
                )})
            elif self.path == "/api/court/cancel":
                # 取消立案进展查询
                self._send(200, {"ok": True, **COURT.cancel()})
            elif self.path == "/api/court/rect":
                # 前端上报「我的立案」区域矩形：移动/隐藏嵌入的面板窗口
                COURT.set_view_rect(
                    float(req.get("x") or 0), float(req.get("y") or 0),
                    float(req.get("w") or 0), float(req.get("h") or 0),
                    dpr=float(req.get("dpr") or 0),
                    hide=bool(req.get("hide")),
                )
                self._send(200, {"ok": True})
            elif self.path == "/api/court/accounts":
                # 打码账号清单（不含完整号码与密码）
                self._send(200, {"ok": True,
                                 "accounts": COURT_ACCOUNTS.list_masked()})
            elif self.path == "/api/court/accounts/detail":
                # 选中账号后回填表单：给真实账号，密码仍留在后端（登录按 ID 解密）
                if not court_search_allowed():
                    self._send(403, {"error": "模糊查询未开启，请直接输入账号和密码"})
                    return
                info = COURT_ACCOUNTS.detail(str(req.get("id") or ""))
                if info is None:
                    self._send(404, {"error": "账号不存在或解密失败"})
                    return
                self._send(200, {"ok": True, "account": info})
            elif self.path == "/api/court/accounts/match":
                # 手输凭据是否已在账号库：不在时前端弹「添加账号」
                hit = COURT_ACCOUNTS.match_credentials(
                    str(req.get("holder_name") or ""),
                    str(req.get("account") or ""),
                    str(req.get("password") or ""),
                )
                self._send(200, {"ok": True, "found": hit is not None,
                                 "account": hit})
            elif self.path == "/api/court/accounts/add":
                # 手输账号入库（与导入同一条链路：DPAPI 加密后落盘）
                row = {
                    "account_type": str(req.get("account_type") or "personal"),
                    "holder_name": str(req.get("holder_name") or "").strip(),
                    "account": str(req.get("account") or "").strip(),
                    "password": str(req.get("password") or ""),
                    "cert_number": str(req.get("cert_number") or "").strip(),
                    "remark": str(req.get("remark") or "").strip(),
                }
                if row["account_type"] not in ("personal", "legal", "lawyer"):
                    self._send(400, {"error": "账号类型无效"})
                    return
                if not row["account"] or not row["password"]:
                    self._send(400, {"error": "账号和密码不能为空"})
                    return
                try:
                    COURT_ACCOUNTS.import_rows([row])
                except OSError as error:
                    self._send(400, {"error": "账号保存失败：%s" % error})
                    return
                saved = COURT_ACCOUNTS.match_credentials(row["holder_name"],
                                                         row["account"],
                                                         row["password"])
                self._send(200, {"ok": True, "account": saved})
            elif self.path == "/api/court/accounts/template":
                # 账号导入模板（与原立案工具同列格式，两个项目可互相导入）
                try:
                    data = court_query.build_account_template()
                    self._send(200, {"ok": True, "filename": "立案账号导入模板.xlsx",
                                     "content_b64": base64.b64encode(data).decode("ascii")})
                except (ValueError, OSError) as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/court/accounts/import":
                # 导入账号文件（base64 上传，服务端解析后加密落盘）
                try:
                    rows = court_query.parse_account_file(
                        str(req.get("filename") or ""),
                        base64.b64decode(req.get("content_b64") or ""),
                    )
                    added = COURT_ACCOUNTS.import_rows(rows)
                    self._send(200, {"ok": True, "added": added,
                                     "accounts": COURT_ACCOUNTS.list_masked()})
                except (ValueError, OSError) as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/court/accounts/delete":
                # 删除已存账号（按 ID），并一并清除该账号的自动立案登录会话
                account_id = str(req.get("id") or "")
                # 先取详情（删除后即查不到），用于定位该账号的会话文件
                try:
                    detail = COURT_ACCOUNTS.detail(account_id)
                except Exception:
                    detail = None
                removed = COURT_ACCOUNTS.delete(account_id)
                if removed == 0:
                    self._send(404, {"error": "账号不存在"})
                    return
                session_cleared = False
                if detail and FILING_TASK is not None and detail.get("account"):
                    try:
                        session_cleared = bool(FILING_TASK.forget_session(
                            str(detail.get("account_type") or ""),
                            str(detail.get("account") or ""),
                        ))
                    except Exception as error:
                        _log_error("删除账号后清理登录会话", error)
                self._send(200, {"ok": True, "session_cleared": session_cleared,
                                 "accounts": COURT_ACCOUNTS.list_masked()})
            elif self.path == "/api/filing/scan":
                # 扫描案件文件夹：材料归类 + 按需解析起诉状（LLM 未配置时跳过解析）
                folder = str(req.get("folder") or "").strip()
                if not folder:
                    self._send(400, {"error": "请先选择案件文件夹"})
                    return
                try:
                    self._send(200, FILING_TASK.prepare(
                        folder,
                        parse_complaint=bool(req.get("parse", True)) and llm_ready(),
                    ))
                except (ValueError, OSError) as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/filing/start":
                # 启动立案：凭据按账号 ID 在服务端解密，前端只见过打码号码
                account_type = str(req.get("account_type") or "personal")
                account = str(req.get("account") or "")
                password = str(req.get("password") or "")
                holder = str(req.get("holder_name") or "").strip()
                if req.get("account_id"):
                    resolved = COURT_ACCOUNTS.resolve(str(req["account_id"]))
                    if resolved is None:
                        self._send(400, {"error": "账号解密失败或不存在，请重新导入"})
                        return
                    account_type, account, password = resolved
                    detail = COURT_ACCOUNTS.detail(str(req["account_id"])) or {}
                    holder = str(detail.get("holder_name") or holder)
                if not account or not password:
                    self._send(400, {"error": "请先选择账号库中的账号，或手输账号与密码"})
                    return
                try:
                    self._send(200, FILING_TASK.start(
                        dict(req.get("case") or {}),
                        account_type, account, password, holder,
                        generate_docs=bool(req.get("generate_docs", True)),
                    ))
                except ValueError as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/filing/login":
                # 「登录/保存」：只完成人工登录并保存会话，不开始立案；
                # 登录成功后自动把账号写入账号库（用户已确认复刻原工具行为）
                account_type = str(req.get("account_type") or "personal")
                account = str(req.get("account") or "")
                password = str(req.get("password") or "")
                holder = str(req.get("holder_name") or "").strip()
                if req.get("account_id"):
                    resolved = COURT_ACCOUNTS.resolve(str(req["account_id"]))
                    if resolved is None:
                        self._send(400, {"error": "账号解密失败或不存在，请重新导入"})
                        return
                    account_type, account, password = resolved
                    detail = COURT_ACCOUNTS.detail(str(req["account_id"])) or {}
                    holder = str(detail.get("holder_name") or holder)
                if not account or not password:
                    self._send(400, {"error": "请先填写账号与密码，或从账号库选择"})
                    return
                try:
                    self._send(200, FILING_TASK.start_login(
                        account_type, account, password, holder,
                        remember=bool(req.get("remember", True)),
                    ))
                except ValueError as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/filing/profile":
                # 「💾 保存案件信息」：表单存档到本机档案目录（目录路径哈希命名）
                folder = str(req.get("folder") or "").strip()
                if not folder:
                    self._send(400, {"error": "请先在①诉讼材料中选择有效的材料目录"})
                    return
                try:
                    self._send(200, FILING_TASK.save_profile(
                        folder, dict(req.get("fields") or {})
                    ))
                except (ValueError, OSError) as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/filing/copy_in":
                # 「＋ 上传材料」：把所选文件复制到材料目录（同名自动改名不覆盖）
                try:
                    self._send(200, FILING_TASK.copy_into_folder(
                        str(req.get("folder") or ""),
                        str(req.get("file") or ""),
                    ))
                except (ValueError, OSError) as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/filing/delete_files":
                # 「－ 删除所选」：从磁盘永久删除（前端已二次确认），仅限当前材料目录内
                paths = req.get("paths")
                if not isinstance(paths, list):
                    self._send(400, {"error": "参数 paths 必须为文件路径数组"})
                    return
                try:
                    self._send(200, FILING_TASK.delete_files(
                        [str(p) for p in paths], folder=str(req.get("folder") or "")))
                except (ValueError, FileNotFoundError, OSError) as error:
                    self._send(400, {"error": str(error)})
            elif self.path == "/api/filing/ledger/match":
                # 台账回填「重新匹配」：按卡②当前表单的原告/被告重算候选行，
                # 只返回候选与现值，写入仍走 /api/write（覆盖确认/权限/漂移校验同源）
                self._send(200, filing_ledger_suggest(
                    dict(req.get("case") or {}),
                    str(req.get("court") or ""),
                    str(req.get("filed_on") or ""),
                ))
            elif self.path == "/api/filing/ledger/apply":
                # 点「完成/归档」时自动回填台账：唯一匹配行里为空的格子写入本地待上传队列
                self._send(200, filing_ledger_apply(dict(req or {})))
            elif self.path == "/api/filing/archive/plan":
                # 自动立案归档清单：定位微盘案件文件夹 + 列出将归档的文件（只读）
                self._send(200, filing_archive_plan(dict(req or {})))
            elif self.path == "/api/filing/archive/run":
                # 自动立案归档：逐份上传到「证据材料 / 法律文书」，失败统一落本地待归档
                self._send(200, filing_archive_run(dict(req or {})))
            elif self.path == "/api/filing/archive/enqueue":
                # 自动立案归档（后台队列）：入队即返回，上传在后台逐份进行
                self._send(200, archive_enqueue(dict(req or {})))
            elif self.path == "/api/archive/jobs":
                # 后台归档队列：最近的任务、进度与逐份结果
                self._send(200, archive_jobs())
            elif self.path == "/api/archive/index/status":
                # 微盘目录快照状态（只读本地快照，不发微盘请求）
                self._send(200, disk_index_status())
            elif self.path == "/api/archive/index/refresh":
                # 手动刷新微盘目录快照（在后台进行，前端轮询 status 查看进度）
                self._send(200, {"ok": True, "started": refresh_disk_index_async(force=True)})
            elif self.path == "/api/filing/ack":
                # 人工完成（补传材料 / 浏览器内提交）后放行工作线程
                self._send(200, FILING_TASK.ack_manual())
            elif self.path == "/api/filing/abort":
                # 中止立案任务（浏览器窗口由流程自行关闭）
                self._send(200, FILING_TASK.abort())
            elif self.path == "/api/local/rollback":
                self._send(200, local_rollback(int(req.get("index") or 0),
                                               req.get("overwrite") or [],
                                               str(req.get("batch_id") or "")))
            elif self.path == "/api/archive/locate":
                self._send(200, locate_case_folder(req.get("sheet_name", ""),
                                                   req.get("client_name", ""),
                                                   req.get("debtor_name", ""),
                                                   force=bool(req.get("force")),
                                                   row=int(req.get("row") or 0)))
            elif self.path == "/api/archive/fallback":
                try:
                    r = save_fallback(req.get("file_ref", ""), req.get("sheet_name", ""),
                                      req.get("row", ""), req.get("client_name", ""),
                                      req.get("debtor_name", ""),
                                      req.get("filename", ""),
                                      req.get("source_path", ""),
                                      subfolder=req.get("subfolder", "") or classify_material(
                                          req.get("doc_type", ""),
                                          req.get("filename", ""),
                                          req.get("text", "")),
                                      reason=str(req.get("reason") or ""))
                    audit_write(req.get("sheet_name", ""), req.get("row", ""),
                                "fallback", "OK",
                                "%s|%s|%s" % (req.get("client_name", ""),
                                              req.get("debtor_name", ""), r.get("path", "")))
                    self._send(200, r)
                except Exception as e:
                    audit_write(req.get("sheet_name", ""), req.get("row", ""),
                                "fallback", "FAIL", str(e)[:200])
                    self._send(200, {"ok": False, "error": str(e)})
            elif self.path == "/api/archive/pending/list":
                # 本地待归档清单（底部状态栏角标与「待归档」窗口共用；只读，顺带撤销失效登记）
                self._send(200, pending_archive_summary())
            elif self.path == "/api/archive/pending/retry":
                try:
                    self._send(200, pending_archive_retry(req))
                except Exception as e:
                    audit_write("", "", "archive", "FAIL", "待归档重试：%s" % str(e)[:200])
                    self._send(200, {"ok": False, "error": str(e)})
            elif self.path == "/api/archive/pending/open":
                # 在资源管理器中打开本地待归档目录（不存在时先建）
                try:
                    path = fallback_archive_dir()
                    os.makedirs(path, exist_ok=True)
                    os.startfile(path)
                    self._send(200, {"ok": True, "path": path})
                except Exception as e:
                    self._send(200, {"ok": False, "error": "打开目录失败：%s" % e})
            elif self.path == "/api/archive/upload":
                try:
                    r = archive_upload(req.get("file_ref", ""), req.get("sheet_name", ""),
                                       req.get("folder_id", ""), req.get("subfolder", ""),
                                       req.get("doc_type", ""), req.get("filename", ""),
                                       req.get("text", ""), req.get("source_path", ""),
                                       req.get("space_name", ""),
                                       req.get("client_name", ""), req.get("debtor_name", ""))
                    # 上传失败转本地兜底时按「本地兜底」入账；兜底也未启用才是失败
                    if r.get("fallback"):
                        audit_write(req.get("sheet_name", ""), req.get("row", ""), "fallback", "OK",
                                    "%s|%s|%s" % (req.get("client_name", ""),
                                                  req.get("debtor_name", ""), r.get("path", "")))
                    elif r.get("ok") is False:
                        audit_write(req.get("sheet_name", ""), req.get("row", ""), "archive",
                                    "FAIL", str(r.get("error") or "")[:200])
                    else:
                        audit_write(req.get("sheet_name", ""), req.get("row", ""), "archive", "OK",
                                    "%s|%s|%s/%s%s" % (req.get("client_name", ""),
                                                      req.get("debtor_name", ""),
                                                      r.get("subfolder"), r.get("file_name"),
                                                      "（已存在，跳过）" if r.get("skipped") else ""))
                    self._send(200, r)
                except Exception as e:
                    audit_write(req.get("sheet_name", ""), req.get("row", ""), "archive",
                                "FAIL", str(e)[:200])
                    self._send(200, {"ok": False, "error": str(e)})
            elif self.path == "/api/issue":
                # 前端上报“需人工跟进”的问题（未匹配业务行、识别失败等），进日报
                try:
                    audit_write(req.get("sheet_name", ""), req.get("row", 0), "issue",
                                str(req.get("kind") or "问题")[:20],
                                ("客户:%s 债务人:%s %s %s" % (
                                    req.get("client_name", ""), req.get("debtor_name", ""),
                                    req.get("filename", ""), req.get("detail", "")))[:200])
                    self._send(200, {"ok": True})
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
            elif self.path == "/api/search_names":
                self._send(200, {"hits": search_names(req.get("keyword", ""))})
            elif self.path == "/api/alias_learn":
                ok = learn_alias(req.get("role", ""), req.get("raw", ""), req.get("target", ""))
                self._send(200, {"ok": ok})
            elif self.path == "/api/aliases":
                lib = aliases_load()
                self._send(200, {"client": lib["client"], "debtor": lib["debtor"]})
            elif self.path == "/api/alias_delete":
                self._send(200, {"ok": alias_delete(req.get("role", ""), req.get("raw", ""))})
            elif self.path == "/api/mark_processed":
                mark_processed(req.get("path", ""))
                self._send(200, {"ok": True})
            elif self.path == "/api/file/exists":
                # 队列恢复用：只确认工作文件夹内的文件是否仍然存在
                paths = req.get("paths") or []
                existing = []
                for p in paths[:200]:
                    real = os.path.abspath(str(p or ""))
                    if _in_work_folder(real) and os.path.isfile(real):
                        existing.append(p)
                self._send(200, {"paths": existing})
            elif self.path == "/api/file/delete":
                # 彻底删除本地文件：仅允许工作文件夹或上传副本，避免误删其他目录
                p = str(req.get("path") or "").strip()
                ap = os.path.abspath(p) if p else ""
                wf = _work_folder()
                allowed = [os.path.abspath(UPLOAD_DIR) + os.sep]
                if wf:
                    allowed.append(os.path.abspath(wf) + os.sep)
                if not ap or not os.path.isfile(ap):
                    self._send(200, {"ok": False, "error": "文件不存在或已被移动"})
                elif not any(ap.startswith(a) for a in allowed):
                    self._send(200, {"ok": False, "error": "仅支持删除工作文件夹或上传副本内的文件"})
                else:
                    try:
                        # 优先移入回收站（可撤销），失败再退回普通删除
                        recycled = _delete_to_recycle_bin(ap)
                        if not recycled:
                            os.remove(ap)
                        with _STATE_LOCK:
                            st = _load_state_unlocked()
                            (st.get("processed_files") or {}).pop(_norm_path(ap), None)
                            _save_state(st)
                        self._send(200, {"ok": True, "recycled": recycled})
                    except Exception as e:
                        self._send(200, {"ok": False, "error": str(e)})
            elif self.path == "/api/write":
                # 写入逻辑在 apply_write_request 中，立案回填与手动写入共用同一套校验
                self._send(200, apply_write_request(dict(req or {})))

            elif self.path == "/api/headers":
                self._send(200, {"headers": get_header_map(req.get("sheet_id"))})
            elif self.path == "/api/remind/save":
                self._send(200, _remind_save(req))
            elif self.path == "/api/remind/ignore":
                self._send(200, _remind_ignore(req))
            elif self.path == "/api/permissions":
                enabled = bool(req.get("enabled"))
                sheets_in = req.get("sheets") or {}
                pwd = str(req.get("password") or "")
                new_pwd = str(req.get("new_password") or "")
                locked = bool(CONFIG.get("admin_password"))
                if locked and not _verify_password(pwd):
                    self._send(200, {"ok": False, "error": "管理员口令不正确"})
                    return
                if not locked and enabled and len(pwd) < 4:
                    self._send(200, {"ok": False,
                                     "error": "首次启用权限需设置至少 4 位管理员口令"})
                    return
                if locked and new_pwd and len(new_pwd) < 4:
                    self._send(200, {"ok": False, "error": "新口令至少 4 位"})
                    return
                # 只接受业务子表 + 允许写入的字段，避免脏数据写进配置
                sheets = {}
                for s, fs in sheets_in.items():
                    if s not in (CONFIG.get("business_sheets") or []):
                        continue
                    sheets[s] = [f for f in (fs or []) if f in WRITABLE_FIELDS]
                # 按列字母的白名单：覆盖该表全部列，只接受本地快照里真实存在的列
                biz = CONFIG.get("business_sheets") or []
                cols_in = req.get("columns")
                columns = {}
                if isinstance(cols_in, dict):
                    cache = _load_sheet_cache()
                    for s, ls in cols_in.items():
                        if s not in biz:
                            continue
                        entry = (cache.get("sheets") or {}).get(s) or {}
                        valid = {h.get("letter") for h in (entry.get("headers") or [])}
                        columns[s] = [l for l in (ls or []) if l in valid]
                # 归属人锁定：当前操作人 + 每张表的「归属人列」
                owner_in = req.get("owner") if isinstance(req.get("owner"), dict) else {}
                owner_sheets = {}
                for s, v in (owner_in.get("sheets") or {}).items():
                    if s not in biz:
                        continue
                    if isinstance(v, dict):
                        letter = str(v.get("letter") or "")
                        names = [str(x).strip()[:50] for x in (v.get("names") or [])
                                 if str(x).strip()][:300]
                    else:  # 兼容旧格式：只传列字母
                        letter, names = str(v or ""), []
                    if letter:
                        owner_sheets[s] = {"letter": letter, "names": names}
                # 当前操作人手机号：只保留数字（水印展示时前端再打码），限制长度防止脏数据
                owner_phone = re.sub(r"\D", "", str(owner_in.get("phone") or ""))[:20]
                owner = {"enabled": bool(owner_in.get("enabled")),
                         "name": str(owner_in.get("name") or "").strip()[:50],
                         "phone": owner_phone,
                         "sheets": owner_sheets}
                # 立案账号模糊查询总开关：默认关闭，未传该字段时保持关闭
                court_in = req.get("court_search")
                court_search = {"enabled": bool((court_in or {}).get("enabled"))} \
                    if isinstance(court_in, dict) else \
                    {"enabled": bool((CONFIG.get("permissions") or {})
                                     .get("court_search", {}).get("enabled"))}
                CONFIG["permissions"] = {"enabled": enabled, "sheets": sheets,
                                         "columns": columns, "owner": owner,
                                         "court_search": court_search}
                if locked and new_pwd:
                    CONFIG["admin_password"] = _hash_password(new_pwd)
                elif not locked and pwd:
                    CONFIG["admin_password"] = _hash_password(pwd)
                save_config()
                self._send(200, {"ok": True, "permissions": CONFIG["permissions"]})
            elif self.path == "/api/config/set":
                # 多个字段共用同一列由用户自行决定：这里只提示、不拦截，写入时排在后面的字段覆盖前面的
                warn = validate_mappings(req["mappings"]) if "mappings" in req else ""
                for key in ("llm", "report", "rules", "mappings", "match_keys",
                            "auto_match_score", "docid", "doc_name", "business_sheets",
                            "archive", "work_folder", "local_table", "notes"):
                    if key in req:
                        val = req[key]
                        # 类型校验：这些值写坏后会在下次启动时把程序直接搞崩
                        if key in ("llm", "report", "rules", "archive", "local_table",
                                   "mappings", "notes") \
                                and not isinstance(val, dict):
                            continue
                        if key == "mappings" and not all(isinstance(v, dict) for v in val.values()):
                            continue
                        if key in ("match_keys", "business_sheets"):
                            if not isinstance(val, list):
                                continue
                            req[key] = [str(x).strip() for x in val if str(x).strip()]
                        if key == "auto_match_score":
                            try:
                                req[key] = max(0.3, min(1.0, float(val)))
                            except (TypeError, ValueError):
                                continue
                        if key in ("docid", "doc_name", "work_folder") and not isinstance(val, str):
                            continue
                        if key == "llm":
                            CONFIG["llm"].update(req[key])
                        elif key == "report":
                            CONFIG["report"].update(req[key])
                        elif key in ("archive", "local_table"):
                            val = req[key] if isinstance(req[key], dict) else {}
                            CONFIG.setdefault(key, {})
                            CONFIG[key].update(val)
                            if isinstance(val.get("spaces"), dict):
                                CONFIG[key].setdefault("spaces", {})
                                CONFIG[key]["spaces"].update(val["spaces"])
                            if isinstance(val.get("fallback"), dict):
                                CONFIG[key].setdefault("fallback", {})
                                CONFIG[key]["fallback"].update(val["fallback"])
                            if isinstance(val.get("pending"), dict):
                                CONFIG[key].setdefault("pending", {})
                                CONFIG[key]["pending"].update(val["pending"])
                        elif key == "mappings":
                            CONFIG["mappings"] = req[key] if isinstance(req[key], dict) else {}
                        else:
                            CONFIG[key] = req[key]
                save_config()
                _HEADER_CACHE.clear()
                _SHEET_NAME_CACHE.clear()
                _SUB_CACHE.clear()
                _LOCATE_CACHE.clear()
                _clear_name_index()
                _clear_workbook_cache()
                self._send(200, {"ok": True, "warning": warn})
            elif self.path == "/api/report/send":
                self._send(200, send_report())
            elif self.path == "/api/stats/export":
                # 前端「导出识别台账」按钮走 POST，这里与 GET 保持一致
                self._send(200, export_recognized_csv())
            elif self.path == "/api/autostart":
                self._send(200, set_autostart(bool(req.get("enabled"))))
            elif self.path == "/api/env/install":
                self._send(200, env_install_start(req.get("target", "")))
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:
            _log_error("API %s" % self.path, e)
            if self.path == "/api/write":
                audit_write("?", 0, "-", "ERROR", str(e))
            self._send(500, {"error": str(e)})

def _cleanup_webview_bak(keep_days=1):
    """清理 court/webview 下残留的浏览器 profile 备份目录。

    EBWebView_bak_YYYYMMDD 这类目录不是本程序生成的（代码中无创建逻辑），
    疑似 WebView2 数据目录被外部改名/手动备份后的残留；每个可占几十 MB。
    当前使用的 profile 目录名是 EBWebView（不带 _bak_ 后缀），不受影响。
    """
    webview_dir = os.path.join(ROOT, "court", "webview")
    if not os.path.isdir(webview_dir):
        return
    cutoff = time.time() - max(int(keep_days), 1) * 86400
    try:
        names = os.listdir(webview_dir)
    except OSError:
        return
    for name in names:
        # 精确匹配备份模式，避免通配符误伤浏览器正在使用的数据目录
        if not name.startswith("EBWebView_bak_"):
            continue
        path = os.path.join(webview_dir, name)
        if not os.path.isdir(path):
            continue
        try:
            if os.path.getmtime(path) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            continue


def _cleanup_cli_logs(keep_days=7):
    """清理企微 CLI 的历史日志，避免 DEBUG 日志长期堆积。

    Args:
        keep_days: 保留天数，早于该天数的 ww.log.* 会被删除。
    """
    log_dir = os.path.join(ROOT, "tools", "wecom-home", "logs")
    if not os.path.isdir(log_dir):
        return
    cutoff = time.time() - keep_days * 86400
    try:
        names = os.listdir(log_dir)
    except OSError:
        return
    for name in names:
        if not name.startswith("ww.log"):
            continue
        path = os.path.join(log_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
        except OSError:
            continue


def start_server():
    _prepare_cli_dirs()  # 启动即校验/清理 CLI 配置目录，避免带着坏状态进授权
    _cleanup_cli_logs(7)  # 清理超过 7 天的 CLI 日志
    _cleanup_webview_bak(1)  # 清理浏览器 profile 备份残留（EBWebView_bak_*）
    purge_stale_uploads()  # 兜底清理过期本地副本
    backup_state_files()  # 每日备份状态文件，保留 7 天
    _cleanup_old_data(90)  # 台账/日报保留 90 天
    _prune_processed_files()  # 清理已不存在文件的处理记录
    _start_report_scheduler()  # 服务启动后再拉起日报定时线程
    _start_pending_scheduler()  # 本地待归档的定时重试
    _load_archive_jobs()  # 读回上次运行的归档记录（未完成的标记为已中断）
    _start_archive_worker()  # 后台归档队列
    _start_disk_index_scheduler()  # 微盘目录快照：启动后在后台建立，之后每周刷新一次
    threading.Thread(target=_auto_sync_local, daemon=True).start()  # 启动后台同步本地表格
    port = CONFIG.get("port", 8757)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port

# ================= 存储后端：CRM 数据库（config.storage.mode = "crm"） =================
# 切库后：同步 = 从 CRM 拉全量案件重建本地缓存；上传/备注 = 写 CRM 接口。
# 默认 mode=local 时全部照旧走腾讯文档，互不影响。

# CRM 访问令牌缓存：ttl 由登录响应的 expires_in 动态计算（默认 840 秒 = 后端 900 秒提前 60 秒过期）
_CRM_TOKEN = {"token": "", "ts": 0.0, "ttl": 840}
_CRM_LOCK = threading.RLock()

# 本地缓存列标题（CRM 字段显示名）→ cases 表字段
CRM_TITLE_TO_FIELD = {
    "签订日期": "sign_date", "客户名称": "customer_name", "合同类型": "contract_type",
    "债务人名称": "debtor_name", "欠款金额": "debt_amount", "简要情况": "brief",
    "累计回款金额": "repaid_amount", "启动服务日期": "service_start_date",
    "累计催收次数": "collection_count", "是否发律师函": "lawyer_letter",
    "是否同意立案": "agree_filing", "立案进度": "filing_progress",
    "案件执行情况": "execution_status", "立案法院": "court", "法院联系电话": "court_phone",
    "立案提交日期": "filing_submit_date", "立案通过时间": "filing_pass_date",
    "保全日": "preservation_date", "保全裁定日": "preservation_ruling_date",
    "材料邮寄时间": "mail_date", "邮寄单号": "tracking_no", "缴纳诉讼费时间": "fee_pay_date",
    "案件号": "case_no", "开庭时间": "hearing_date", "判决日": "judgment_date",
    "判决生效日": "judgment_effective_date", "判决书生效时间": "judgment_effective_date",
    "备注": "remark", "备注（特别事项）": "remark", "服务结果": "service_result",
    "法务专员": "legal_specialist", "业务人员": "sales_person",
    "管户经理": "account_manager", "服务中心": "service_org",
    "服务机构": "service_org", "审核意见": "review_opinion", "代账情况": "accounting_status",
    "材料状态": "material_status",
}

# 工作台标准字段 key（识别/回填用的字段名）→ cases 表字段
_LOCAL_TO_CRM_FIELD = {
    "client_name": "customer_name", "debtor_name": "debtor_name", "case_no": "case_no",
    "court": "court", "tracking_no": "tracking_no", "mail_date": "mail_date",
    "hearing_date": "hearing_date", "judgment_date": "judgment_date",
    "effective_date": "judgment_effective_date", "fee_date": "fee_pay_date",
    "filing_date": "filing_submit_date", "filing_pass_date": "filing_pass_date",
    "filing_progress": "filing_progress",
}


def _storage_cfg():
    return CONFIG.get("storage") or {}


def _storage_mode():
    return str(_storage_cfg().get("mode") or "local").strip().lower()


def _crm_base():
    c = _storage_cfg().get("crm") or {}
    base = str(c.get("base_url") or "").strip().rstrip("/")
    if not base:
        raise RuntimeError("未配置 CRM 服务地址（config.json → storage.crm.base_url）")
    return base


def _crm_token(force=False):
    """获取 CRM 访问令牌：按后端返回的 expires_in 提前 60 秒过期，避免每次调用先吃 401 再重登。"""
    with _CRM_LOCK:
        ttl = float(_CRM_TOKEN.get("ttl") or 840)
        if not force and _CRM_TOKEN["token"] and time.time() - _CRM_TOKEN["ts"] < ttl:
            return _CRM_TOKEN["token"]
        c = _storage_cfg().get("crm") or {}
        body = urlencode({"username": c.get("username") or "",
                          "password": c.get("password") or ""}).encode("utf-8")
        req = Request(_crm_base() + "/api/v1/auth/login", data=body,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            raise RuntimeError("CRM 登录失败（HTTP %s）" % e.code)
        except URLError as e:
            raise RuntimeError("连不上 CRM（%s）：%s" % (_crm_base(), e.reason))
        payload = data.get("data") or {}
        token = payload.get("access_token") or ""
        if not token:
            raise RuntimeError("CRM 登录失败：%s" % (data.get("detail") or data.get("message") or data))
        try:
            expires_in = int(payload.get("expires_in") or 900)
        except (TypeError, ValueError):
            expires_in = 900
        ttl = max(60.0, float(expires_in) - 60.0)
        _CRM_TOKEN.update(token=token, ts=time.time(), ttl=ttl)
        return token


def _crm_api(method, path, payload=None, timeout=30):
    """调 CRM 接口：自动登录拿令牌，401 时重登一次。"""
    url = _crm_base() + path
    body, headers = None, {}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    for attempt in (0, 1):
        headers["Authorization"] = "Bearer " + _crm_token(force=bool(attempt))
        req = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            detail = ""
            try:
                detail = json.loads(e.read().decode("utf-8")).get("detail") or ""
            except Exception:
                pass
            if e.code == 401 and attempt == 0:
                continue
            # 保留 HTTP 状态码，便于上层识别 409 版本冲突等具体错误
            raise RuntimeError("CRM 接口 %s 失败（HTTP %s）：%s" % (path, e.code, detail or e))
        except URLError as e:
            raise RuntimeError("连不上 CRM（%s）：%s" % (_crm_base(), e.reason))
    raise RuntimeError("CRM 接口 %s 认证失败" % path)


def crm_row_color_set(sheet_name, row, color_key):
    """crm 模式下的行标色：颜色写 CRM 数据库（cases.row_color），不再写腾讯文档。"""
    color_key = str(color_key or "").strip().lower()
    if color_key not in ROW_COLORS and color_key not in ("none", ""):
        raise ValueError("未知颜色：%s" % color_key)
    try:
        row = int(row)
    except (TypeError, ValueError):
        raise ValueError("行号无效：%s" % row)
    argb = ROW_COLORS[color_key]["argb"] if color_key in ROW_COLORS else ""
    _crm_api("POST", "/api/v1/cases/color",
             {"sheet": sheet_name, "row": row, "color": argb})
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        colors = cache.setdefault("row_colors", {}).setdefault(sheet_name, {})
        if argb:
            colors[str(row)] = argb
        else:
            colors.pop(str(row), None)
        _save_sheet_cache(cache)
    _append_log("%s\t%s\t第%d行\t行色=%s\tCRM\n" % (
        _now(), sheet_name, row, color_key or "none"))
    return {"ok": True, "color": color_key or "none"}


def _sheet_infos():
    """业务子表清单：crm 模式由本地快照生成（不访问腾讯文档），local 模式沿用线上清单。"""
    if _storage_mode() != "crm":
        return [s for s in workbook_get() if s["name"] in CONFIG.get("business_sheets", [])]
    cache = _load_sheet_cache()
    sheets = cache.get("sheets") or {}
    out = []
    for name in CONFIG.get("business_sheets") or []:
        entry = sheets.get(name)
        if not entry:
            continue
        headers = entry.get("headers") or []
        rows = entry.get("rows") or {}
        nums = [int(r) for r in rows if str(r).isdigit()]
        max_row = max(nums) if nums else int(entry.get("max_row") or 2)
        out.append({
            "sheet_id": "crm:" + name, "name": name,
            "max_row": max(max_row, 3),
            "max_col": headers[-1]["letter"] if headers else (entry.get("max_col") or "A"),
        })
    return out


def crm_sync_sheets(names=None):
    """crm 模式下的「同步」：从 CRM 全量拉案件，重建本地缓存（结构不变，前端照旧）。"""
    with _SYNC_LOCK:
        _SYNC_STATE.update({"running": True, "started_at": time.time()})
        try:
            data = (_crm_api("GET", "/api/v1/cases/grid").get("data") or {})
            src = data.get("sheets") or {}
            targets = list(names or CONFIG.get("business_sheets") or [])
            cache = _load_sheet_cache()
            result = {}
            for name in targets:
                if name not in src:
                    result[name] = {"error": "CRM 数据库中暂无《%s》的数据" % name}
                    continue
                info = src[name]
                headers = [{"letter": h["letter"], "title": h["title"]}
                           for h in (info.get("headers") or [])]
                rows = {str(r): dict(v) for r, v in (info.get("rows") or {}).items()}
                # 本地尚未上传的修改覆盖到快照上，避免同步后把用户改的内容冲掉
                dirty_rows = (cache.get("dirty") or {}).get(name) or {}
                for rkey, cmap in dirty_rows.items():
                    for letter, d in (cmap or {}).items():
                        rows.setdefault(rkey, {})[letter] = d.get("new", "")
                old = (cache.get("sheets") or {}).get(name) or {}
                max_row = max([int(r) for r in rows] or [3])
                entry = {"sheet_id": old.get("sheet_id") or ("crm:" + name),
                         "max_row": max_row,
                         "max_col": headers[-1]["letter"] if headers else "A",
                         "headers": headers, "rows": rows, "synced_at": _now(),
                         # 行号 → 案件ID / 版本时间映射，供上传防覆盖与按ID定位使用
                         "row_ids": {str(k): int(v) for k, v in (info.get("row_ids") or {}).items()
                                     if v is not None},
                         "row_versions": {str(k): str(v) for k, v in (info.get("row_versions") or {}).items()
                                          if v}}
                cache.setdefault("sheets", {})[name] = entry
                # 行标色以数据库为准：按来源表同步到缓存（界面仍按 ARGB 渲染）
                cache.setdefault("row_colors", {})[name] = {
                    str(k): str(v) for k, v in (info.get("row_colors") or {}).items() if v}
                result[name] = {"rows": len(rows)}
            cache["synced_at"] = _now()
            _save_sheet_cache(cache)
            _clear_name_index()  # 快照变了，名称索引必须重建
            return result
        finally:
            _SYNC_STATE["running"] = False


def _crm_field_of(sheet_name, entry, letter, field_hint=""):
    """本地列字母 → CRM cases 字段名。先按表头标题查，再按识别字段映射查。"""
    title = _header_of(entry, letter)
    title = clean_header(title) or str(title or "").strip()
    base = re.split(r"[（(]", title)[0].strip()
    for key in (title, base):
        if key in CRM_TITLE_TO_FIELD:
            return CRM_TITLE_TO_FIELD[key]
    if field_hint and field_hint in _LOCAL_TO_CRM_FIELD:
        return _LOCAL_TO_CRM_FIELD[field_hint]
    return ""


def _crm_build_push_payload(sheet_name: str, row_no: int, values: dict,
                            entry: dict | None) -> dict:
    """构造 /cases/push 请求体：有缓存映射时附带 case_id 与 base_updated_at。

    旧缓存没有 row_ids / row_versions 时自动降级为 {sheet, row, values} 原格式。

    Args:
        sheet_name: 来源子表名。
        row_no: 业务行号。
        values: 本次要写入的 CRM 字段字典。
        entry: 本地缓存中的子表快照 entry（可为 None 或缺映射键）。

    Returns:
        dict: 发往 /api/v1/cases/push 的请求体。
    """
    payload: dict = {"sheet": sheet_name, "row": row_no, "values": values}
    row_key = str(row_no)
    entry = entry or {}
    case_id = (entry.get("row_ids") or {}).get(row_key)
    base_updated_at = (entry.get("row_versions") or {}).get(row_key)
    if case_id:
        payload["case_id"] = int(case_id)
    if base_updated_at:
        payload["base_updated_at"] = str(base_updated_at)
    return payload


def _crm_apply_push_response(entry: dict | None, row_no: int, resp: dict | None) -> None:
    """push 成功后原地刷新缓存中的 row_versions / row_ids（同一 dict 引用随快照持久化）。

    Args:
        entry: 本地缓存中的子表快照 entry，直接原地修改以复用给同批次后续 push。
        row_no: 刚写入成功的业务行号。
        resp: /api/v1/cases/push 返回的完整响应字典。
    """
    if not entry:
        return
    data = (resp or {}).get("data") or {}
    if not isinstance(data, dict):
        return
    case_info = data.get("case") or {}
    if not isinstance(case_info, dict):
        case_info = {}
    row_key = str(row_no)
    new_version = case_info.get("updated_at")
    if new_version:
        entry.setdefault("row_versions", {})[row_key] = str(new_version)
    new_id = case_info.get("id") or data.get("id")
    if new_id is not None:
        entry.setdefault("row_ids", {})[row_key] = int(new_id)


def _crm_is_version_conflict(exc: Exception) -> bool:
    """判断异常是否为 CRM 版本冲突（HTTP 409）。

    Args:
        exc: 捕获到的异常（可能是 HTTPError，也可能是 _crm_api 包装的 RuntimeError）。

    Returns:
        bool: 是版本冲突返回 True，否则 False。
    """
    if isinstance(exc, HTTPError) and exc.code == 409:
        return True
    msg = str(exc or "")
    return ("409" in msg or "Conflict" in msg or "版本冲突" in msg
            or "服务端现值已更新" in msg)


def _crm_upload_impl(dry_run=True, overwrite=None, include=None):
    """crm 模式下的上传：把本地待上传队列按行写入 CRM 数据库（不再写在线表格）。"""
    picked_ids = {str(x) for x in (include or [])}
    cache = _load_sheet_cache()
    dirty_all = cache.get("dirty") or {}
    changes, errors = [], []
    plan = {}
    for sheet_name in list(dirty_all.keys()):
        entry = (cache.get("sheets") or {}).get(sheet_name)
        if not entry:
            continue
        editable = local_editable_letters(sheet_name, entry.get("headers") or [])
        for rkey, cmap in (dirty_all.get(sheet_name) or {}).items():
            for letter, d in (cmap or {}).items():
                if letter not in editable:
                    continue
                cid = "%s|%s|%s" % (sheet_name, rkey, letter)
                if picked_ids and cid not in picked_ids:
                    continue
                changes.append({"sheet": sheet_name, "row": int(rkey), "letter": letter,
                                "id": cid, "header": _header_of(entry, letter),
                                "old": d.get("old", ""), "new": d.get("new", "")})
                plan.setdefault((sheet_name, int(rkey)), []).append((letter, d))
    ctx_memo = {}
    for item in changes:
        memo_key = (item["sheet"], item["row"])
        if memo_key not in ctx_memo:
            row_entry = (cache.get("sheets") or {}).get(item["sheet"]) or {}
            ctx_memo[memo_key] = _row_context(row_entry, item["row"])
        item["ctx"] = ctx_memo[memo_key]
    if dry_run:
        return {"ok": True, "dry_run": True, "written": 0, "conflicts": [], "errors": [],
                "changes": changes, "skipped_locked": 0, "drift_rows": [],
                "pending": local_pending_count()}
    written = 0
    for (sheet_name, row_no), cells in plan.items():
        entry = (cache.get("sheets") or {}).get(sheet_name) or {}
        values, pushed_letters, bad = {}, [], []
        for letter, d in cells:
            field = _crm_field_of(sheet_name, entry, letter, "")
            if not field:
                bad.append(letter)
                errors.append({"sheet": sheet_name, "row": row_no, "letter": letter,
                               "error": "列「%s」在数据库中没有对应字段，未写入" %
                                        _header_of(entry, letter)})
                continue
            values[field] = d.get("new", "")
            pushed_letters.append(letter)
        if not values:
            continue
        payload = _crm_build_push_payload(sheet_name, row_no, values, entry)
        try:
            resp = _crm_api("POST", "/api/v1/cases/push", payload)
        except Exception as e:
            if _crm_is_version_conflict(e):
                err_text = ("第%d行：数据已被其他人修改（版本冲突409），本地修改未上传，请刷新数据后重试"
                            % row_no)
            else:
                err_text = str(e)[:200]
            errors.append({"sheet": sheet_name, "row": row_no, "error": err_text})
            continue
        # 成功后立即更新该 entry 的 row_versions（原地修改同一引用），
        # 同一批次内后续再次 push 同一行时使用新版本，不会被自己的上次写入误判冲突
        _crm_apply_push_response(entry, row_no, resp)
        written += len(values)
        # 成功：更新缓存并清理队列（只清与本次写入值一致的格子，期间被重新编辑的保留）
        vals = entry.setdefault("rows", {}).setdefault(str(row_no), {})
        dirty_rows = cache.get("dirty", {}).get(sheet_name) or {}
        cmap = dirty_rows.get(str(row_no)) or {}
        for letter in pushed_letters:
            d = dict(cells).get(letter) or {}
            new = d.get("new", "")
            cur = cmap.get(letter)
            if cur is not None and cur.get("new") == new:
                cmap.pop(letter, None)
            if new:
                vals[letter] = new
            else:
                vals.pop(letter, None)
        if cmap:
            dirty_rows[str(row_no)] = cmap
        else:
            dirty_rows.pop(str(row_no), None)
        if not dirty_rows:
            cache.get("dirty", {}).pop(sheet_name, None)
    _save_sheet_cache(cache)
    return {"ok": True, "dry_run": False, "written": written, "conflicts": [],
            "errors": errors, "changes": changes, "skipped_locked": 0,
            "drift_rows": [], "pending": local_pending_count()}


def _crm_note_add(sheet_name, row_no, content, date_text, author, nonce=""):
    """crm 模式下的「添加备注」：跟进记录写 CRM 数据库，备注列写摘要。"""
    summary = _note_summary(date_text, author, content)
    if nonce and _note_nonce_seen(nonce):
        return {"ok": True, "row": row_no, "summary": summary, "author": author,
                "date": date_text, "migrated": False, "migrated_text": "",
                "summary_written": True, "warning": ""}
    with _SHEET_CACHE_LOCK:
        cache = _load_sheet_cache()
        entry = (cache.get("sheets") or {}).get(sheet_name) or {}
        headers = entry.get("headers") or []
        letter = _note_letter(sheet_name, headers)
        rows = entry.get("rows") or {}
        old_text = str(((rows.get(str(row_no)) or {}).get(letter, "") or "")).strip() if letter else ""
    # 备注列原有手写内容先作为一条记录迁入，避免被摘要覆盖丢失
    migrated = ""
    if old_text and not _note_is_summary(old_text):
        migrated = old_text[:NOTES_TEXT_LIMIT]
        try:
            _crm_api("POST", "/api/v1/cases/note",
                     {"sheet": sheet_name, "row": row_no, "content": migrated,
                      "note_date": date_text, "author": "原备注迁入"})
        except Exception as e:
            raise RuntimeError("原备注迁入失败：%s" % e)
    try:
        _crm_api("POST", "/api/v1/cases/note",
                 {"sheet": sheet_name, "row": row_no, "content": content,
                  "note_date": date_text, "author": author})
    except Exception as e:
        raise RuntimeError("备注保存失败：%s" % e)
    warning, summary_written = "", False
    if letter:
        try:
            # 备注摘要优先按 case_id 定位避免行号漂移，但不带 base_updated_at 以免阻断备注保存
            remark_payload = {"sheet": sheet_name, "row": row_no, "values": {"remark": summary}}
            if entry.get("row_ids") and entry["row_ids"].get(str(row_no)):
                remark_payload["case_id"] = int(entry["row_ids"][str(row_no)])
            resp = _crm_api("POST", "/api/v1/cases/push", remark_payload)
            with _SHEET_CACHE_LOCK:
                entry = (cache.get("sheets") or {}).get(sheet_name) or {}
                entry.setdefault("rows", {}).setdefault(str(row_no), {})[letter] = summary
                _crm_apply_push_response(entry, row_no, resp)
                _save_sheet_cache(cache)
            summary_written = True
        except Exception as e:
            _log_error("CRM 备注摘要写入", e)
            warning = "备注已记入数据库，但备注列摘要未更新（%s）" % str(e)[:80]
    _append_log("%s\t%s\t第%d行\t跟踪备注\t%s\t%s\n" % (
        _now(), sheet_name, row_no, author, content[:200]))
    return {"ok": True, "row": row_no, "summary": summary, "author": author,
            "date": date_text, "migrated": bool(migrated), "migrated_text": migrated,
            "summary_written": summary_written, "warning": warning}


def _crm_note_list(sheet_name, row_no, offset=0, limit=5):
    """crm 模式下的备注列表：从 CRM 取该案件的跟进记录（最新在前）。"""
    path = "/api/v1/cases/lookup?sheet=%s&row=%d" % (quote(sheet_name), row_no)
    data = _crm_api("GET", path).get("data") or {}
    notes = list(data.get("notes") or [])
    notes.sort(key=lambda n: n.get("id") or 0, reverse=True)
    total = len(notes)
    page = notes[offset:offset + limit]
    items = [{"row": row_no, "date": n.get("note_date") or "",
              "author": n.get("author") or "", "client": n.get("client") or "",
              "debtor": n.get("debtor") or "", "case_no": n.get("case_no") or "",
              "content": n.get("content") or "", "sheet": sheet_name,
              "src_row": str(row_no)} for n in page]
    return {"ok": True, "sheet": sheet_name, "row": row_no, "items": items,
            "total": total, "offset": offset, "has_more": offset + len(page) < total}


if __name__ == "__main__":
    port = CONFIG.get("port", 8757)
