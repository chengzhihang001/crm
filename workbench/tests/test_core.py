# -*- coding: utf-8 -*-
"""核心纯函数回归测试：python -m pytest -q"""
import json
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


@pytest.fixture(autouse=True)
def _force_local_storage(monkeypatch):
    """本文件测的是在线表格（local）链路，不受 config.json 里切库配置影响。"""
    monkeypatch.setitem(server.CONFIG, "storage", {"mode": "local"})


def test_normalize_date_full_formats():
    assert server.normalize_date("2026年3月5日") == "2026.03.05"
    assert server.normalize_date("2026/3/5") == "2026.03.05"
    assert server.normalize_date("2026-03-05") == "2026.03.05"
    assert server.normalize_date("2026.03.05") == "2026.03.05"


def test_normalize_date_without_year_keeps_month_day():
    out = server.normalize_date("3月5日")
    assert out.endswith(".03.05") and len(out) == 10
    assert server.normalize_date("") == ""


def test_normalize_court():
    assert server.normalize_court("寿县法院") == "寿县人民法院"
    assert server.normalize_court("合肥市中级人民法院") == "合肥市中级人民法院"
    assert server.normalize_court("寿县人民法院寿春法庭") == "寿县人民法院寿春法庭"
    assert server.normalize_court("") == ""


def test_core_name_strips_phone_and_company_suffix():
    assert server.core_name("刘必有18019967836") == "刘必有"
    assert server.core_name("安徽某某有限公司") == "安徽某某"
    assert server.core_name("安徽省 合肥市 张三") == "安徽省合肥市张三"


def test_values_equal_for_dates_and_text():
    assert server.values_equal("effective_date", "2026.10.07", "2026/10/7")
    assert server.values_equal("court", " 寿县人民法院 ", "寿县人民法院")
    assert not server.values_equal("court", "寿县人民法院", "凤台县人民法院")


def test_header_cache_expires_after_ttl(monkeypatch):
    server._HEADER_CACHE.clear()
    calls = {"n": 0}

    def fake_csv(sheet, addr):
        calls["n"] += 1
        return "客户名称,债务人名称\n"

    monkeypatch.setattr(server, "cells_get_csv", fake_csv)
    first = server.get_header_map("测试表")
    assert first.get("A") == "客户名称"
    assert server.get_header_map("测试表") == first
    assert calls["n"] == 1

    # 手动把时间戳拨老 61 秒，缓存应自动失效并重新读取
    server._HEADER_CACHE["测试表"] = (time.time() - 61, first)
    server.get_header_map("测试表")
    assert calls["n"] == 2


def test_resolve_write_column_rechecks_after_refresh(monkeypatch):
    state = {"force": 0}

    def fake_header(sheet, force=False):
        state["force"] += 1 if force else 0
        return {"B": "材料邮寄时间----小乐"} if force else {"A": "客户名称"}

    monkeypatch.setattr(server, "get_header_map", fake_header)
    letter, want = server.resolve_write_column("S", "材料邮寄时间", hmap={"A": "客户名称"})
    assert letter == "B" and want == ""
    assert state["force"] == 1

    monkeypatch.setattr(server, "get_header_map", lambda sheet, force=False: {"A": "客户名称"})
    letter, want = server.resolve_write_column("S", "判决书生效时间", hmap={"A": "客户名称"})
    assert letter is None and want == "判决书生效时间"


def test_validate_mappings_reports_shared_column():
    bad = {"主表": {"judgment_date": "判决书生效时间",
                    "effective_date": "判决书生效时间"}}
    err = server.validate_mappings(bad)
    assert err and "同一列" in err

    ok = {"主表": {"judgment_date": "判决日期", "effective_date": "判决书生效时间"}}
    assert server.validate_mappings(ok) == ""
    assert server.validate_mappings("not-a-dict")


def test_ensure_subfolder_does_not_create_on_search_error(monkeypatch, tmp_path):
    server._SUB_CACHE.clear()
    monkeypatch.setattr(server, "_ERROR_LOG_PATH", str(tmp_path / "errors.log"))
    called = {"create": 0}

    def boom(*args, **kwargs):
        raise RuntimeError("网络异常")

    def fake_run_cli(payload, cmd):
        called["create"] += 1
        return {}

    monkeypatch.setattr(server, "_find_subfolder", boom)
    monkeypatch.setattr(server, "run_cli", fake_run_cli)
    with pytest.raises(RuntimeError) as ei:
        server._ensure_subfolder("空间", "folder1", "证据材料")
    assert "未创建" in str(ei.value)
    assert called["create"] == 0


def test_remove_source_after_archive_only_inside_work_folder(monkeypatch, tmp_path):
    wf = tmp_path / "工作文件夹"
    wf.mkdir()
    inside = wf / "受理通知书.pdf"
    inside.write_bytes(b"x")
    outside = tmp_path / "外部.pdf"
    outside.write_bytes(b"x")
    monkeypatch.setattr(server, "ROOT", str(tmp_path))
    monkeypatch.setattr(server, "STATE_PATH", str(tmp_path / "state.json"))
    monkeypatch.setattr(server, "_ERROR_LOG_PATH", str(tmp_path / "errors.log"))
    monkeypatch.setattr(server, "CONFIG", {
        "work_folder": str(wf),
        "archive": {"cleanup": {"enabled": True, "keep_days": 7, "delete_source": True}},
    })

    assert server.remove_source_after_archive(str(inside)) == "deleted"
    assert not inside.exists()
    assert server.remove_source_after_archive(str(outside)) is None
    assert outside.exists()

    server.CONFIG["archive"]["cleanup"]["delete_source"] = False
    again = wf / "判决书.pdf"
    again.write_bytes(b"x")
    assert server.remove_source_after_archive(str(again)) is None
    assert again.exists()


