"""OpenTelemetry 可观测性：分布式追踪、指标采集、LLM 用量监控。

提供：
- 分布式追踪（traces）：追踪编排器、各 Agent 的执行链路
- 指标采集（metrics）：Agent 执行次数、延迟、成功率
- LLM Token 用量记录
- 与 FastAPI 请求中间件集成

初始化时如果 OpenTelemetry SDK 不可用，静默降级为 no-op。
"""

from __future__ import annotations

import time
import random
import math
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Generator

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# ============================================================
# 全局状态
# ============================================================

_tracer = None
_meter = None
_initialized = False

# 指标收集器（内存模式，不依赖 OpenTelemetry）
_metrics: dict[str, Any] = {
    "agent_executions": {},       # agent_name -> count
    "agent_success": {},          # agent_name -> success_count
    "agent_latency_sum": {},      # agent_name -> total_seconds
    "orchestrator_runs": 0,
    "orchestrator_latency_sum": 0.0,
    "llm_calls": 0,
    "llm_tokens_prompt": 0,
    "llm_tokens_completion": 0,
    "http_requests": {},          # method:path -> count
    "http_latency_sum": {},       # method:path -> total_seconds
    "planner_routes": {},         # route_name -> count
    "planner_route_latency_sum": {},  # route_name -> total_seconds
    "mcp_calls": [],              # list[{ts, service_id, tool_name, success, elapsed_ms, error_code, trace_id}]
    "db_calls": [],               # list[{ts, datasource_id, success, elapsed_ms, error_code, trace_id}]
    "apaas_calls": [],            # list[{ts, system_id, skill_id, operation, result, elapsed_ms, ...}]
    "trace_events": [],           # list[{ts, trace_id, phase, step, status, elapsed_ms, ...}]
    "trace_index": {},            # trace_id -> summary
}

_TRACE_WINDOW_HOURS = 24
_TRACE_MAX_EVENTS = 20000
_sampling_config: dict[str, Any] = {
    "sample_rate": 1.0,
    "max_events_per_minute": 5000,
    "keep_errors": True,
}


# ============================================================
# 初始化
# ============================================================


def init_telemetry(
    service_name: str = "marsagent",
    otlp_endpoint: str = "",
) -> None:
    """初始化 OpenTelemetry SDK。

    如果 opentelemetry 包未安装，静默降级为内存指标收集。

    Args:
        service_name: 服务名称
        otlp_endpoint: OTLP 导出端点 (如 "http://localhost:4317")
    """
    global _tracer, _meter, _initialized

    if _initialized:
        return

    _initialized = True

    try:
        from opentelemetry import trace, metrics
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.resources import Resource, SERVICE_NAME

        resource = Resource.create({SERVICE_NAME: service_name})

        # Tracer
        tracer_provider = TracerProvider(resource=resource)

        if otlp_endpoint:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            tracer_provider.add_span_processor(BatchSpanProcessor(exporter))

        trace.set_tracer_provider(tracer_provider)
        _tracer = trace.get_tracer(service_name)

        # Meter
        meter_provider = MeterProvider(resource=resource)

        if otlp_endpoint:
            from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
            from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

            metric_exporter = OTLPMetricExporter(endpoint=otlp_endpoint)
            reader = PeriodicExportingMetricReader(metric_exporter, export_interval_millis=30000)
            meter_provider = MeterProvider(resource=resource, metric_readers=[reader])

        metrics.set_meter_provider(meter_provider)
        _meter = metrics.get_meter(service_name)

        logger.info(
            "telemetry_initialized",
            provider="opentelemetry",
            endpoint=otlp_endpoint or "none",
        )

    except ImportError:
        logger.info("telemetry_initialized", provider="memory", note="opentelemetry not installed, using memory metrics")

    except Exception as e:
        logger.warning("telemetry_init_failed", error=str(e), note="falling back to memory metrics")


# ============================================================
# 追踪 (Tracing)
# ============================================================


@contextmanager
def trace_span(
    name: str,
    attributes: dict[str, Any] | None = None,
) -> Generator:
    """创建追踪 span。

    如果 OpenTelemetry 可用，创建真实 span；否则仅记录执行时间。

    Usage:
        with trace_span("orchestrator.run", {"session_id": sid}):
            result = await run_orchestrator(...)
    """
    start = time.time()

    if _tracer:
        with _tracer.start_as_current_span(name, attributes=attributes or {}) as span:
            try:
                yield span
            except Exception as e:
                span.set_attribute("error", True)
                span.set_attribute("error.message", str(e))
                raise
            finally:
                span.set_attribute("duration_ms", round((time.time() - start) * 1000, 2))
    else:
        try:
            yield None
        finally:
            elapsed = time.time() - start
            logger.debug("trace_span", name=name, duration_ms=round(elapsed * 1000, 2))


