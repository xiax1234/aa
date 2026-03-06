from __future__ import annotations

import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "apaas-data-query" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from query_apaas import APaaSClient  # noqa: E402


class _Resp:
    def __init__(self, payload: dict, content_type: str = "application/json"):
        self._payload = payload
        self.headers = {"content-type": content_type}
        self.text = ""

    def json(self):
        return self._payload


class _Session:
    def __init__(self, resp: _Resp):
        self._resp = resp

    def get(self, *args, **kwargs):
        return self._resp


def _build_client(resp: _Resp) -> APaaSClient:
    client = APaaSClient.__new__(APaaSClient)
    client.session = _Session(resp)
    client.api_base = "https://example.com"
    client.token = "token"
    client.tenant_id = "tenant"
    return client


def test_query_process_todo_list_success() -> None:
    resp = _Resp(
        {
            "code": "ok",
            "message": "success",
            "data": {"table": [{"taskId": "t1"}], "total": 1},
        }
    )
    client = _build_client(resp)
    out = client.query_process_todo_list(menu_id="m1", page=1, page_size=10)
    assert out["total"] == 1
    assert out["table"][0]["taskId"] == "t1"


def test_query_process_todo_list_html_fallback_error() -> None:
    resp = _Resp({}, content_type="text/html")
    client = _build_client(resp)
    try:
        client.query_process_todo_list(menu_id="m1")
        assert False, "should raise on html fallback"
    except RuntimeError as e:
        assert "TODO_API_UNAVAILABLE" in str(e)

