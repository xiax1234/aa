from __future__ import annotations

from fastapi.testclient import TestClient

from marsagent.main import app
from marsagent.utils.sanitizer import sanitize_payload
from marsagent.utils.telemetry import export_telemetry, record_trace_event, reset_metrics


def test_sanitize_payload_masks_sensitive_fields() -> None:
    data = {
        "api_key": "abcdef123456",
        "url": "https://example.com/api?token=abc123&x=1",
        "nested": {"Authorization": "Bearer xxxxxx"},
    }
    out = sanitize_payload(data)
    assert out["api_key"] == "***"
    assert "token=%2A%2A%2A" in out["url"]
    assert out["nested"]["Authorization"] == "***"


def test_export_telemetry_json_keeps_error_and_masks() -> None:
    reset_metrics()
    record_trace_event(
        trace_id="t_exp_1",
        phase="tool",
        step="mcp:google_cse_search",
        status="error",
        error_code="AUTH_INVALID",
        message="bad",
        metadata={"url": "https://a.com?q=1&key=secret"},
    )
    payload = export_telemetry(format="json", sample_rate=0.0, max_items=100, sanitize=True)
    assert isinstance(payload, dict)
    assert payload["trace_events"]
    assert payload["trace_events"][0]["error_code"] == "AUTH_INVALID"
    assert "key=%2A%2A%2A" in str(payload["trace_events"][0]["metadata"].get("url", ""))


def test_export_telemetry_prometheus_format() -> None:
    reset_metrics()
    record_trace_event(trace_id="t_exp_2", phase="planner", step="route", status="done")
    txt = export_telemetry(format="prom", sample_rate=1.0, max_items=20, sanitize=True)
    assert isinstance(txt, str)
    assert "marsagent_orchestrator_runs" in txt


def test_telemetry_export_api() -> None:
    reset_metrics()
    record_trace_event(trace_id="t_api_1", phase="planner", step="x", status="done")
    client = TestClient(app)
    r1 = client.get("/api/v1/telemetry/export?format=json&sample_rate=1")
    assert r1.status_code == 200
    assert "trace_events" in r1.json()
    r2 = client.get("/api/v1/telemetry/export?format=prom")
    assert r2.status_code == 200
    assert "marsagent_orchestrator_runs" in r2.text