# ============================================================
# 指标采集 (Metrics)
# ============================================================


def record_agent_execution(
    agent_name: str,
    success: bool,
    duration_seconds: float,
    metadata: dict[str, Any] | None = None,
) -> None:
    """记录 Agent 执行指标。"""
    _metrics["agent_executions"].setdefault(agent_name, 0)
    _metrics["agent_executions"][agent_name] += 1

    if success:
        _metrics["agent_success"].setdefault(agent_name, 0)
        _metrics["agent_success"][agent_name] += 1

    _metrics["agent_latency_sum"].setdefault(agent_name, 0.0)
    _metrics["agent_latency_sum"][agent_name] += duration_seconds

    # OpenTelemetry metrics
    if _meter:
        try:
            counter = _meter.create_counter(
                "agent.executions",
                description="Number of agent executions",
            )
            counter.add(1, {"agent": agent_name, "success": str(success)})

            histogram = _meter.create_histogram(
                "agent.duration",
                unit="s",
                description="Agent execution duration",
            )
            histogram.record(duration_seconds, {"agent": agent_name})
        except Exception:
            pass


def record_orchestrator_run(
    duration_seconds: float,
    intent: str = "",
    step_count: int = 0,
    success: bool = True,
) -> None:
    """记录编排器执行指标。"""
    _metrics["orchestrator_runs"] += 1
    _metrics["orchestrator_latency_sum"] += duration_seconds

    if _meter:
        try:
            counter = _meter.create_counter(
                "orchestrator.runs",
                description="Number of orchestrator runs",
            )
            counter.add(1, {"intent": intent, "success": str(success)})

            histogram = _meter.create_histogram(
                "orchestrator.duration",
                unit="s",
                description="Orchestrator run duration",
            )
            histogram.record(duration_seconds, {"intent": intent, "steps": str(step_count)})
        except Exception:
            pass


def record_llm_call(
    model: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    duration_seconds: float = 0.0,
) -> None:
    """记录 LLM 调用指标。"""
    _metrics["llm_calls"] += 1
    _metrics["llm_tokens_prompt"] += prompt_tokens
    _metrics["llm_tokens_completion"] += completion_tokens

    if _meter:
        try:
            counter = _meter.create_counter(
                "llm.calls",
                description="Number of LLM API calls",
            )
            counter.add(1, {"model": model})

            token_counter = _meter.create_counter(
                "llm.tokens",
                description="LLM tokens used",
            )
            token_counter.add(prompt_tokens, {"model": model, "type": "prompt"})
            token_counter.add(completion_tokens, {"model": model, "type": "completion"})
        except Exception:
            pass


def record_http_request(
    method: str,
    path: str,
    status_code: int,
    duration_seconds: float,
) -> None:
    """记录 HTTP 请求指标。"""
    key = f"{method}:{path}"
    _metrics["http_requests"].setdefault(key, 0)
    _metrics["http_requests"][key] += 1

    _metrics["http_latency_sum"].setdefault(key, 0.0)
    _metrics["http_latency_sum"][key] += duration_seconds

    if _meter:
        try:
            counter = _meter.create_counter(
                "http.requests",
                description="HTTP requests",
            )
            counter.add(1, {"method": method, "path": path, "status": str(status_code)})

            histogram = _meter.create_histogram(
                "http.duration",
                unit="s",
                description="HTTP request duration",
            )
            histogram.record(duration_seconds, {"method": method, "path": path})
        except Exception:
            pass


def record_planner_route(route_name: str, elapsed: float) -> None:
    """记录 Planner 路由分布与耗时。"""
    name = str(route_name or "unknown")
    _metrics["planner_routes"][name] = _metrics["planner_routes"].get(name, 0) + 1
    _metrics["planner_route_latency_sum"][name] = (
        _metrics["planner_route_latency_sum"].get(name, 0.0) + float(max(elapsed, 0.0))
    )


