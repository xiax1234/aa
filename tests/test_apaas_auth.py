from __future__ import annotations

from marsagent.agents.apaas import auth as apaas_auth_module


class _FakeClient:
    def __init__(self, url: str) -> None:
        self.url = url
        self.token = ""
        self.login_calls: list[tuple[str, str]] = []
        self.obo_headers: dict[str, str] = {}

    def login(self, username: str, password: str) -> None:
        self.login_calls.append((username, password))


def test_create_client_uses_loader_and_legacy_login(monkeypatch) -> None:
    called = {"loader": 0}

    def _fake_loader():
        called["loader"] += 1
        return _FakeClient

    monkeypatch.setattr(apaas_auth_module, "_load_apaas_client_cls", _fake_loader)
    monkeypatch.setattr(apaas_auth_module, "get_apaas_auth_mode", lambda: "legacy")
    monkeypatch.setattr(
        apaas_auth_module,
        "inject_obo_headers",
        lambda client, mars_user_id="", mars_user_login="": setattr(
            client, "obo_headers", {"mars_user_id": mars_user_id, "mars_user_login": mars_user_login}
        ),
    )

    client = apaas_auth_module._create_client(
        {"url": "http://apaas.example.com", "username": "u1", "password": "p1"},
        system_id="sys-1",
        mars_user_id="1001",
        mars_user_login="mars",
    )

    assert called["loader"] == 1
    assert isinstance(client, _FakeClient)
    assert client.login_calls == [("u1", "p1")]
    assert client.obo_headers == {"mars_user_id": "1001", "mars_user_login": "mars"}


def test_create_client_hybrid_mode_prefers_user_or_app_token(monkeypatch) -> None:
    monkeypatch.setattr(apaas_auth_module, "_load_apaas_client_cls", lambda: _FakeClient)
    monkeypatch.setattr(apaas_auth_module, "get_apaas_auth_mode", lambda: "hybrid")
    monkeypatch.setattr(
        apaas_auth_module,
        "inject_obo_headers",
        lambda client, mars_user_id="", mars_user_login="": None,
    )

    class _AuthSvc:
        @staticmethod
        def get_user_access_token(system_id: str, user_id: str = "", account: str = "") -> str:
            return ""

        @staticmethod
        def get_app_access_token(system_id: str) -> str:
            return "app-token-123"

    monkeypatch.setattr(apaas_auth_module, "apaas_auth_service", _AuthSvc())

    client = apaas_auth_module._create_client(
        {"url": "http://apaas.example.com", "username": "", "password": ""},
        system_id="sys-2",
    )
    assert isinstance(client, _FakeClient)
    assert client.token == "app-token-123"