def test_match_rows_fills_full_row_values_when_only_client_hit(monkeypatch):
    """材料只识别到客户时，匹配结果也必须带出该行的债务人/案号，供微盘定位使用。"""
    idx = {"cols": {"client": "B", "debtor": "D", "case_no": "O"},
           "data": {"client": [(249, "楚善友")],
                    "debtor": [(249, "任达华13865277559")],
                    "case_no": [(249, "(2026)皖0121民初17471号")]},
           "max_row": 353, "ts": time.time()}
    monkeypatch.setattr(server, "CONFIG", {
        "business_sheets": ["待完结"], "match_keys": ["client_name", "debtor_name", "case_no"]})
    monkeypatch.setattr(server, "alias_lookup", lambda role, raw: "")
    monkeypatch.setattr(server, "workbook_get",
                        lambda: [{"name": "待完结", "sheet_id": "000002", "max_row": 353}])
    monkeypatch.setattr(server, "_get_name_index", lambda sheet, max_row: idx)
    monkeypatch.setattr(server, "row_snapshot", lambda sheet, row, local=False: {})

    hits = server.match_rows({"client_name": "楚善友"})
    assert hits and hits[0]["row"] == 249
    assert hits[0]["debtor"] == "任达华13865277559"
    assert "17471" in hits[0]["case_no"]


def test_row_debtor_reads_business_row(monkeypatch):
    monkeypatch.setattr(server, "get_header_map", lambda sheet, force=False: {"D": "债务人名称"})
    monkeypatch.setattr(server, "read_cell", lambda sheet, addr: "任达华13865277559" if addr == "D249" else "")
    assert server._row_debtor("000002", 249) == "任达华13865277559"
    assert server._row_debtor("000002", 0) == ""


def test_locate_falls_back_to_row_debtor(monkeypatch):
    monkeypatch.setattr(server, "CONFIG", {"archive": {"spaces": {"待完结": "B待完结法律档案"}}})
    monkeypatch.setattr(server, "_row_debtor", lambda sheet, row: "任达华13865277559")
    captured = {}

    def fake_raw(sheet_name, client_name, debtor_name):
        captured["debtor"] = debtor_name
        return {"ok": True, "candidates": []}

    monkeypatch.setattr(server, "_locate_case_folder_raw", fake_raw)
    server._LOCATE_CACHE.clear()
    server.locate_case_folder("待完结", "楚善友", "", force=True, row=249)
    assert captured["debtor"] == "任达华13865277559"


def test_normalize_hearing_datetime_keeps_hour_minute():
    assert server.normalize_hearing_datetime("2026年12月22日上午9时30分") == "2026.12.22 09:30"
    assert server.normalize_hearing_datetime("2026-12-22 09:30") == "2026.12.22 09:30"
    assert server.normalize_hearing_datetime("2026.12.22 下午3时") == "2026.12.22 15:00"
    assert server.normalize_hearing_datetime("2026年12月22日九时") == "2026.12.22 09:00"
    assert server.normalize_hearing_datetime("2026.12.22") == "2026.12.22"


def test_values_equal_compares_hearing_time():
    assert server.values_equal("hearing_date", "2026.12.22 09:30", "2026年12月22日 9时30分")
    assert not server.values_equal("hearing_date", "2026.12.22 09:30", "2026.12.22 14:00")
    # 单元格可能只读回日期，此时按日期比较，避免误判写入失败
    assert server.values_equal("hearing_date", "2026.12.22 09:30", "2026.12.22")


def test_cross_check_handles_spaced_pdf_text():
    """PDF 抽出的文字常在数字与年月日之间夹空格，核对时要忽略空白。"""
    text = "应到时间\n2026 年12 月22 日08:30\n应到处所"
    assert server.cross_check_dates({"hearing_date": "2026.12.22 08:30"}, text) == []
    assert server.cross_check_dates({"hearing_date": "2026.12.22 15:00"}, text)


def test_target_col_labels_cover_all_snapshot_fields():
    """核对展示依赖中文名，任何新增的展示列都必须有中文名，避免界面出现 amount 这类原始键。"""
    assert set(server.TARGET_COLS) <= set(server.TARGET_COL_LABELS)
    assert server.TARGET_COL_LABELS["amount"] == "债权金额"


def test_load_state_restores_latest_valid_backup(monkeypatch, tmp_path):
    root = tmp_path
    backup = root / "backup"
    backup.mkdir()
    state_path = root / "state.json"
    state_path.write_text("{broken json", encoding="utf-8")
    good = {"last_report_date": "2026-12-01", "stats": {"2026-12-01": {"written": 3}}}
    old = backup / "state.json.20261201.bak"
    old.write_text(json.dumps({"last_report_date": "old"}), encoding="utf-8")
    new = backup / "state.json.20261202.bak"
    new.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
    # 保证 new 的修改时间更新
    now = time.time()
    os.utime(old, (now - 100, now - 100))
    os.utime(new, (now, now))

    monkeypatch.setattr(server, "ROOT", str(root))
    monkeypatch.setattr(server, "STATE_PATH", str(state_path))
    monkeypatch.setattr(server, "_ERROR_LOG_PATH", str(root / "errors.log"))

    got = server._load_state()
    assert got == good
    assert json.loads(state_path.read_text(encoding="utf-8")) == good


# ---------------- 本地表格快照 ----------------

