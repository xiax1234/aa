from fastapi.testclient import TestClient

from marsagent.main import app


def test_health_deep_contains_dependencies(monkeypatch):
    from marsagent.routers import system as system_router

    async def _fake_checks():
        return {
            "mysql": {"status": "ok", "latency_ms": 1},
            "redis": {"status": "warning", "latency_ms": 2},
        }

    monkeypatch.setattr(system_router, "run_deep_checks", _fake_checks)
    client = TestClient(app)
    resp = client.get("/api/v1/system/health?deep=true")
    assert resp.status_code == 200
    data = resp.json()
    assert "dependencies" in data
    assert data["status"] in {"healthy", "warning", "degraded"}


def test_metrics_endpoint_prometheus_text():
    client = TestClient(app)
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "marsagent_orchestrator_runs" in resp.text
