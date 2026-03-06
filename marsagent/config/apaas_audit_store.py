"""aPaaS call audit store."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

AUDIT_FILE = Path("config_data/apaas_call_audit.json")
MAX_RECORDS = 20000
JSON_STORE = SafeJsonStore(AUDIT_FILE)


class APaaSAuditStore:
    def __init__(self) -> None:
        self._loaded = False
        self._records: list[dict[str, Any]] = []

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        raw = JSON_STORE.read(default=[])
        if isinstance(raw, list):
            self._records = [x for x in raw if isinstance(x, dict)]

    def _save(self) -> None:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        JSON_STORE.write(self._records[-MAX_RECORDS:])

    def add(self, record: dict[str, Any]) -> None:
        self._load()
        item = dict(record or {})
        item.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        self._records.append(item)
        if len(self._records) > MAX_RECORDS:
            self._records = self._records[-MAX_RECORDS:]
        self._save()

    def list(self, *, limit: int = 100, system_id: str = "", trace_id: str = "") -> list[dict[str, Any]]:
        self._load()
        items = self._records
        if system_id:
            items = [x for x in items if str(x.get("system_id") or "") == system_id]
        if trace_id:
            items = [x for x in items if str(x.get("trace_id") or "") == trace_id]
        n = max(1, min(int(limit or 100), 2000))
        return list(reversed(items[-n:]))

    def summary_24h(self) -> dict[str, Any]:
        self._load()
        now = datetime.now(timezone.utc)
        start = now - timedelta(hours=24)
        rows: list[dict[str, Any]] = []
        for r in self._records:
            try:
                ts = datetime.fromisoformat(str(r.get("created_at") or ""))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= start:
                    rows.append(r)
            except Exception:
                continue

        total = len(rows)
        success = sum(1 for x in rows if str(x.get("result") or "") == "success")
        denied = sum(1 for x in rows if str(x.get("result") or "") == "denied")
        failed = sum(1 for x in rows if str(x.get("result") or "") == "failed")
        confirm_total = sum(1 for x in rows if str(x.get("operation") or "") in {"create", "update", "delete"})
        confirm_pass = sum(1 for x in rows if str(x.get("operation") or "") in {"create", "update", "delete"} and str(x.get("result") or "") == "success")
        elapsed = sorted(int(x.get("elapsed_ms") or 0) for x in rows)
        p95 = elapsed[math.ceil(len(elapsed) * 0.95) - 1] if elapsed else 0

        by_key: dict[str, dict[str, Any]] = {}
        for x in rows:
            key = f"{x.get('system_id','')}|{x.get('skill_id','')}|{x.get('operation','query')}"
            item = by_key.setdefault(key, {"system_id": x.get("system_id", ""), "skill_id": x.get("skill_id", ""), "operation": x.get("operation", "query"), "total": 0, "success": 0})
            item["total"] += 1
            if str(x.get("result") or "") == "success":
                item["success"] += 1

        for item in by_key.values():
            total_item = int(item["total"] or 0)
            item["success_rate"] = round(item["success"] / total_item, 3) if total_item else 0.0

        return {
            "window_hours": 24,
            "total_calls": total,
            "success_rate": round(success / total, 3) if total else 0.0,
            "permission_denied_rate": round(denied / total, 3) if total else 0.0,
            "failed_rate": round(failed / total, 3) if total else 0.0,
            "p95_elapsed_ms": p95,
            "write_confirm_pass_rate": round(confirm_pass / confirm_total, 3) if confirm_total else 0.0,
            "by_system_skill_operation": list(by_key.values()),
            "alerts": {
                "high_failure_rate": failed / total > 0.2 if total else False,
                "permission_denied_spike": denied / total > 0.4 if total else False,
            },
        }


apaas_audit_store = APaaSAuditStore()