def test_local_editable_letters_follow_permission(monkeypatch):
    """本地表格的可编辑列必须复用「按表列权限」配置，不能另起一套。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间",
                               "tracking_no": "邮寄单号", "court": "立案法院"}},
        "permissions": {"enabled": True, "sheets": {"待完结": ["mail_date"]}},
    })
    headers = [{"letter": "B", "title": "客户名称"},
               {"letter": "D", "title": "材料邮寄时间"},
               {"letter": "E", "title": "邮寄单号"}]
    assert server.local_editable_letters("待完结", headers) == {"D": "mail_date"}


def test_local_editable_letters_all_writable_when_permission_disabled(monkeypatch):
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间", "court": "立案法院"}},
        "permissions": {"enabled": False, "sheets": {}},
    })
    headers = [{"letter": "D", "title": "材料邮寄时间"},
               {"letter": "F", "title": "立案法院"},
               {"letter": "B", "title": "客户名称"}]
    # 未启用权限：整表放开；已映射字段保留字段名，其余列按纯文本（字段名为空）
    assert server.local_editable_letters("待完结", headers) == {
        "D": "mail_date", "F": "court", "B": ""}


def test_local_sheet_view_filters_and_marks_dirty(monkeypatch):
    cache = {
        "synced_at": "2026-12-09 09:00:00",
        "sheets": {"待完结": {
            "sheet_id": "s1",
            "headers": [{"letter": "B", "title": "客户名称"},
                        {"letter": "C", "title": "债务人名称"},
                        {"letter": "D", "title": "材料邮寄时间"}],
            "rows": {"249": {"B": "楚善友", "C": "任达华", "D": "2026.07.27"},
                     "250": {"B": "楚善友", "C": "方坤仲"}},
        }},
        "dirty": {"待完结": {"249": {"D": {"old": "2026.07.27", "new": "2026.07.28"}}}},
    }
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "loaded", True)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "data", cache)
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间"}},
        "permissions": {"enabled": False, "sheets": {}},
    })
    out = server.local_sheet_view("待完结", keyword="任达华")
    assert out["total"] == 1
    assert out["rows"][0]["row"] == 249
    assert out["rows"][0]["cells"]["D"] == "2026.07.28"  # 本地修改后的值
    assert out["editable"] == {"B": "", "C": "", "D": "mail_date"}  # 未启用权限时整表可编辑
    assert out["dirty"]  # 有待上传修改


def test_local_rollback_restores_prev_values(monkeypatch):
    """错传回拨：线上仍是误传值时恢复旧值，快照同步更新并消费掉该批次。"""
    monkeypatch.setattr(server, "cells_get_csv", lambda sheet, rng: "错传值")
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    monkeypatch.setattr(server, "_save_sheet_cache", lambda *a, **k: None)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "loaded", True)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "data", {
        "sheets": {"待完结": {"sheet_id": "s1",
                              "headers": [{"letter": "D", "title": "材料邮寄时间"}],
                              "rows": {"10": {"D": "错传值"}}}},
        "history": [{"time": "2026-12-09 12:00:00",
                     "cells": [{"sheet": "待完结", "row": 10, "letter": "D",
                                "prev": "2026.12.01", "new": "错传值"}]}],
    })
    res = server.local_rollback(0, set())
    assert res["rolled"] == 1 and not res["conflicts"] and not res["errors"]
    assert written and written[0]["csv_data"].strip() == "2026.12.01"
    cache = server._load_sheet_cache()
    assert cache.get("history") == []  # 批次已消费
    assert cache["sheets"]["待完结"]["rows"]["10"]["D"] == "2026.12.01"


def test_local_rollback_reports_conflict_when_remote_changed(monkeypatch):
    """上传后线上被他人改动：默认不覆盖，确认后才强制恢复。"""
    monkeypatch.setattr(server, "cells_get_csv", lambda sheet, rng: "同事改动")
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    monkeypatch.setattr(server, "_save_sheet_cache", lambda *a, **k: None)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "loaded", True)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "data", {
        "sheets": {"待完结": {"sheet_id": "s1",
                              "headers": [{"letter": "D", "title": "材料邮寄时间"}],
                              "rows": {"10": {"D": "同事改动"}}}},
        "history": [{"time": "2026-12-09 12:00:00",
                     "cells": [{"sheet": "待完结", "row": 10, "letter": "D",
                                "prev": "2026.12.01", "new": "错传值"}]}],
    })
    res = server.local_rollback(0, set())
    assert res["rolled"] == 0 and len(res["conflicts"]) == 1 and not written
    cid = res["conflicts"][0]["id"]
    res2 = server.local_rollback(0, {cid})
    assert res2["rolled"] == 1 and written
    cache = server._load_sheet_cache()
    assert cache["sheets"]["待完结"]["rows"]["10"]["D"] == "2026.12.01"


def test_row_locked_when_unfilled_and_switch_on(monkeypatch):
    """行锁定开关开启时，映射列全空的行锁定；未配置映射的表不锁。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间"},
                     "完结表": {}},
        "local_table": {"lock_unfilled": True},
    })
    entry = {"rows": {"2": {"B": "客户A", "D": "2026.12.01"},   # 有识别数据
                      "3": {"B": "客户B"},                      # 映射列全空 → 锁
                      "4": {}}}
    headers = [{"letter": "B", "title": "客户名称"},
               {"letter": "D", "title": "材料邮寄时间"}]
    mapped = server._mapped_letters("待完结", headers)
    assert server._row_locked("待完结", entry, "2", mapped) is False
    assert server._row_locked("待完结", entry, "3", mapped) is True
    assert server._row_locked("待完结", entry, "4", mapped) is True
    # 开关关闭时不锁
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间"}},
        "local_table": {"lock_unfilled": False},
    })
    assert server._row_locked("待完结", entry, "3", mapped) is False