def _prune_trace_events(now: datetime | None = None) -> None:
    current = now or datetime.now(timezone.utc)
    win_start = current - timedelta(hours=_TRACE_WINDOW_HOURS)
    kept: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for item in _metrics.get("trace_events", []):
        try:
            ts = datetime.fromisoformat(str(item.get("ts") or ""))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if ts < win_start:
            continue
        kept.append(item)
        tid = str(item.get("trace_id") or "")
        if not tid:
            continue
        cur = index.setdefault(
            tid,
            {
                "trace_id": tid,
                "first_ts": item.get("ts"),
                "last_ts": item.get("ts"),
                "event_count": 0,
                "status": "running",
                "session_id": "",
                "intent": "",
                "error_code": "",
            },
        )
        cur["event_count"] = int(cur.get("event_count") or 0) + 1
        if str(item.get("ts") or "") < str(cur.get("first_ts") or ""):
            cur["first_ts"] = item.get("ts")
        if str(item.get("ts") or "") >= str(cur.get("last_ts") or ""):
            cur["last_ts"] = item.get("ts")
            if item.get("status"):
                cur["status"] = item.get("status")
            if item.get("session_id"):
                cur["session_id"] = item.get("session_id")
            if item.get("intent"):
                cur["intent"] = item.get("intent")
            if item.get("error_code"):
                cur["error_code"] = item.get("error_code")
    if len(kept) > _TRACE_MAX_EVENTS:
        kept = kept[-_TRACE_MAX_EVENTS:]
    _metrics["trace_events"] = kept
    _metrics["trace_index"] = index


def set_sampling_config(
    *,
    sample_rate: float | None = None,
    max_events_per_minute: int | None = None,
    keep_errors: bool | None = None,
) -> None:
    if sample_rate is not None:
        _sampling_config["sample_rate"] = float(max(0.0, min(1.0, sample_rate)))
    if max_events_per_minute is not None:
        _sampling_config["max_events_per_minute"] = int(max(100, max_events_per_minute))
    if keep_errors is not None:
        _sampling_config["keep_errors"] = bool(keep_errors)


def _should_keep_trace_event(status: str, error_code: str) -> bool:
    status_low = str(status or "").lower()
    err = str(error_code or "")
    if _sampling_config.get("keep_errors", True) and (status_low in {"error", "failed"} or err):
        return True
    now = datetime.now(timezone.utc)
    minute_key = now.strftime("%Y%m%d%H%M")
    buckets = _metrics.setdefault("trace_buckets", {})
    cnt = int(buckets.get(minute_key, 0))
    if cnt >= int(_sampling_config.get("max_events_per_minute", 5000)):
        return False
    keep = random.random() <= float(_sampling_config.get("sample_rate", 1.0))
    if keep:
        buckets[minute_key] = cnt + 1
        # 保留最近 4 个分钟桶
        keys = sorted(buckets.keys())
        if len(keys) > 4:
            for k in keys[:-4]:
                buckets.pop(k, None)
    return keep


def record_trace_event(
    *,
    trace_id: str,
    phase: str,
    step: str,
    status: str,
    elapsed_ms: int = 0,
    error_code: str | None = None,
    session_id: str = "",
    intent: str = "",
    agent_name: str = "",
    service_id: str = "",
    tool_name: str = "",
    message: str = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    tid = str(trace_id or "").strip()
    if not tid:
        return
    if not _should_keep_trace_event(status=status, error_code=str(error_code or "")):
        return
    item = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "trace_id": tid,
        "phase": str(phase or ""),
        "step": str(step or ""),
        "status": str(status or ""),
        "elapsed_ms": int(max(elapsed_ms, 0)),
        "error_code": str(error_code or ""),
        "session_id": str(session_id or ""),
        "intent": str(intent or ""),
        "agent_name": str(agent_name or ""),
        "service_id": str(service_id or ""),
        "tool_name": str(tool_name or ""),
        "message": str(message or ""),
        "metadata": metadata or {},
    }
    events = _metrics.setdefault("trace_events", [])
    events.append(item)
    if len(events) > _TRACE_MAX_EVENTS:
        del events[:-_TRACE_MAX_EVENTS]
    _prune_trace_events()


