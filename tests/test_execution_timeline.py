from __future__ import annotations

from fastapi.testclient import TestClient

from marsagent.main import app
from marsagent.utils import telemetry


def test_execution_timeline_pagination_and_summary() -> None:
    telemetry.reset_metrics()
    for i in range(5):
        telemetry.record_trace_event(
            trace_id="trace_timeline_1",
            phase="execute",
            step=f"step_{i}",
            status="done",
            elapsed_ms=10 + i,
            session_id="s1",
            intent="test",
        )
    payload = telemetry.get_execution_timeline("trace_timeline_1", page=2, page_size=2)
    assert payload["trace_id"] == "trace_timeline_1"
    assert payload["total"] == 5
    assert payload["page"] == 2
    assert len(payload["items"]) == 2
    assert isinstance(payload.get("summary"), dict)


def test_execution_timeline_api() -> None:
    telemetry.reset_metrics()
    telemetry.record_trace_event(
        trace_id="trace_timeline_api",
        phase="planner",
        step="route:llm_selection",
        status="done",
        elapsed_ms=12,
    )
    client = TestClient(app)
    ok = client.get("/api/v1/execution-timeline/trace_timeline_api?page=1&page_size=50")
    assert ok.status_code == 200
    data = ok.json()
    assert data["trace_id"] == "trace_timeline_api"
    assert data["total"] >= 1
    assert isinstance(data["items"], list)

    miss = client.get("/api/v1/execution-timeline/not_exists")
    assert miss.status_code == 404