def test_local_editable_letters_uses_column_whitelist(monkeypatch):
    """启用列权限后按列字母白名单放开（未映射的列也可单独放行/禁止）。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间"}},
        "permissions": {"enabled": True, "columns": {"待完结": ["B", "D"]},
                        "owner": {"enabled": False, "name": "", "sheets": {}}},
    })
    headers = [{"letter": "B", "title": "客户名称"},
               {"letter": "D", "title": "材料邮寄时间"},
               {"letter": "E", "title": "合同类型"}]
    assert server.local_editable_letters("待完结", headers) == {"B": "", "D": "mail_date"}


def test_owner_lock_by_column_value(monkeypatch):
    """归属人列的值不等于当前操作人时整行锁定。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"mail_date": "材料邮寄时间"}},
        "local_table": {"lock_unfilled": False},
        "permissions": {"enabled": True, "columns": {},
                        "owner": {"enabled": True, "name": "张三",
                                  "sheets": {"待完结": "B"}}},
    })
    entry = {"rows": {"10": {"B": "张三", "D": "2026.12.01"},
                      "11": {"B": "李四", "D": "2026.12.02"},
                      "12": {}}}
    assert server._owner_locked("待完结", entry, "10") is False
    assert server._owner_locked("待完结", entry, "11") is True
    assert server._owner_locked("待完结", entry, "12") is True  # 归属人为空也锁
    assert server._row_locked("待完结", entry, "11", set()) is True
    assert server._row_locked("待完结", entry, "10", set()) is False


def test_owner_lock_accepts_multiple_names(monkeypatch):
    """归属人多选：名单内任意一人的行都可编辑（主管管多人）。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {},
        "local_table": {},
        "permissions": {"enabled": True, "columns": {},
                        "owner": {"enabled": True, "name": "",
                                  "sheets": {"待完结": {"letter": "AE",
                                                        "names": ["张三", "李四"]}}}},
    })
    entry = {"rows": {"10": {"AE": "张三"}, "11": {"AE": "李四"},
                      "12": {"AE": "王五"}, "13": {}}}
    assert server._owner_locked("待完结", entry, "10") is False
    assert server._owner_locked("待完结", entry, "11") is False
    assert server._owner_locked("待完结", entry, "12") is True
    assert server._owner_locked("待完结", entry, "13") is True


def test_upload_group_reports_conflict_then_writes_with_overwrite(monkeypatch):
    """线上被同事改过的格子先报冲突；用户确认覆盖后才真正写入。"""
    written = []
    monkeypatch.setattr(server, "cells_get_csv", lambda sheet, rng: "2026.11.30")
    monkeypatch.setattr(server, "run_cli",
                        lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    entry = {"sheet_id": "s1",
             "headers": [{"letter": "D", "title": "材料邮寄时间"}],
             "rows": {"10": {"D": "2026.12.01"}}}
    cache = {"dirty": {"待完结": {"10": {"D": {"old": "2026.12.01",
                                               "new": "2026.12.02"}}}}}
    res = server._upload_group("待完结", entry, [(10, "D")], {"D": "mail_date"},
                               True, set(), cache)
    assert res["conflicts"] and res["written"] == 0 and not written
    cid = res["conflicts"][0]["id"]
    res2 = server._upload_group("待完结", entry, [(10, "D")], {"D": "mail_date"},
                                False, {cid}, cache)
    assert res2["written"] == 1
    assert written[0]["csv_data"].strip() == "2026.12.02"
    assert "10" not in (cache["dirty"].get("待完结") or {})
    assert entry["rows"]["10"]["D"] == "2026.12.02"


def test_upload_group_writes_only_dirty_cells(monkeypatch):
    """只写真正修改的格子：同段里未修改的列不再整片回写（避免覆盖公式/他人改动）。"""
    written = []
    monkeypatch.setattr(server, "CONFIG", {"mappings": {}, "permissions": {}, "docid": "d"})
    monkeypatch.setattr(server, "cells_get_csv", lambda sheet, rng: "客户A,中间列,2026.12.01")
    monkeypatch.setattr(server, "run_cli",
                        lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    entry = {"sheet_id": "s1",
             "headers": [{"letter": "B", "title": "客户名称"},
                         {"letter": "D", "title": "材料邮寄时间"}],
             "rows": {"10": {"B": "客户A", "D": "2026.12.01"}}}
    cache = {"dirty": {"待完结": {"10": {"D": {"old": "2026.12.01",
                                               "new": "2026.12.02"}}}}}
    # 同一段里 B、D 两列，B 不在本次修改中
    res = server._upload_group("待完结", entry, [(10, "B"), (10, "D")],
                               {"B": "", "D": "mail_date"}, False, set(), cache)
    assert res["written"] == 1
    assert written[0]["range"] == "D10:D10"
    assert written[0]["csv_data"].strip() == "2026.12.02"


def test_local_column_layout_defaults_and_aliases(monkeypatch):
    """线上表头去掉说明后缀，并与识别字段简称对齐；无关列默认隐藏。"""
    monkeypatch.setattr(server, "CONFIG", {"mappings": {}, "local_table": {}})
    headers = [{"letter": "B", "title": "客户名称"},
               {"letter": "C", "title": "债务人名称（材料齐全红色）"},
               {"letter": "E", "title": "欠款金额"},
               {"letter": "F", "title": "简要情况-------各业务经理负责"},
               {"letter": "U", "title": "材料邮寄时间----小乐"},
               {"letter": "V", "title": "邮寄单号----小乐"},
               {"letter": "X", "title": "立案提交日期----小尔同学"},
               {"letter": "AC", "title": "管护经理"},
               {"letter": "AD", "title": "服务机构（三方或自营）"}]
    layout = {h["letter"]: h for h in server.local_column_layout("待完结", headers)}
    assert layout["B"]["display"] == "客户名称" and layout["B"]["visible"]
    assert layout["C"]["display"] == "债务人名称"
    assert layout["E"]["display"] == "债权金额"
    assert layout["U"]["display"] == "邮寄时间"
    assert layout["V"]["display"] == "快递单号"
    assert layout["X"]["display"] == "立案申请时间"
    assert layout["AC"]["display"] == "管户经理"
    # 默认隐藏列
    assert layout["F"]["visible"] is False
    assert layout["AC"]["visible"] is False
    assert layout["AD"]["visible"] is False


def test_local_column_layout_respects_saved_toggle(monkeypatch):
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {},
        "local_table": {"hidden": {"待完结": ["简要情况-------各业务经理负责"]}},
    })
    headers = [{"letter": "B", "title": "客户名称"},
               {"letter": "F", "title": "简要情况-------各业务经理负责"},
               {"letter": "AC", "title": "管护经理"}]
    layout = {h["letter"]: h["visible"]
              for h in server.local_column_layout("待完结", headers)}
    assert layout == {"B": True, "F": False, "AC": True}


def test_local_sheet_view_hide_locked_filters_and_counts(monkeypatch):
    """「不显示锁定行」默认开启：过滤锁定行后再分页，并返回被隐藏数量。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {},
        "local_table": {"lock_unfilled": True},
        "permissions": {"enabled": False},
    })
    entry = {"headers": [{"letter": "A", "title": "客户名称"},
                         {"letter": "B", "title": "债务人名称"}],
             "rows": {"3": {"A": "甲", "B": "乙"}, "4": {"A": "", "B": ""}}}
    monkeypatch.setattr(server, "_load_sheet_cache",
                        lambda: {"sheets": {"主表": entry}, "dirty": {}})
    monkeypatch.setattr(server, "_mapped_letters", lambda s, h: {"A"})
    view = server.local_sheet_view("主表", "", 500, 0, True)
    assert view["total"] == 1
    assert view["hidden_locked"] == 1
    assert [r["row"] for r in view["rows"]] == [3]
    view_all = server.local_sheet_view("主表", "", 500, 0, False)
    assert view_all["total"] == 2 and view_all["hidden_locked"] == 0


