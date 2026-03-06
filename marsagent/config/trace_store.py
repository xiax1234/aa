"""Trace 持久化存储：MySQL 优先，失败回退 JSON。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

TRACE_TABLE = "marsagent_trace_store"
TRACE_JSON = Path("trace_records.json")
JSON_STORE = SafeJsonStore(TRACE_JSON)


class TraceStore:
    def __init__(self) -> None:
        self._pool: Any | None = None
        self._memory: dict[str, dict[str, Any]] = {}

    def init(self, pool: Any | None) -> None:
        self._pool = pool
        if pool:
            self._ensure_table()
        self._load_json()

    def _ensure_table(self) -> None:
        if not self._pool:
            return
        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {TRACE_TABLE} (
                        trace_id VARCHAR(64) PRIMARY KEY,
                        session_id VARCHAR(128) NOT NULL DEFAULT '',
                        user_message TEXT NULL,
                        payload LONGTEXT NOT NULL,
                        created_at DATETIME NOT NULL,
                        updated_at DATETIME NOT NULL,
                        INDEX idx_trace_session_id (session_id),
                        INDEX idx_trace_updated_at (updated_at)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
            conn.commit()
        finally:
            conn.close()

    def _load_json(self) -> None:
        data = JSON_STORE.read(default={})
        if isinstance(data, dict):
            self._memory = data

    def _save_json(self) -> None:
        JSON_STORE.write(self._memory)

    def save(self, record: dict[str, Any]) -> None:
        trace_id = str(record.get("trace_id") or "").strip()
        if not trace_id:
            return
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        record = dict(record)
        record.setdefault("updated_at", now.isoformat())
        record.setdefault("created_at", now.isoformat())

        payload = json.dumps(record, ensure_ascii=False, default=str)
        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        INSERT INTO {TRACE_TABLE} (trace_id, session_id, user_message, payload, created_at, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            session_id=VALUES(session_id),
                            user_message=VALUES(user_message),
                            payload=VALUES(payload),
                            updated_at=VALUES(updated_at)
                        """,
                        (
                            trace_id,
                            str(record.get("session_id") or ""),
                            str(record.get("request", {}).get("message") or ""),
                            payload,
                            now,
                            now,
                        ),
                    )
                conn.commit()
                conn.close()
            except Exception as e:
                logger.warning("trace_store_save_mysql_failed_fallback_json", error=str(e))

        self._memory[trace_id] = record
        self._save_json()

    def get(self, trace_id: str) -> dict[str, Any] | None:
        trace_id = (trace_id or "").strip()
        if not trace_id:
            return None
        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(f"SELECT payload FROM {TRACE_TABLE} WHERE trace_id=%s", (trace_id,))
                    row = cur.fetchone()
                conn.close()
                if row and row.get("payload"):
                    data = json.loads(row["payload"])
                    if isinstance(data, dict):
                        return data
            except Exception as e:
                logger.warning("trace_store_get_mysql_failed_fallback_json", error=str(e), trace_id=trace_id)
        data = self._memory.get(trace_id)
        return dict(data) if isinstance(data, dict) else None

    def list(self, limit: int = 50, session_id: str | None = None) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 50), 200))
        rows: list[dict[str, Any]] = []
        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    if session_id:
                        cur.execute(
                            f"SELECT payload FROM {TRACE_TABLE} WHERE session_id=%s ORDER BY updated_at DESC LIMIT %s",
                            (session_id, limit),
                        )
                    else:
                        cur.execute(f"SELECT payload FROM {TRACE_TABLE} ORDER BY updated_at DESC LIMIT %s", (limit,))
                    items = cur.fetchall() or []
                conn.close()
                for item in items:
                    try:
                        payload = json.loads(item.get("payload") or "{}")
                    except Exception:
                        payload = {}
                    if isinstance(payload, dict):
                        rows.append(payload)
                if rows:
                    return rows
            except Exception as e:
                logger.warning("trace_store_list_mysql_failed_fallback_json", error=str(e))

        values = list(self._memory.values())
        values.sort(key=lambda x: str((x or {}).get("updated_at") or ""), reverse=True)
        if session_id:
            values = [v for v in values if str((v or {}).get("session_id") or "") == session_id]
        return [dict(v) for v in values[:limit] if isinstance(v, dict)]


trace_store = TraceStore()


def init_trace_store(pool: Any | None) -> None:
    trace_store.init(pool)