def record_execution_timeline(
    *,
    trace_id: str,
    execution_steps: list[dict[str, Any]],
    session_id: str = "",
    intent: str = "",
    error_code: str | None = None,
) -> None:
    for s in execution_steps or []:
        try:
            elapsed_ms = int(float(s.get("timestamp") or 0) * 1000)
        except Exception:
            elapsed_ms = 0
        data = s.get("data") if isinstance(s.get("data"), dict) else {}
        record_trace_event(
            trace_id=trace_id,
            phase=str(s.get("phase") or "execute"),
            step=str(s.get("title") or s.get("id") or ""),
            status=str(s.get("status") or ""),
            elapsed_ms=elapsed_ms,
            error_code=str(data.get("error_code") or error_code or ""),
            session_id=session_id,
            intent=intent,
            agent_name=str(s.get("agent") or ""),
            message=str(s.get("detail") or ""),
            metadata={
                "step_id": s.get("id"),
                "role": data.get("role"),
                "confidence": data.get("confidence"),
                "trace_id": s.get("trace_id"),
            },
        )


def get_execution_timeline(trace_id: str, page: int = 1, page_size: int = 200) -> dict[str, Any]:
    _prune_trace_events()
    tid = str(trace_id or "").strip()
    if not tid:
        return {"trace_id": "", "total": 0, "page": 1, "page_size": page_size, "items": []}
    events = [e for e in _metrics.get("trace_events", []) if str(e.get("trace_id") or "") == tid]
    events.sort(key=lambda x: str(x.get("ts") or ""))
    p = max(1, int(page or 1))
    ps = max(1, min(int(page_size or 200), 500))
    start = (p - 1) * ps
    end = start + ps
    idx = (_metrics.get("trace_index") or {}).get(tid, {})
    return {
        "trace_id": tid,
        "total": len(events),
        "page": p,
        "page_size": ps,
        "items": events[start:end],
        "summary": idx or None,
    }


def record_mcp_call(
    *,
    service_id: str,
    tool_name: str,
    success: bool,
    elapsed_ms: int,
    error_code: str | None = None,
    trace_id: str = "",
) -> None:
    """记录 MCP 运行时指标。"""
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "service_id": str(service_id or ""),
        "tool_name": str(tool_name or ""),
        "success": bool(success),
        "elapsed_ms": int(max(elapsed_ms, 0)),
        "error_code": str(error_code or ""),
        "trace_id": str(trace_id or ""),
    }
    calls = _metrics.setdefault("mcp_calls", [])
    calls.append(row)
    # 仅保留最近 5000 条
    if len(calls) > 5000:
        del calls[:-5000]
    if trace_id:
        record_trace_event(
            trace_id=trace_id,
            phase="tool",
            step=f"mcp:{tool_name}",
            status="done" if success else "error",
            elapsed_ms=int(max(elapsed_ms, 0)),
            error_code=error_code or "",
            service_id=service_id,
            tool_name=tool_name,
            message="MCP tool call",
        )


def record_db_call(
    *,
    datasource_id: str,
    success: bool,
    elapsed_ms: int,
    error_code: str | None = None,
    trace_id: str = "",
    sql_preview: str = "",
) -> None:
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "datasource_id": str(datasource_id or ""),
        "success": bool(success),
        "elapsed_ms": int(max(elapsed_ms, 0)),
        "error_code": str(error_code or ""),
        "trace_id": str(trace_id or ""),
        "sql_preview": str(sql_preview or "")[:200],
    }
    calls = _metrics.setdefault("db_calls", [])
    calls.append(row)
    if len(calls) > 5000:
        del calls[:-5000]
    if trace_id:
        record_trace_event(
            trace_id=trace_id,
            phase="tool",
            step=f"db:{datasource_id}",
            status="done" if success else "error",
            elapsed_ms=int(max(elapsed_ms, 0)),
            error_code=error_code or "",
            message="DB query",
            metadata={"sql_preview": str(sql_preview or "")[:200]},
        )


def record_apaas_call(
    *,
    trace_id: str = "",
    tenant_id: str = "default",
    mars_user_id: str = "",
    apaas_user_id: str = "",
    system_id: str = "",
    menu_name: str = "",
    skill_id: str = "",
    operation: str = "query",
    result: str = "success",
    error_code: str = "",
    elapsed_ms: int = 0,
) -> None:
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "trace_id": str(trace_id or ""),
        "tenant_id": str(tenant_id or "default"),
        "mars_user_id": str(mars_user_id or ""),
        "apaas_user_id": str(apaas_user_id or ""),
        "system_id": str(system_id or ""),
        "menu_name": str(menu_name or ""),
        "skill_id": str(skill_id or ""),
        "operation": str(operation or "query"),
        "result": str(result or "success"),
        "error_code": str(error_code or ""),
        "elapsed_ms": int(max(elapsed_ms, 0)),
    }
    calls = _metrics.setdefault("apaas_calls", [])
    calls.append(row)
    if len(calls) > 5000:
        del calls[:-5000]

    if trace_id:
        status = "done" if result == "success" else ("warn" if result == "denied" else "error")
        record_trace_event(
            trace_id=trace_id,
            phase="apaas",
            step=f"apaas:{operation}",
            status=status,
            elapsed_ms=int(max(elapsed_ms, 0)),
            error_code=error_code or "",
            service_id=system_id,
            message=f"apaas {result}",
            metadata={"skill_id": skill_id, "menu_name": menu_name, "apaas_user_id": apaas_user_id, "mars_user_id": mars_user_id},
        )


