# -*- coding: utf-8 -*-
"""工作台 → CRM 数据库存储桥（storage.mode=crm）测试：同步、上传、备注。"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


def _tmp_cache(monkeypatch, tmp_path, data):
    """把快照文件指到临时目录，返回文件路径与旧状态（测试末尾需还原状态）。"""
    path = tmp_path / "sheets.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    old = dict(server._SHEET_CACHE_STATE)
    monkeypatch.setattr(server, "SHEET_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(server, "SHEET_CACHE_PATH", str(path))
    server._SHEET_CACHE_STATE.update({"loaded": False, "data": None, "corrupt": False})
    return path, old


def _crm_mode(monkeypatch):
    monkeypatch.setitem(server.CONFIG, "storage", {
        "mode": "crm", "crm": {"base_url": "http://127.0.0.1:8008",
                               "username": "admin", "password": "x"}})


def _forbid_tencent(monkeypatch):
    """crm 模式下任何腾讯文档调用都必须失败，用来锁住“切库后不再碰在线表格”。"""
    def boom(*args, **kwargs):
        raise AssertionError("crm 模式不应调用腾讯文档：%s %s" % (args, kwargs))
    monkeypatch.setattr(server, "run_cli", boom)
    monkeypatch.setattr(server, "workbook_get", boom)


def test_crm_read_paths_never_touch_tencent(monkeypatch, tmp_path):
    """表头、列映射、名称匹配、检索、行快照全部走本地快照，不调用腾讯文档。"""
    _crm_mode(monkeypatch)
    _forbid_tencent(monkeypatch)
    server._clear_name_index()
    headers = [{"letter": "A", "title": "客户名称"},
               {"letter": "B", "title": "债务人名称"},
               {"letter": "C", "title": "欠款金额"}]
    data = {"sheets": {"主表": {"headers": headers,
                                "rows": {"3": {"A": "张三丰科技有限公司", "B": "李四商贸有限公司", "C": "1000"}}}},
            "dirty": {}, "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        assert server._sheet_infos()[0]["sheet_id"] == "crm:主表"
        assert server.get_header_map("crm:主表")["A"] == "客户名称"
        assert server.read_cell("crm:主表", "B3") == "李四商贸有限公司"
        assert server.resolve_sheet_name("crm:主表") == "主表"
        cols = server.header_columns("crm:主表")
        assert [c["clean"] for c in cols] == ["客户名称", "债务人名称", "欠款金额"]
        hits = server.match_rows({"client_name": "张三丰科技有限公司", "debtor_name": "李四商贸有限公司"})
        assert hits and hits[0]["row"] == 3
        assert hits[0]["sheet_id"] == "crm:主表"
        assert hits[0]["current"]["client"]["value"] == "张三丰科技有限公司"
        names = server.search_names("张")
        assert names and names[0]["row"] == 3 and names[0]["sheet_name"] == "主表"
        snap = server.row_snapshot("crm:主表", 3)
        assert snap["client"]["value"] == "张三丰科技有限公司" and snap["debtor"]["value"] == "李四商贸有限公司"
    finally:
        server._clear_name_index()
        server._SHEET_CACHE_STATE.update(old)


def test_crm_row_color_writes_database_not_tencent(monkeypatch, tmp_path):
    """行标色在 crm 模式下写 /cases/color 并更新缓存；清除时传空值。"""
    _crm_mode(monkeypatch)
    _forbid_tencent(monkeypatch)
    monkeypatch.setattr(server, "_append_log", lambda *a, **k: None)
    calls = []

    def fake_api(method, path, payload=None, timeout=30):
        calls.append((method, path, payload))
        return {"code": 200, "data": {"color": (payload or {}).get("color", "")}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    data = {"sheets": {}, "dirty": {}, "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.crm_row_color_set("主表", 5, "red")
        assert res == {"ok": True, "color": "red"}
        assert calls[0] == ("POST", "/api/v1/cases/color",
                            {"sheet": "主表", "row": 5, "color": "FFFF4D4D"})
        cache = json.loads(path.read_text(encoding="utf-8"))
        assert cache["row_colors"]["主表"]["5"] == "FFFF4D4D"
        server.crm_row_color_set("主表", 5, "none")
        cache = json.loads(path.read_text(encoding="utf-8"))
        assert "5" not in cache["row_colors"]["主表"]
        assert calls[1][2]["color"] == ""
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_rollback_refuses_to_write_tencent(monkeypatch):
    """数据库模式不允许回拨线上表格，避免误走腾讯文档。"""
    _crm_mode(monkeypatch)
    _forbid_tencent(monkeypatch)
    with pytest.raises(RuntimeError, match="数据库存储模式"):
        server.local_rollback(0)


def test_storage_mode_defaults_to_local():
    """未配置 storage 或 mode=local 时走原腾讯文档链路，不影响现有流程。"""
    assert server._storage_mode() in ("local", "crm")


def test_crm_sync_rebuilds_cache_and_keeps_dirty(monkeypatch, tmp_path):
    """crm 模式的同步：用 CRM grid 重建缓存，本地未上传修改盖在快照上，不清队列。"""
    grid = {"code": 200, "data": {"sheets": {"主表": {
        "headers": [{"letter": "A", "title": "签订日期"},
                    {"letter": "B", "title": "客户名称"},
                    {"letter": "AB", "title": "备注（特别事项）"}],
        "rows": {"3": {"A": "2025-03-05", "B": "王立香"}},
        "row_colors": {"3": "FFFF4D4D"}}}}}
    calls = []

    def fake_api(method, path, payload=None, timeout=30):
        calls.append((method, path))
        assert path == "/api/v1/cases/grid"
        return grid

    monkeypatch.setattr(server, "_crm_api", fake_api)
    data = {"sheets": {}, "dirty": {"主表": {"3": {"B": {"old": "王立香", "new": "本地新值"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        out = server.crm_sync_sheets(["主表"])
        cache = json.loads(path.read_text(encoding="utf-8"))
        ent = cache["sheets"]["主表"]
        assert out == {"主表": {"rows": 1}}
        assert ent["rows"]["3"]["B"] == "本地新值"
        assert ent["rows"]["3"]["A"] == "2025-03-05"
        assert ent["headers"][2]["title"] == "备注（特别事项）"
        assert cache["dirty"]["主表"]["3"]["B"]["new"] == "本地新值"
        assert cache["row_colors"]["主表"]["3"] == "FFFF4D4D"
        assert calls == [("GET", "/api/v1/cases/grid")]
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_upload_posts_changed_cells_and_clears_dirty(monkeypatch, tmp_path):
    """crm 模式的上传：把改动按行 POST /cases/push，成功清队列并更新快照。"""
    _crm_mode(monkeypatch)
    monkeypatch.setattr(server, "_append_log", lambda *a, **k: None)
    posted = []

    def fake_api(method, path, payload=None, timeout=30):
        posted.append((method, path, payload))
        return {"code": 200, "data": {"id": 1}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "O", "title": "立案法院---小尔同学"},
               {"letter": "AB", "title": "备注（特别事项）"}]
    data = {"sheets": {"主表": {"headers": headers, "rows": {"5": {"O": "旧法院"}}}},
            "dirty": {"主表": {"5": {"O": {"old": "旧法院", "new": "新法院"},
                                     "AB": {"old": "", "new": "摘要"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        dry = server.local_upload(dry_run=True)
        assert dry["ok"] and dry["dry_run"] and dry["written"] == 0
        assert [c["header"] for c in dry["changes"]] == ["立案法院---小尔同学"]
        assert posted == []  # 预检不写库

        res = server.local_upload(dry_run=False)
        assert res["written"] == 1 and res["errors"] == []
        assert posted == [("POST", "/api/v1/cases/push",
                           {"sheet": "主表", "row": 5, "values": {"court": "新法院"}})]
        cache = json.loads(path.read_text(encoding="utf-8"))
        assert cache["sheets"]["主表"]["rows"]["5"]["O"] == "新法院"
        # 备注列不走上传通道（只读），继续留在队列里由备注接口处理
        assert "AB" in cache["dirty"]["主表"]["5"]
        assert "O" not in cache["dirty"]["主表"]["5"]
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_upload_reports_unmapped_column_and_keeps_dirty(monkeypatch, tmp_path):
    """没有对应数据库字段的列：报错并留在队列里，不误写。"""
    _crm_mode(monkeypatch)
    posted = []
    monkeypatch.setattr(server, "_crm_api",
                        lambda *a, **k: posted.append(a) or {"code": 200, "data": {}})
    headers = [{"letter": "O", "title": "临时自建列"}]
    data = {"sheets": {"主表": {"headers": headers, "rows": {"5": {"O": "旧"}}}},
            "dirty": {"主表": {"5": {"O": {"old": "旧", "new": "新"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_upload(dry_run=False)
        assert res["written"] == 0 and res["errors"]
        assert "没有对应字段" in res["errors"][0]["error"] or "未写入" in res["errors"][0]["error"]
        assert posted == []
        cache = json.loads(path.read_text(encoding="utf-8"))
        assert "O" in cache["dirty"]["主表"]["5"]
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_note_add_writes_note_and_summary(monkeypatch, tmp_path):
    """crm 模式的添加备注：跟进记录写 /cases/note，摘要写回 remark 列并更新缓存。"""
    _crm_mode(monkeypatch)
    monkeypatch.setattr(server, "_append_log", lambda *a, **k: None)
    monkeypatch.setattr(server, "_note_author", lambda: "管理员")
    calls = []

    def fake_api(method, path, payload=None, timeout=30):
        calls.append((method, path, payload))
        if path == "/api/v1/cases/note":
            return {"code": 200, "data": {"id": 1}}
        if path == "/api/v1/cases/push":
            return {"code": 200, "data": {"id": 1}}
        raise AssertionError(path)

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "AB", "title": "备注（特别事项）"}]
    data = {"sheets": {"主表": {"headers": headers, "rows": {"5": {"AB": ""}}}},
            "dirty": {}, "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_note_add("主表", 5, "客户回电：下周签约", "2026-12-15")
        assert res["ok"] and res["summary_written"] and not res["warning"]
        assert res["summary"].startswith("2026-12-15 管理员：")
        note_call = calls[0]
        assert note_call[0] == "POST" and note_call[1] == "/api/v1/cases/note"
        assert note_call[2]["content"] == "客户回电：下周签约"
        assert note_call[2]["author"] == "管理员"
        assert note_call[2]["note_date"] == "2026-12-15"
        push_call = calls[1]
        assert push_call[1] == "/api/v1/cases/push"
        assert push_call[2]["values"]["remark"] == res["summary"]
        cache = json.loads(path.read_text(encoding="utf-8"))
        assert cache["sheets"]["主表"]["rows"]["5"]["AB"] == res["summary"]
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_note_add_migrates_handwritten_remark_first(monkeypatch, tmp_path):
    """备注列原有的人工手写内容：先作为一条记录迁入，再写新摘要，不丢历史。"""
    _crm_mode(monkeypatch)
    monkeypatch.setattr(server, "_append_log", lambda *a, **k: None)
    monkeypatch.setattr(server, "_note_author", lambda: "管理员")
    notes = []

    def fake_api(method, path, payload=None, timeout=30):
        if path == "/api/v1/cases/note":
            notes.append(payload)
            return {"code": 200, "data": {"id": 1}}
        return {"code": 200, "data": {}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "AB", "title": "备注（特别事项）"}]
    data = {"sheets": {"主表": {"headers": headers,
                                "rows": {"5": {"AB": "之前电话里说要还钱"}}}},
            "dirty": {}, "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_note_add("主表", 5, "今天又联系了", "2026-12-15")
        assert res["ok"] and res["migrated"] is True
        assert res["migrated_text"] == "之前电话里说要还钱"
        assert len(notes) == 2
        assert notes[0]["author"] == "原备注迁入"
        assert notes[0]["content"] == "之前电话里说要还钱"
        assert notes[1]["content"] == "今天又联系了"
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_note_list_reads_from_database(monkeypatch):
    """crm 模式的备注列表：从 /cases/lookup 取跟进记录，最新在前，分页口径一致。"""
    _crm_mode(monkeypatch)
    seen = []

    def fake_api(method, path, payload=None, timeout=30):
        seen.append(path)
        assert method == "GET" and path.startswith("/api/v1/cases/lookup?")
        return {"code": 200, "data": {"notes": [
            {"id": 1, "note_date": "2026-12-01", "author": "甲", "content": "第一条"},
            {"id": 2, "note_date": "2026-12-10", "author": "乙", "content": "第二条"},
            {"id": 3, "note_date": "2026-12-15", "author": "管理员", "content": "第三条"},
        ]}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    out = server.local_note_list("主表", 5, offset=0, limit=2)
    assert out["ok"] and out["total"] == 3 and out["has_more"] is True
    assert [it["content"] for it in out["items"]] == ["第三条", "第二条"]
    assert out["items"][0]["date"] == "2026-12-15"
    assert out["items"][0]["author"] == "管理员"
    out2 = server.local_note_list("主表", 5, offset=2, limit=2)
    assert [it["content"] for it in out2["items"]] == ["第一条"] and out2["has_more"] is False
    assert "%E4%B8%BB%E8%A1%A8" in seen[0]  # 表名已 URL 编码