# ---------------- 本轮修复回归 ----------------

def test_permission_allowed_fields_uses_column_whitelist(monkeypatch):
    """卡片写表与本地表格统一按「列白名单」判定，不再依赖空的 sheets 字段白名单。"""
    monkeypatch.setattr(server, "CONFIG", {
        "business_sheets": ["待完结"],
        "mappings": {"待完结": {"mail_date": "材料邮寄时间", "tracking_no": "邮寄单号"}},
        "permissions": {"enabled": True, "columns": {"待完结": ["D"]}},
    })
    hmap = {"D": "材料邮寄时间----小乐", "E": "邮寄单号----小乐"}
    monkeypatch.setattr(server, "_load_sheet_cache", lambda: {
        "sheets": {"待完结": {"headers": [
            {"letter": "D", "title": "材料邮寄时间----小乐"},
            {"letter": "E", "title": "邮寄单号----小乐"}]}},
        "dirty": {}})
    assert server.permission_allowed_fields("待完结", hmap) == {"mail_date"}
    assert server.permissions_payload()["fields"]["待完结"] == ["mail_date"]


def test_permission_allowed_fields_disabled_and_legacy(monkeypatch):
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"主表": {"mail_date": "邮寄时间"}},
        "permissions": {"enabled": False},
    })
    assert server.permission_allowed_fields("主表", {}) is None
    # 旧配置：启用但没细化到列、字段白名单也为空 → 与本地表格一致，映射字段放开
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"主表": {"mail_date": "邮寄时间"}},
        "permissions": {"enabled": True, "columns": {}, "sheets": {}},
    })
    assert server.permission_allowed_fields("主表", {}) == {"mail_date"}


def test_resolve_write_column_prefers_exact_and_refuses_ambiguous(monkeypatch):
    monkeypatch.setattr(server, "get_header_map", lambda sheet, force=False: {})
    assert server.resolve_write_column(
        "S", "开庭时间", hmap={"C": "开庭时间", "D": "计划开庭时间"})[0] == "C"
    assert server.resolve_write_column(
        "S", "开庭时间", hmap={"D": "计划开庭时间", "E": "开庭时间"})[0] == "E"
    # 包含匹配命中多列时拒绝写入，避免写到相似列
    assert server.resolve_write_column(
        "S", "开庭", hmap={"D": "计划开庭时间", "E": "开庭日期"})[0] is None


def test_debtor_partial_name_below_auto_match_threshold(monkeypatch):
    """「王伟明」不能以满分命中「王伟明德」，否则唯一候选会被自动匹配到错误案件。"""
    idx = {"cols": {"client": "B", "debtor": "D", "case_no": "O"},
           "data": {"client": [], "debtor": [(249, "王伟明德")], "case_no": []},
           "max_row": 300, "ts": time.time()}
    monkeypatch.setattr(server, "CONFIG", {
        "business_sheets": ["待完结"],
        "match_keys": ["client_name", "debtor_name", "case_no"]})
    monkeypatch.setattr(server, "alias_lookup", lambda role, raw: "")
    monkeypatch.setattr(server, "workbook_get",
                        lambda: [{"name": "待完结", "sheet_id": "000002", "max_row": 300}])
    monkeypatch.setattr(server, "_get_name_index", lambda sheet, max_row: idx)
    monkeypatch.setattr(server, "row_snapshot", lambda sheet, row, local=False: {})

    partial = server.match_rows({"debtor_name": "王伟明"})
    assert partial and partial[0]["score"] < 0.9
    exact = server.match_rows({"debtor_name": "王伟明德"})
    assert exact and exact[0]["score"] >= 0.9


def test_upload_group_detects_row_drift(monkeypatch):
    """线上插删行导致行号错位时，匹配键不一致的行必须跳过，不能写到别人的行上。"""
    monkeypatch.setattr(server, "CONFIG", {
        "mappings": {"待完结": {"client_name": "客户名称"}}, "permissions": {}})

    def fake_csv(sheet, rng):
        return "客户B" if rng.startswith("B") else "2026.12.01"

    monkeypatch.setattr(server, "cells_get_csv", fake_csv)
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    entry = {"sheet_id": "s1",
             "headers": [{"letter": "B", "title": "客户名称"},
                         {"letter": "D", "title": "材料邮寄时间"}],
             "rows": {"10": {"B": "客户A", "D": "2026.12.01"}}}
    cache = {"dirty": {"待完结": {"10": {"D": {"old": "2026.12.01",
                                               "new": "2026.12.02"}}}}}
    res = server._upload_group("待完结", entry, [(10, "D")], {"D": "mail_date"},
                               False, set(), cache)
    assert res["written"] == 0 and res["drift"] and not written
    assert res["drift"][0]["expect"] == "客户A"
    assert res["drift"][0]["remote"] == "客户B"


