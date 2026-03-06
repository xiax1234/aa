"""Utilities for constructing structured conversation context for planner/agents."""

from __future__ import annotations

from typing import Any


def _safe_text(value: Any) -> str:
    return str(value or "").strip()


def build_execution_summary(message: dict[str, Any]) -> dict[str, Any]:
    """Extract a normalized execution summary from one assistant message."""
    if not isinstance(message, dict):
        return {}

    metadata = message.get("metadata")
    if not isinstance(metadata, dict):
        return {}

    execution_steps = metadata.get("execution_steps")
    if not isinstance(execution_steps, list):
        execution_steps = []

    done_steps = [s for s in execution_steps if isinstance(s, dict) and str(s.get("status") or "").lower() == "done"]
    last_done = done_steps[-1] if done_steps else {}
    last_data = last_done.get("data") if isinstance(last_done, dict) and isinstance(last_done.get("data"), dict) else {}

    columns: list[str] = []
    row_count = None
    if isinstance(last_data.get("columns"), list):
        columns = [str(c) for c in last_data.get("columns")[:50]]
    if last_data.get("row_count") is not None:
        row_count = last_data.get("row_count")

    agent_name = _safe_text(last_done.get("agent") if isinstance(last_done, dict) else "")
    if not agent_name:
        agent_name = _safe_text(metadata.get("agent_name") or metadata.get("final_agent"))

    summary = {
        "intent": _safe_text(metadata.get("intent")),
        "agent_name": agent_name,
        "success": not bool(metadata.get("error_code")),
        "data_schema": {
            "columns": columns,
            "row_count": row_count,
        },
        "sql": _safe_text(last_data.get("sql") or metadata.get("sql")),
        "menu_name": _safe_text(last_data.get("menu_name") or metadata.get("menu_name")),
        "error": _safe_text(metadata.get("error_code") or metadata.get("error")),
        "summary_excerpt": _safe_text(message.get("content"))[:500],
        "final_source": _safe_text(metadata.get("final_source")),
    }

    if not summary["intent"] and summary["summary_excerpt"]:
        summary["intent"] = _safe_text(metadata.get("intent_label") or "")

    if not summary["agent_name"] and isinstance(metadata.get("agent_results"), dict):
        # Fallback for older metadata payloads.
        for _, result in metadata.get("agent_results", {}).items():
            if isinstance(result, dict):
                summary["agent_name"] = _safe_text(result.get("agent_name") or result.get("agent"))
                if not summary["sql"]:
                    m = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
                    summary["sql"] = _safe_text(m.get("sql"))
                break

    return summary


def build_structured_history(messages: list[dict[str, Any]], max_turns: int = 8) -> dict[str, Any]:
    """Build normalized history text + last execution summary from chat messages."""
    if not isinstance(messages, list) or not messages:
        return {"history_text": "", "last_execution": None, "turn_count": 0}

    selected = messages[-max_turns:] if max_turns > 0 else messages
    lines: list[str] = []
    last_execution: dict[str, Any] | None = None

    for msg in selected:
        if not isinstance(msg, dict):
            continue
        role = _safe_text(msg.get("role") or "unknown")
        content = _safe_text(msg.get("content"))

        if role == "assistant":
            this_summary = build_execution_summary(msg)
            if not last_execution:
                if this_summary:
                    last_execution = this_summary
            excerpt = content[:500]
            line = f"assistant: {excerpt}"
            if this_summary:
                marker_base = this_summary
            else:
                marker_base = last_execution
            if marker_base:
                agent_name = _safe_text(marker_base.get("agent_name") or "未知")
                row_count = (marker_base.get("data_schema") or {}).get("row_count")
                sql = _safe_text(marker_base.get("sql"))
                marker = f"[上轮执行: {agent_name}"
                if row_count is not None:
                    marker += f", {row_count}行"
                if sql:
                    marker += f", SQL: {sql[:100]}"
                marker += "]"
                line = f"{line}\n{marker}"
            lines.append(line)
        else:
            lines.append(f"{role}: {content[:500]}")

    return {
        "history_text": "\n".join(lines).strip(),
        "last_execution": last_execution,
        "turn_count": len(selected),
    }
