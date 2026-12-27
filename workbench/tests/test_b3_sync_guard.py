# -*- coding: utf-8 -*-
"""工作台 ↔ CRM 同步防覆盖测试：row_ids / row_versions 缓存、push 携带版本与 409 保护。"""
import json
import os
import sys
from typing import Any
from urllib.error import HTTPError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


def _tmp_cache(monkeypatch: Any, tmp_path: Any, data: dict) -> Any:
    """把快照文件重定向到 tmp_path，测试结束后还原内存缓存状态，绝不触碰真实缓存。"""
    path = tmp_path / "sheets.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    old = dict(server._SHEET_CACHE_STATE)
    monkeypatch.setattr(server, "SHEET_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(server, "SHEET_CACHE_PATH", str(path))
    server._SHEET_CACHE_STATE.update({"loaded": False, "data": None, "corrupt": False})
    monkeypatch.setattr(server, "_append_log", lambda *a, **k: None)
    return path, old


def _crm_mode(monkeypatch: Any) -> None:
    """开启 crm 存储模式。"""
    monkeypatch.setitem(server.CONFIG, "storage", {
        "mode": "crm", "crm": {"base_url": "http://127.0.0.1:8008",
                               "username": "admin", "password": "x"}})


def _read_cache(path: Any) -> dict:
    """读取落盘的快照 JSON。"""
    return json.loads(path.read_text(encoding="utf-8"))


def test_crm_sync_saves_row_ids_and_versions(monkeypatch: Any, tmp_path: Any) -> None:
    """从 /cases/grid 同步时把 row_ids / row_versions 一并写入 sheet 缓存并保留脏队列。"""
    _crm_mode(monkeypatch)
    grid = {"code": 200, "data": {"sheets": {"主表": {
        "headers": [{"letter": "O", "title": "立案法院---小尔同学"}],
        "rows": {"5": {"O": "旧法院"}},
        "row_colors": {},
        "row_ids": {"5": 101},
        "row_versions": {"5": "2026-12-26T09:00:00"}}}}}
    monkeypatch.setattr(server, "_crm_api", lambda *a, **k: grid)
    data = {"sheets": {}, "dirty": {"主表": {"5": {"O": {"old": "旧法院", "new": "本地法院"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        server.crm_sync_sheets(["主表"])
        ent = _read_cache(path)["sheets"]["主表"]
        assert ent["row_ids"] == {"5": 101}
        assert ent["row_versions"] == {"5": "2026-12-26T09:00:00"}
        assert ent["rows"]["5"]["O"] == "本地法院"
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_upload_sends_case_id_version_and_refreshes_cache(monkeypatch: Any, tmp_path: Any) -> None:
    """带 row_ids/row_versions 的上传携带 case_id 与 base_updated_at，成功后刷新版本并清 dirty。"""
    _crm_mode(monkeypatch)
    posted = []

    def fake_api(method: str, path: str, payload: dict = None, timeout: int = 30) -> dict:
        posted.append((method, path, payload))
        return {"code": 200, "data": {
            "id": 101, "changed": ["court"],
            "case": {"id": 101, "updated_at": "2026-12-26T10:00:05"}}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "O", "title": "立案法院---小尔同学"}]
    data = {"sheets": {"主表": {
        "headers": headers, "rows": {"5": {"O": "旧法院"}},
        "row_ids": {"5": 101}, "row_versions": {"5": "2026-12-26T09:00:00"}}},
            "dirty": {"主表": {"5": {"O": {"old": "旧法院", "new": "新法院"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_upload(dry_run=False)
        assert res["written"] == 1 and res["errors"] == []
        assert posted == [("POST", "/api/v1/cases/push", {
            "sheet": "主表", "row": 5, "values": {"court": "新法院"},
            "case_id": 101, "base_updated_at": "2026-12-26T09:00:00"})]
        cache = _read_cache(path)
        ent = cache["sheets"]["主表"]
        assert ent["row_versions"]["5"] == "2026-12-26T10:00:05"
        assert ent["row_ids"]["5"] == 101
        assert cache["dirty"] == {}

        # 同一行再次产生脏数据并上传：应使用刚刷新的版本，不会拿旧 base 与自己冲突
        cache["dirty"] = {"主表": {"5": {"O": {"old": "新法院", "new": "更新法院"}}}}
        path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        server._SHEET_CACHE_STATE.update({"loaded": False, "data": None, "corrupt": False})
        res2 = server.local_upload(dry_run=False)
        assert res2["errors"] == []
        assert posted[1][2]["base_updated_at"] == "2026-12-26T10:00:05"
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_upload_conflict_keeps_dirty_and_reports_readable_error(monkeypatch: Any, tmp_path: Any) -> None:
    """push 遇到 409 版本冲突：本地 dirty 队列不丢，errors 给出可读提示并保留 409 状态码。"""
    _crm_mode(monkeypatch)

    def fake_api(method: str, path: str, payload: dict = None, timeout: int = 30) -> dict:
        # 模拟 _crm_api 把 HTTP 409 转成 RuntimeError 的真实格式
        raise RuntimeError("CRM 接口 /api/v1/cases/push 失败（HTTP 409）：服务端现值已更新")

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "O", "title": "立案法院---小尔同学"}]
    data = {"sheets": {"主表": {
        "headers": headers, "rows": {"5": {"O": "旧法院"}},
        "row_ids": {"5": 101}, "row_versions": {"5": "2026-12-26T09:00:00"}}},
            "dirty": {"主表": {"5": {"O": {"old": "旧法院", "new": "本地未上传值"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_upload(dry_run=False)
        assert res["written"] == 0
        assert len(res["errors"]) == 1
        err = res["errors"][0]
        assert err["sheet"] == "主表" and err["row"] == 5
        assert "409" in err["error"] and "已被其他人修改" in err["error"]
        cache = _read_cache(path)
        assert cache["dirty"]["主表"]["5"]["O"]["new"] == "本地未上传值"
        assert cache["sheets"]["主表"]["row_versions"]["5"] == "2026-12-26T09:00:00"

        # 直接抛 HTTPError(409) 也应识别为版本冲突并保留脏数据
        def raise_http_error(method: str, path: str, payload: dict = None, timeout: int = 30) -> dict:
            raise HTTPError("http://127.0.0.1:8008/api/v1/cases/push", 409, "Conflict", {}, None)
        monkeypatch.setattr(server, "_crm_api", raise_http_error)
        res2 = server.local_upload(dry_run=False)
        assert "409" in res2["errors"][0]["error"]
        assert "5" in _read_cache(path)["dirty"]["主表"]
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_upload_old_cache_fallback_without_mapping(monkeypatch: Any, tmp_path: Any) -> None:
    """旧缓存没有 row_ids/row_versions：推送仍按原 {sheet, row, values} 格式发出。"""
    _crm_mode(monkeypatch)
    posted = []

    def fake_api(method: str, path: str, payload: dict = None, timeout: int = 30) -> dict:
        posted.append((method, path, payload))
        return {"code": 200, "data": {"id": 1}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "O", "title": "立案法院---小尔同学"}]
    data = {"sheets": {"主表": {"headers": headers, "rows": {"5": {"O": "旧法院"}}}},
            "dirty": {"主表": {"5": {"O": {"old": "旧法院", "new": "新法院"}}}},
            "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_upload(dry_run=False)
        assert res["written"] == 1 and res["errors"] == []
        assert posted == [("POST", "/api/v1/cases/push",
                           {"sheet": "主表", "row": 5, "values": {"court": "新法院"}})]
        cache = _read_cache(path)
        assert cache["dirty"] == {}
        # 响应未返回 case.updated_at 时不臆造版本号（row_ids 可顺带从响应 id 学习）
        assert "row_versions" not in cache["sheets"]["主表"]
    finally:
        server._SHEET_CACHE_STATE.update(old)


def test_crm_note_summary_push_uses_case_id_without_base_version(monkeypatch: Any, tmp_path: Any) -> None:
    """备注摘要写 remark 时带 case_id 定位但不带 base_updated_at，避免阻断备注保存。"""
    _crm_mode(monkeypatch)
    monkeypatch.setattr(server, "_note_author", lambda: "管理员")
    calls = []

    def fake_api(method: str, path: str, payload: dict = None, timeout: int = 30) -> dict:
        calls.append((method, path, payload))
        if path == "/api/v1/cases/push":
            return {"code": 200, "data": {
                "id": 55, "case": {"id": 55, "updated_at": "2026-12-26T11:00:00"}}}
        return {"code": 200, "data": {"id": 1}}

    monkeypatch.setattr(server, "_crm_api", fake_api)
    headers = [{"letter": "AB", "title": "备注（特别事项）"}]
    data = {"sheets": {"主表": {
        "headers": headers, "rows": {"5": {"AB": ""}},
        "row_ids": {"5": 55}, "row_versions": {"5": "2026-12-26T09:00:00"}}},
            "dirty": {}, "row_colors": {}, "synced_at": "", "docid": ""}
    path, old = _tmp_cache(monkeypatch, tmp_path, data)
    try:
        res = server.local_note_add("主表", 5, "客户回电", "2026-12-15")
        assert res["ok"] and res["summary_written"]
        push_call = calls[-1]
        assert push_call[1] == "/api/v1/cases/push"
        assert push_call[2]["case_id"] == 55
        assert "base_updated_at" not in push_call[2]
        ent = _read_cache(path)["sheets"]["主表"]
        assert ent["row_versions"]["5"] == "2026-12-26T11:00:00"
    finally:
        server._SHEET_CACHE_STATE.update(old)