def test_upload_group_chunks_by_payload_size(monkeypatch):
    """大批量上传按请求字符数切片，避免触发命令行长度上限。"""
    monkeypatch.setattr(server, "CONFIG", {"mappings": {}, "permissions": {}, "docid": "d"})
    monkeypatch.setattr(server, "_cli_payload_limit", lambda: 120)
    monkeypatch.setattr(server, "cells_get_csv",
                        lambda sheet, rng: "\n".join(["2026.12.01"] * 20))
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    rows = list(range(10, 30))
    entry = {"sheet_id": "s1", "headers": [{"letter": "D", "title": "材料邮寄时间"}],
             "rows": {str(r): {"D": "2026.12.01"} for r in rows}}
    cache = {"dirty": {"待完结": {
        str(r): {"D": {"old": "2026.12.01", "new": "2026.13.%02d" % (r - 9)}}
        for r in rows}}}
    res = server._upload_group("待完结", entry, [(r, "D") for r in rows],
                               {"D": "mail_date"}, False, set(), cache)
    assert len(written) > 1
    assert res["written"] == len(rows)


def test_rollback_keeps_batch_when_partial_error(monkeypatch):
    """回拨时部分表失败，批次必须保留，否则失败的那部分再也回拨不了。"""
    def fake_csv(sheet, rng):
        if sheet == "s2":
            raise RuntimeError("网络异常")
        return "错传值"

    monkeypatch.setattr(server, "cells_get_csv", fake_csv)
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    monkeypatch.setattr(server, "_save_sheet_cache", lambda *a, **k: None)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "loaded", True)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "data", {
        "sheets": {
            "表A": {"sheet_id": "s1",
                    "headers": [{"letter": "D", "title": "材料邮寄时间"}],
                    "rows": {"10": {"D": "错传值"}}},
            "表B": {"sheet_id": "s2",
                    "headers": [{"letter": "D", "title": "材料邮寄时间"}],
                    "rows": {"11": {"D": "错传值"}}},
        },
        "history": [{"time": "2026-12-09 12:00:00", "cells": [
            {"sheet": "表A", "row": 10, "letter": "D", "prev": "2026.12.01", "new": "错传值"},
            {"sheet": "表B", "row": 11, "letter": "D", "prev": "2026.12.02", "new": "错传值"},
        ]}],
    })
    res = server.local_rollback(0, set())
    assert res["rolled"] == 1 and res["errors"]
    assert len(server._load_sheet_cache().get("history") or []) == 1  # 批次未被消费


def test_upload_group_splits_nonconsecutive_rows(monkeypatch):
    """同一列间隔多行时必须拆成多次 batchset，范围与数据行数保持一致。"""
    monkeypatch.setattr(server, "CONFIG", {"mappings": {}, "permissions": {}, "docid": "d"})
    monkeypatch.setattr(server, "cells_get_csv",
                        lambda sheet, rng: "\n".join(["v100", "", "", "", "", "v105"]))
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    entry = {"sheet_id": "s1", "headers": [{"letter": "Q", "title": "材料邮寄时间"}],
             "rows": {"100": {"Q": "v100"}, "105": {"Q": "v105"}}}
    cache = {"dirty": {"待完结": {"100": {"Q": {"old": "v100", "new": "n100"}},
                                  "105": {"Q": {"old": "v105", "new": "n105"}}}}}
    res = server._upload_group("待完结", entry, [(100, "Q"), (105, "Q")],
                               {"Q": "mail_date"}, False, set(), cache)
    assert res["written"] == 2
    assert sorted(c["range"] for c in written) == ["Q100:Q100", "Q105:Q105"]
    for call in written:
        assert len(call["csv_data"].strip().split("\n")) == 1


def test_key_letters_fall_back_to_target_cols(monkeypatch):
    """未在 mappings 配置匹配键时，也要按表头关键字找到客户/债务人/案号列。"""
    monkeypatch.setattr(server, "CONFIG",
                        {"mappings": {"主表": {"tracking_no": "邮寄单号"}}})
    headers = [
        {"letter": "B", "title": "客户名称"},
        {"letter": "C", "title": "债务人名称（材料齐全红色）"},
        {"letter": "W", "title": "案件号"},
    ]
    letters = server._key_letters("主表", headers)
    assert letters == {"client_name": "B", "debtor_name": "C", "case_no": "W"}


def test_verify_row_keys_empty_remote_is_drift(monkeypatch):
    """线上客户格为空时不能当成一致（空串是任何字符串的子串）。"""
    monkeypatch.setattr(server, "CONFIG", {"match_keys": ["client_name"]})
    monkeypatch.setattr(server, "get_header_map", lambda sheet: {"B": "客户名称"})
    monkeypatch.setattr(server, "read_cell", lambda sheet, addr: "")
    ok, diffs = server.verify_row_keys("主表", 10, {"client": "张三"})
    assert ok is False and diffs


def test_normalize_date_rejects_invalid_and_accepts_compact(monkeypatch):
    """非法日期不写入表格；8 位写法按 YYYYMMDD 解析。"""
    assert server.normalize_date("2026.13.45") == ""
    assert server.normalize_date("2026.02.30") == ""
    assert server.normalize_date("20261211") == "2026.12.11"


def test_effective_rule_by_doc_kind(monkeypatch):
    """调解书/裁定书/二审的生效日推算规则各不相同。"""
    assert server._effective_rule({"judgment_result": "经本院主持调解"})[0] == 0
    assert server._effective_rule({"judgment_result": "本院裁定如下"})[0] == 10
    assert server._effective_rule({"judgment_result": "二审判决如下"})[0] == 0
    assert server._effective_rule({"judgment_result": "判决如下"})[0] == 15