# ============================================================
# 指标查询
# ============================================================


def get_metrics_summary() -> dict[str, Any]:
    """获取指标汇总。"""
    agent_stats = {}
    for agent_name, total in _metrics["agent_executions"].items():
        success = _metrics["agent_success"].get(agent_name, 0)
        latency_sum = _metrics["agent_latency_sum"].get(agent_name, 0.0)
        agent_stats[agent_name] = {
            "total_executions": total,
            "success_count": success,
            "success_rate": round(success / total, 3) if total > 0 else 0,
            "avg_latency_s": round(latency_sum / total, 3) if total > 0 else 0,
        }

    orch_runs = _metrics["orchestrator_runs"]
    now = datetime.now(timezone.utc)
    win_start = now - timedelta(hours=24)
    recent_calls = []
    for r in _metrics.get("mcp_calls", []):
        try:
            ts = datetime.fromisoformat(str(r.get("ts") or ""))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts >= win_start:
                recent_calls.append(r)
        except Exception:
            continue
    mcp_by_service: dict[str, dict[str, Any]] = {}
    for r in recent_calls:
        sid = str(r.get("service_id") or "unknown")
        it = mcp_by_service.setdefault(
            sid,
            {"total": 0, "success": 0, "latency_sum_ms": 0, "errors": {}, "last_error": None},
        )
        it["total"] += 1
        if bool(r.get("success")):
            it["success"] += 1
        it["latency_sum_ms"] += int(r.get("elapsed_ms") or 0)
        ec = str(r.get("error_code") or "")
        if ec:
            it["errors"][ec] = int(it["errors"].get(ec, 0)) + 1
            it["last_error"] = {
                "error_code": ec,
                "trace_id": str(r.get("trace_id") or ""),
                "tool_name": str(r.get("tool_name") or ""),
                "ts": str(r.get("ts") or ""),
            }
    for sid, it in mcp_by_service.items():
        total = int(it["total"] or 0)
        it["success_rate"] = round((int(it["success"]) / total), 3) if total > 0 else 0
        it["avg_latency_ms"] = round((int(it["latency_sum_ms"]) / total), 1) if total > 0 else 0.0

    recent_apaas: list[dict[str, Any]] = []
    for r in _metrics.get("apaas_calls", []):
        try:
            ts = datetime.fromisoformat(str(r.get("ts") or ""))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts >= win_start:
                recent_apaas.append(r)
        except Exception:
            continue
    apaas_total = len(recent_apaas)
    apaas_success = sum(1 for x in recent_apaas if str(x.get("result") or "") == "success")
    apaas_denied = sum(1 for x in recent_apaas if str(x.get("result") or "") == "denied")
    apaas_elapsed = sorted(int(x.get("elapsed_ms") or 0) for x in recent_apaas)
    apaas_p95 = apaas_elapsed[math.ceil(len(apaas_elapsed) * 0.95) - 1] if apaas_elapsed else 0
    token_refresh_failure_alert = False
    try:
        from marsagent.services.apaas_auth_service import apaas_auth_service
        from marsagent.config.datasource_config import datasource_config

        for s in datasource_config.list_apaas_systems():
            if apaas_auth_service.get_refresh_failure_count(s.id) >= 3:
                token_refresh_failure_alert = True
                break
    except Exception:
        token_refresh_failure_alert = False

    return {
        "agents": agent_stats,
        "orchestrator": {
            "total_runs": orch_runs,
            "avg_latency_s": round(_metrics["orchestrator_latency_sum"] / orch_runs, 3) if orch_runs > 0 else 0,
        },
        "llm": {
            "total_calls": _metrics["llm_calls"],
            "total_prompt_tokens": _metrics["llm_tokens_prompt"],
            "total_completion_tokens": _metrics["llm_tokens_completion"],
            "total_tokens": _metrics["llm_tokens_prompt"] + _metrics["llm_tokens_completion"],
        },
        "http": {
            "total_requests": sum(_metrics["http_requests"].values()),
            "top_endpoints": dict(
                sorted(_metrics["http_requests"].items(), key=lambda x: x[1], reverse=True)[:10]
            ),
        },
        "planner": {
            "routes": dict(_metrics["planner_routes"]),
            "route_avg_latency": {
                k: round(_metrics["planner_route_latency_sum"].get(k, 0.0) / max(v, 1), 3)
                for k, v in _metrics["planner_routes"].items()
            },
        },
        "mcp": {
            "window_hours": 24,
            "total_calls": len(recent_calls),
            "services": mcp_by_service,
        },
        "apaas": {
            "window_hours": 24,
            "total_calls": apaas_total,
            "success_rate": round(apaas_success / apaas_total, 3) if apaas_total else 0.0,
            "permission_denied_rate": round(apaas_denied / apaas_total, 3) if apaas_total else 0.0,
            "p95_elapsed_ms": apaas_p95,
            "token_refresh_failure_alert": token_refresh_failure_alert,
        },
    }


