from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from marsagent.models.schemas import APaaSSystemConfig


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    import marsagent.routers.apaas as apaas_module

    monkeypatch.setattr(
        apaas_module,
        "_require_admin",
        lambda _request: {"username": "admin", "role": "admin"},
    )

    app = FastAPI()
    app.include_router(apaas_module.router)
    return TestClient(app)


def test_apaas_test_endpoint_fallback_to_legacy_success(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import marsagent.routers.apaas as apaas_module

    cfg = APaaSSystemConfig(
        id="sys-a",
        name="系统A",
        url="http://example.com/app/",
        auth_type="client_credentials",
        client_id="cid",
        token_url="http://example.com/xdap-open/token",
        username="admin",
    )
    monkeypatch.setattr(apaas_module.datasource_config, "get_apaas_system", lambda _sid: cfg)
    monkeypatch.setattr(
        apaas_module.apaas_auth_service,
        "test_credentials",
        lambda _sid, allow_legacy=True: (_ for _ in ()).throw(RuntimeError("client_secret_missing")),
    )
    monkeypatch.setattr("marsagent.config.vault.vault.get_apaas_password", lambda _sid, _fallback="": "pwd")

    class FakeClient:
        def __init__(self, _url: str) -> None:
            self.url = _url

        def login(self, _username: str, _password: str) -> dict:
            return {"ok": True}

    monkeypatch.setattr(apaas_module, "_load_apaas_client_cls", lambda: FakeClient)

    resp = client.post("/api/v1/apaas-systems/sys-a/test")
    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is True
    checks = data.get("checks") or []
    assert any(c.get("method") == "credential" and c.get("ok") is False for c in checks)
    assert any(c.get("method") == "legacy_password" and c.get("ok") is True for c in checks)


def test_apaas_test_endpoint_returns_combined_errors(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import marsagent.routers.apaas as apaas_module

    cfg = APaaSSystemConfig(
        id="sys-b",
        name="系统B",
        url="http://example.com/app/",
        auth_type="client_credentials",
        client_id="cid",
        username="admin",
    )
    monkeypatch.setattr(apaas_module.datasource_config, "get_apaas_system", lambda _sid: cfg)
    monkeypatch.setattr(
        apaas_module.apaas_auth_service,
        "test_credentials",
        lambda _sid, allow_legacy=True: (_ for _ in ()).throw(RuntimeError("token_endpoint_401")),
    )
    monkeypatch.setattr("marsagent.config.vault.vault.get_apaas_password", lambda _sid, _fallback="": "")

    resp = client.post("/api/v1/apaas-systems/sys-b/test")
    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is False
    error = str(data.get("error") or "")
    assert "凭证测试失败" in error
    assert "账号密码测试失败" in error
    assert "token_endpoint_401" in error
    assert "未配置密码" in error


def test_apaas_test_endpoint_reports_import_failure(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import marsagent.routers.apaas as apaas_module

    cfg = APaaSSystemConfig(
        id="sys-c",
        name="系统C",
        url="http://example.com/app/",
        auth_type="legacy_password",
        username="admin",
    )
    monkeypatch.setattr(apaas_module.datasource_config, "get_apaas_system", lambda _sid: cfg)
    monkeypatch.setattr("marsagent.config.vault.vault.get_apaas_password", lambda _sid, _fallback="": "pwd")
    monkeypatch.setattr(
        apaas_module,
        "_load_apaas_client_cls",
        lambda: (_ for _ in ()).throw(RuntimeError("query_apaas_import_failed:No module named query_apaas")),
    )

    resp = client.post("/api/v1/apaas-systems/sys-c/test")
    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is False
    assert "query_apaas_import_failed" in str(data.get("error") or "")