def test_rollback_writes_only_changed_cells(monkeypatch):
    """回拨只写需要恢复的格子，不能把中间行整片回写（会覆盖公式/他人改动）。"""
    monkeypatch.setattr(server, "cells_get_csv",
                        lambda sheet, rng: "\n".join(
                            ["n100", "", "=SUM(A1:A2)", "", "", "n105"]))
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    monkeypatch.setattr(server, "_save_sheet_cache", lambda data=None: None)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "loaded", True)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "data", {
        "sheets": {"表A": {"sheet_id": "s1",
                           "headers": [{"letter": "Q", "title": "材料邮寄时间"}],
                           "rows": {"100": {"Q": "n100"}, "105": {"Q": "n105"}}}},
        "history": [{"id": "B1", "time": "2026-12-11 10:00:00", "cells": [
            {"sheet": "表A", "row": 100, "letter": "Q", "prev": "v100", "new": "n100"},
            {"sheet": "表A", "row": 105, "letter": "Q", "prev": "v105", "new": "n105"},
        ]}],
    })
    res = server.local_rollback(0, set(), "B1")
    assert res["rolled"] == 2
    assert sorted(c["range"] for c in written) == ["Q100:Q100", "Q105:Q105"]
    for call in written:
        assert "=SUM" not in call["csv_data"]


def test_rollback_locates_batch_by_id(monkeypatch):
    """列表位置变化后按批次 id 仍能回拨正确的批次。"""
    monkeypatch.setattr(server, "cells_get_csv", lambda sheet, rng: "n100")
    written = []
    monkeypatch.setattr(server, "run_cli", lambda payload, cmd: written.append(payload) or {})
    monkeypatch.setattr(server, "audit_write", lambda *a, **k: None)
    monkeypatch.setattr(server, "_save_sheet_cache", lambda data=None: None)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "loaded", True)
    monkeypatch.setitem(server._SHEET_CACHE_STATE, "data", {
        "sheets": {"表A": {"sheet_id": "s1",
                           "headers": [{"letter": "Q", "title": "材料邮寄时间"}],
                           "rows": {"100": {"Q": "n100"}}}},
        "history": [
            {"id": "B2", "time": "第二天", "cells": [
                {"sheet": "表A", "row": 200, "letter": "Q", "prev": "x", "new": "y"}]},
            {"id": "B1", "time": "第一天", "cells": [
                {"sheet": "表A", "row": 100, "letter": "Q", "prev": "v100", "new": "n100"}]},
        ],
    })
    res = server.local_rollback(0, set(), "B1")
    assert res["rolled"] == 1
    assert written and written[0]["range"] == "Q100:Q100"


def test_save_state_is_atomic_and_leaves_no_tmp(monkeypatch, tmp_path):

    path = tmp_path / "state.json"
    monkeypatch.setattr(server, "STATE_PATH", str(path))
    server._save_state({"stats": {"2026-12-09": {"written": 1}}})
    assert json.loads(path.read_text(encoding="utf-8"))["stats"]["2026-12-09"]["written"] == 1
    assert not (tmp_path / "state.json.tmp").exists()


def test_coerce_config_fixes_null_fields():
    cfg = server._coerce_config({
        "rules": None, "mappings": None, "business_sheets": None,
        "match_keys": "x", "auto_match_score": None, "docid": 5, "work_folder": None,
    })
    assert isinstance(cfg["rules"], dict) and isinstance(cfg["mappings"], dict)
    assert isinstance(cfg["business_sheets"], list) and isinstance(cfg["match_keys"], list)
    assert 0 < cfg["auto_match_score"] <= 1
    assert cfg["docid"] == "" and cfg["work_folder"] == ""
    assert server._coerce_config([1, 2])["rules"] == server.DEFAULT_CONFIG["rules"]


def test_run_cli_uses_node_without_shell(monkeypatch):
    """能直跑 node 时不再走 cmd.exe：避免 %变量% 被展开和 8191 字符长度限制。"""
    monkeypatch.setattr(server, "_cli_js_path", lambda: r"C:\x\wecom.js")
    monkeypatch.setattr(server, "_node_exe", lambda: r"C:\x\node.exe")
    captured = {}

    class P:
        returncode = 0
        stdout = '{"ok": true}'
        stderr = ""

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        captured["shell"] = kw.get("shell")
        return P()

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    out = server.run_cli({"v": "50%PATH%"}, "sheet cells batchset")
    assert out == {"ok": True}
    assert captured["shell"] is False
    assert captured["cmd"][0] == r"C:\x\node.exe"
    assert "50%PATH%" in captured["cmd"][-1]


def test_run_cli_rejects_oversized_payload(monkeypatch):
    monkeypatch.setattr(server, "_cli_js_path", lambda: "")
    monkeypatch.setattr(server, "_node_exe", lambda: "")
    monkeypatch.setattr(server, "_cli_path", lambda: r"C:\x\wecom-cli.cmd")
    with pytest.raises(RuntimeError) as ei:
        server.run_cli({"csv": "中" * 9000}, "sheet cells batchset")
    assert "过大" in str(ei.value)


def test_post_content_type_guard():
    assert server.post_content_ok("application/json")
    assert server.post_content_ok("application/json; charset=utf-8")
    assert server.post_content_ok("multipart/form-data; boundary=x")
    # 跨站表单只能发这三种，均被拒绝
    assert not server.post_content_ok("")
    assert not server.post_content_ok("text/plain")
    assert not server.post_content_ok("application/x-www-form-urlencoded")