def export_telemetry(
    *,
    format: str = "json",
    sample_rate: float | None = None,
    max_items: int = 5000,
    sanitize: bool = True,
) -> dict[str, Any] | str:
    """导出 telemetry 数据，支持 json/prometheus 两种格式。"""
    from marsagent.utils.sanitizer import sanitize_payload

    _prune_trace_events()
    effective_rate = float(_sampling_config.get("sample_rate", 1.0)) if sample_rate is None else float(max(0.0, min(1.0, sample_rate)))
    events = list(_metrics.get("trace_events", []))
    sampled: list[dict[str, Any]] = []
    for e in events:
        if len(sampled) >= int(max_items):
            break
        status = str(e.get("status") or "").lower()
        if _sampling_config.get("keep_errors", True) and (status in {"error", "failed"} or str(e.get("error_code") or "")):
            sampled.append(e)
            continue
        if random.random() <= effective_rate:
            sampled.append(e)

    summary = get_metrics_summary()
    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "sampling": {
            "rate": effective_rate,
            "max_items": int(max_items),
            "keep_errors": bool(_sampling_config.get("keep_errors", True)),
        },
        "summary": summary,
        "trace_events": sampled,
    }
    if sanitize:
        payload = sanitize_payload(payload)

    if str(format).lower() in {"prom", "prometheus", "text"}:
        lines: list[str] = []
        lines.append("# HELP marsagent_orchestrator_runs Total orchestrator runs")
        lines.append("# TYPE marsagent_orchestrator_runs counter")
        lines.append(f"marsagent_orchestrator_runs {int(summary.get('orchestrator', {}).get('total_runs', 0))}")
        for sid, svc in (summary.get("mcp", {}).get("services", {}) or {}).items():
            total = int(svc.get("total", 0))
            succ = int(svc.get("success", 0))
            avg = float(svc.get("avg_latency_ms", 0.0))
            lines.append(f'marsagent_mcp_calls_total{{service_id="{sid}"}} {total}')
            lines.append(f'marsagent_mcp_calls_success{{service_id="{sid}"}} {succ}')
            lines.append(f'marsagent_mcp_latency_avg_ms{{service_id="{sid}"}} {avg}')
            for ec, c in (svc.get("errors", {}) or {}).items():
                lines.append(f'marsagent_mcp_errors_total{{service_id="{sid}",error_code="{ec}"}} {int(c)}')
        return "\n".join(lines) + "\n"

    return payload


def reset_metrics() -> None:
    """重置内存指标（测试用）。"""
    _metrics["agent_executions"].clear()
    _metrics["agent_success"].clear()
    _metrics["agent_latency_sum"].clear()
    _metrics["orchestrator_runs"] = 0
    _metrics["orchestrator_latency_sum"] = 0.0
    _metrics["llm_calls"] = 0
    _metrics["llm_tokens_prompt"] = 0
    _metrics["llm_tokens_completion"] = 0
    _metrics["http_requests"].clear()
    _metrics["http_latency_sum"].clear()
    _metrics["planner_routes"].clear()
    _metrics["planner_route_latency_sum"].clear()
    _metrics["mcp_calls"] = []
    _metrics["db_calls"] = []
    _metrics["apaas_calls"] = []
    _metrics["trace_events"] = []
    _metrics["trace_index"] = {}
    _metrics["trace_buckets"] = {}
