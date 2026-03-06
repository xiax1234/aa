"""配置变更审计与回滚快照存储。"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from marsagent.utils.json_store import SafeJsonStore
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

AUDIT_FILE = Path("config_data/config_audit.json")
MAX_RECORDS = 5000
JSON_STORE = SafeJsonStore(AUDIT_FILE)


class ConfigAuditStore:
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

    def add(
        self,
        *,
        entity_type: str,
        entity_id: str,
        action: str,
        changed_by: str,
        before: Any,
        after: Any,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._load()
        item = {
            "event_id": f"cfg_{uuid4().hex[:12]}",
            "ts": int(time.time()),
            "entity_type": str(entity_type or ""),
            "entity_id": str(entity_id or ""),
            "action": str(action or "update"),
            "changed_by": str(changed_by or "unknown"),
            "before": before,
            "after": after,
            "metadata": dict(metadata or {}),
        }
        self._records.append(item)
        if len(self._records) > MAX_RECORDS:
            self._records = self._records[-MAX_RECORDS:]
        self._save()
        return item

    def list(
        self,
        *,
        limit: int = 100,
        entity_type: str = "",
        entity_id: str = "",
    ) -> list[dict[str, Any]]:
        self._load()
        items = self._records
        if entity_type:
            items = [x for x in items if str(x.get("entity_type") or "") == entity_type]
        if entity_id:
            items = [x for x in items if str(x.get("entity_id") or "") == entity_id]
        n = max(1, min(int(limit or 100), 1000))
        return list(reversed(items[-n:]))

    def get(self, event_id: str) -> dict[str, Any] | None:
        self._load()
        for x in self._records:
            if str(x.get("event_id") or "") == str(event_id or ""):
                return dict(x)
        return None


config_audit_store = ConfigAuditStore()