def test_log_error_rotates_when_oversized(monkeypatch, tmp_path):
    """errors.log 超过 5MB 时轮转为 errors.log.1，新内容写入新文件。"""
    big = tmp_path / "errors.log"
    big.write_text("x" * (server.ERROR_LOG_MAX_BYTES + 1), encoding="utf-8")
    monkeypatch.setattr(server, "_ERROR_LOG_PATH", str(big))
    server._log_error("测试", "boom")
    rotated = tmp_path / "errors.log.1"
    assert rotated.exists()
    assert big.read_text(encoding="utf-8").strip().endswith("boom")


def test_log_error_keeps_1_generation(monkeypatch, tmp_path):
    """再次轮转时覆盖 errors.log.1，最多保留一代，不无限堆积。"""
    big = tmp_path / "errors.log"
    big.write_text("x" * (server.ERROR_LOG_MAX_BYTES + 1), encoding="utf-8")
    old1 = tmp_path / "errors.log.1"
    old1.write_text("old-generation", encoding="utf-8")
    monkeypatch.setattr(server, "_ERROR_LOG_PATH", str(big))
    server._log_error("测试", "second")
    assert "old-generation" not in old1.read_text(encoding="utf-8")
    assert old1.stat().st_size > server.ERROR_LOG_MAX_BYTES


def test_run_cli_timeout_becomes_friendly_runtime_error(monkeypatch):
    """CLI 超时转成明确提示，而不是把 TimeoutExpired 原样抛给接口层。"""
    monkeypatch.setattr(server, "_cli_js_path", lambda: "")
    monkeypatch.setattr(server, "_node_exe", lambda: r"C:/x/node.exe")
    monkeypatch.setattr(server, "_cli_path", lambda: "")

    def raise_timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 60)

    monkeypatch.setattr(server.subprocess, "run", raise_timeout)
    with pytest.raises(RuntimeError) as ei:
        server.run_cli({"v": 1}, "sheet cells get")
    assert "超时" in str(ei.value)


def test_filing_prune_old_logs_keeps_recent(tmp_path):
    """filing_*.log 只保留 keep_days 天内的，老日志删除，新日志保留。"""
    from filing.task import FilingTaskManager
    old = tmp_path / "filing_20260101.log"
    new = tmp_path / "filing_29991231.log"
    other = tmp_path / "keepme.txt"
    for p in (old, new, other):
        p.write_text("log", encoding="utf-8")
    os.utime(old, (time.time() - 30 * 86400, time.time() - 30 * 86400))
    FilingTaskManager._prune_old_logs(tmp_path, keep_days=7)
    assert not old.exists()
    assert new.exists()
    assert other.exists()


def test_webview_bak_cleanup_keeps_active_profile(tmp_path):
    """EBWebView_bak_* 备份目录超期删除，当前使用的 EBWebView 不受影响。"""
    import shutil as _sh
    wv = tmp_path / "court" / "webview"
    bak_old = wv / "EBWebView_bak_20260101"
    bak_new = wv / "EBWebView_bak_29990101"
    active = wv / "EBWebView"
    other = wv / "unrelated"
    for d in (bak_old, bak_new, active, other):
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "f.txt").write_text("x", encoding="utf-8")
    old_ts = time.time() - 10 * 86400
    os.utime(bak_old, (old_ts, old_ts))
    # 直接指向临时目录执行
    real_root = server.ROOT
    try:
        server.ROOT = str(tmp_path)
        server._cleanup_webview_bak(1)
    finally:
        server.ROOT = real_root
    assert not bak_old.exists()
    assert bak_new.exists()
    assert active.exists()
    assert other.exists()


def test_llm_extra_params_disables_thinking_only_for_deepseek(monkeypatch):
    """DeepSeek 默认开思考会挤占正文 token；仅对 DeepSeek 注入 thinking=disabled。"""
    monkeypatch.setitem(server.CONFIG, "llm",
                        {"model": "deepseek-flash", "base_url": "https://api.deepseek.com/chat/completions"})
    assert server._llm_extra_params() == {"thinking": {"type": "disabled"}}
    assert server._llm_extra_params("deepseek-chat", "") == {"thinking": {"type": "disabled"}}
    # 模型名没写但地址是 DeepSeek，同样注入
    assert server._llm_extra_params("", "https://api.deepseek.com/chat/completions") == {
        "thinking": {"type": "disabled"}}
    # 其他服务商不注入，避免未知字段被拒
    monkeypatch.setitem(server.CONFIG, "llm",
                        {"model": "glm-4.5v", "base_url": "https://open.bigmodel.cn/api/paas/v4/chat/completions"})
    assert server._llm_extra_params() == {}


def test_chat_completion_rejects_empty_content(monkeypatch):
    """模型只输出思维链、正文为空时给出明确报错，而不是「无法解析」。"""
    import io as _io
    import json as _json

    class _Resp:
        def __init__(self, body):
            self._body = _json.dumps(body).encode("utf-8")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(server.CONFIG, "llm", {"model": "deepseek-flash",
                                              "base_url": "https://api.deepseek.com/chat/completions",
                                              "api_key": "k"})
    monkeypatch.setattr(server, "urlopen", lambda *a, **k: _Resp(
        {"choices": [{"message": {"content": "", "reasoning_content": "思考中"}, "finish_reason": "length"}]}))
    with pytest.raises(RuntimeError) as err:
        server._chat_completion({"model": "deepseek-flash", "messages": []})
    assert "未返回正文" in str(err.value)


def test_llm_test_connection_reports_empty_reply(monkeypatch):
    """测试连接：接口通了但没有正文时判为失败并提示改模型名，而不是假成功。"""
    import json as _json

    class _Resp:
        def __init__(self):
            self._body = _json.dumps({"choices": [{"message": {"content": ""}}]}).encode("utf-8")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(server.CONFIG, "llm", {"model": "deepseek-chat",
                                              "base_url": "https://api.deepseek.com/chat/completions",
                                              "api_key": "k"})
    monkeypatch.setattr(server, "urlopen", lambda *a, **k: _Resp())
    out = server.llm_test_connection()
    assert out["ok"] is False
    assert "deepseek-flash" in out["error"]
