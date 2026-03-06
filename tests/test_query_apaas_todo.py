from __future__ import annotations

from types import SimpleNamespace

from marsagent.agents import apaas_agent  # noqa: F401  # ensure script path is loaded
from query_apaas import APaaSClient


def _mock_resp(payload: dict, *, content_type: str = "application/json", text: str = ""):
    return SimpleNamespace(
        headers={"content-type": content_type},
        text=text,
        json=lambda: payload,
    )


def test_query_todo_data_parses_data_list_shape() -> None:
    client = APaaSClient.__new__(APaaSClient)
    client.api_base = "http://x"
    client.app_id = "app1"
    client.timeout = (1, 1)
    client._get_headers = lambda: {}

    calls = {"n": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return _mock_resp({"code": "error", "message": "not found"})
        return _mock_resp({"code": "ok", "data": {"list": [{"title": "t1"}]}})

    def fake_get(url, headers=None, params=None, timeout=None):
        return _mock_resp({"code": "error", "message": "not found"})

    client.session = SimpleNamespace(post=fake_post, get=fake_get)
    client._todo_session_override = SimpleNamespace(post=fake_post, get=fake_get)
    result = client.query_todo_data(menu_id="m1", page=1, page_size=20)
    assert result["total"] == 1
    assert result["table"][0]["title"] == "t1"
    assert calls["n"] >= 2


def test_query_todo_data_post_not_supported_returns_unavailable() -> None:
    client = APaaSClient.__new__(APaaSClient)
    client.api_base = "http://x"
    client.app_id = "app1"
    client.timeout = (1, 1)
    client._get_headers = lambda: {}

    calls = {"post": 0, "get": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["post"] += 1
        return _mock_resp({"code": "error", "message": "Request method 'POST' not supported"})

    def fake_get(url, headers=None, params=None, timeout=None):
        calls["get"] += 1
        return _mock_resp({"code": "ok", "data": {"rows": [{"name": "todo1"}]}})

    client.session = SimpleNamespace(post=fake_post, get=fake_get)
    client._todo_session_override = SimpleNamespace(post=fake_post, get=fake_get)
    try:
        client.query_todo_data(menu_id="m1", page=1, page_size=20)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "TODO_API_UNAVAILABLE" in str(e)
    assert calls["post"] >= 1
    # POST not supported 时应快速失败，不再进入慢 GET 探测
    assert calls["get"] == 0


def test_query_todo_data_unavailable_when_post_not_supported_and_get_html() -> None:
    client = APaaSClient.__new__(APaaSClient)
    client.api_base = "http://x"
    client.app_id = "app1"
    client.timeout = (1, 1)
    client._get_headers = lambda: {}

    def fake_post(url, headers=None, json=None, timeout=None):
        return _mock_resp({"code": "error", "message": "Request method 'POST' not supported"})

    def fake_get(url, headers=None, params=None, timeout=None):
        return _mock_resp({}, content_type="text/html", text="<!DOCTYPE html>")

    client.session = SimpleNamespace(post=fake_post, get=fake_get)
    client._todo_session_override = SimpleNamespace(post=fake_post, get=fake_get)
    try:
        client.query_todo_data(menu_id="m1", page=1, page_size=20)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "TODO_API_UNAVAILABLE" in str(e)
