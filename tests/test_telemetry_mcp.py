from __future__ import annotations

from marsagent.utils import telemetry


def test_mcp_metrics_aggregation_24h_window() -> None:
    telemetry._metrics["mcp_calls"] = []
    telemetry.record_mcp_call(service_id="svc_a", tool_name="t1", success=True, elapsed_ms=120)
    telemetry.record_mcp_call(service_id="svc_a", tool_name="t1", success=False, elapsed_ms=240, error_code="AUTH_INVALID", trace_id="trace_x")
    summary = telemetry.get_metrics_summary()
    mcp = summary.get("mcp", {})
    assert mcp.get("total_calls", 0) >= 2
    svc = mcp.get("services", {}).get("svc_a", {})
    assert svc.get("total") == 2
    assert svc.get("success") == 1
    assert svc.get("errors", {}).get("AUTH_INVALID") == 1
    assert svc.get("last_error", {}).get("trace_id") == "trace_x"


def test_reset_metrics_clears_mcp_calls() -> None:
    telemetry._metrics["mcp_calls"] = []
    telemetry.record_mcp_call(service_id="svc_a", tool_name="t1", success=False, elapsed_ms=10, error_code="UPSTREAM_TIMEOUT")
    telemetry.reset_metrics()
    summary = telemetry.get_metrics_summary()
    assert summary.get("mcp", {}).get("total_calls") == 0
