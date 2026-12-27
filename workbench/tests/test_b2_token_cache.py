# -*- coding: utf-8 -*-
"""第二批修复测试：工作台 CRM 访问令牌缓存时长与后端 expires_in 对齐。"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


class _FakeResp:
    """urlopen 的极简上下文管理器替身。"""

    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_crm_token_cache_ttl_matches_expires_in(monkeypatch):
    """令牌缓存按 expires_in-60 秒过期，不再固定缓存 6 小时。"""
    calls = {"n": 0}

    def fake_urlopen(req, timeout=15):
        calls["n"] += 1
        return _FakeResp({"data": {"access_token": f"tok{calls['n']}", "expires_in": 900}})

    monkeypatch.setattr(
        server, "_storage_cfg",
        lambda: {"crm": {"base_url": "http://127.0.0.1:8008", "username": "u", "password": "p"}},
    )
    monkeypatch.setattr(server, "urlopen", fake_urlopen)
    old = dict(server._CRM_TOKEN)
    try:
        server._CRM_TOKEN.update(token="", ts=0.0, ttl=840)
        assert server._crm_token() == "tok1"
        assert server._CRM_TOKEN["ttl"] == 840
        # 未过期时复用缓存，不重复登录
        assert server._crm_token() == "tok1" and calls["n"] == 1
        # 超过 840 秒（但远小于旧的 6 小时）后应重新登录
        server._CRM_TOKEN["ts"] = time.time() - 841
        assert server._crm_token() == "tok2" and calls["n"] == 2
        # expires_in=120 时 ttl 下限为 60 秒
        monkeypatch.setattr(
            server, "urlopen",
            lambda req, timeout=15: _FakeResp({"data": {"access_token": "tok3", "expires_in": 120}}),
        )
        server._CRM_TOKEN["ts"] = 0.0
        assert server._crm_token() == "tok3"
        assert server._CRM_TOKEN["ttl"] == 60
    finally:
        server._CRM_TOKEN.clear()
        server._CRM_TOKEN.update(old)
