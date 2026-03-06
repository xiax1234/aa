from fastapi import FastAPI
from fastapi.testclient import TestClient

from marsagent.utils.error_response import build_error_response
from marsagent.utils.exception_handlers import register_exception_handlers
from marsagent.utils.exceptions import AgentNotFoundError, MarsAgentError, http_status_for_exception


def _build_test_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/raise-not-found")
    async def raise_not_found():
        raise AgentNotFoundError("agent missing")

    @app.get("/raise-generic")
    async def raise_generic():
        raise RuntimeError("boom")

    return app


def test_http_status_mapping():
    assert http_status_for_exception(AgentNotFoundError("x")) == 404
    assert http_status_for_exception(MarsAgentError("x")) == 500


def test_error_response_shape():
    payload = build_error_response(AgentNotFoundError("missing", detail="id=abc"))
    assert payload["success"] is False
    assert payload["error_code"] == "AgentNotFoundError"
    assert payload["message"] == "missing"
    assert payload["detail"] == "id=abc"
    assert "timestamp" in payload


def test_marsagent_exception_handler_returns_structured_json():
    client = TestClient(_build_test_app())
    resp = client.get("/raise-not-found")
    assert resp.status_code == 404
    body = resp.json()
    assert body["success"] is False
    assert body["error_code"] == "AgentNotFoundError"
    assert body["message"] == "agent missing"


def test_generic_exception_handler_returns_500():
    client = TestClient(_build_test_app(), raise_server_exceptions=False)
    resp = client.get("/raise-generic")
    assert resp.status_code == 500
    body = resp.json()
    assert body["success"] is False
    assert body["error_code"] == "InternalServerError"
