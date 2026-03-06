"""LLM 调用审计存储：MySQL 优先，失败回退 JSON。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

AUDIT_TABLE = "marsagent_model_usage_audit"
AUDIT_JSON = Path("config_data/model_usage_audit.json")
MAX_RECORDS = 50000

_SENSITIVE_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("api_key", re.compile(r"\b(?:sk|rk|ak|pk)_[A-Za-z0-9\-_]{16,}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-\._~\+\/]+=*")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone_cn", re.compile(r"\b1[3-9]\d{9}\b")),
    ("id_card_cn", re.compile(r"\b\d{17}[\dXx]\b")),
    ("bank_card", re.compile(r"\b\d{16,19}\b")),
]


def detect_sensitive_types(text: str) -> list[str]:
    source = str(text or "")
    if not source:
        return []
    hits: set[str] = set()
    for label, pattern in _SENSITIVE_RULES:
        if pattern.search(source):
            hits.add(label)
    return sorted(hits)


class ModelUsageAuditStore:
    def __init__(self) -> None:
        self._pool: Any | None = None
        self._memory: list[dict[str, Any]] = []
        self._loaded = False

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
                    CREATE TABLE IF NOT EXISTS {AUDIT_TABLE} (
                        id BIGINT PRIMARY KEY AUTO_INCREMENT,
                        created_at DATETIME NOT NULL,
                        model_id VARCHAR(128) NOT NULL DEFAULT '',
                        model_name VARCHAR(255) NOT NULL DEFAULT '',
                        provider VARCHAR(64) NOT NULL DEFAULT '',
                        base_url VARCHAR(512) NOT NULL DEFAULT '',
                        session_id VARCHAR(128) NOT NULL DEFAULT '',
                        trace_id VARCHAR(64) NOT NULL DEFAULT '',
                        channel VARCHAR(32) NOT NULL DEFAULT '',
                        user_id VARCHAR(64) NOT NULL DEFAULT '',
                        username VARCHAR(128) NOT NULL DEFAULT '',
                        agent_name VARCHAR(128) NOT NULL DEFAULT '',
                        success TINYINT(1) NOT NULL DEFAULT 0,
                        latency_ms INT NOT NULL DEFAULT 0,
                        prompt_chars INT NOT NULL DEFAULT 0,
                        response_chars INT NOT NULL DEFAULT 0,
                        prompt_tokens INT NOT NULL DEFAULT 0,
                        completion_tokens INT NOT NULL DEFAULT 0,
                        total_tokens INT NOT NULL DEFAULT 0,
                        error_code VARCHAR(64) NOT NULL DEFAULT '',
                        sensitive_input TINYINT(1) NOT NULL DEFAULT 0,
                        sensitive_output TINYINT(1) NOT NULL DEFAULT 0,
                        sensitive_types_json JSON NULL,
                        payload_json LONGTEXT NULL,
                        INDEX idx_model_usage_created_at (created_at),
                        INDEX idx_model_usage_model (model_id),
                        INDEX idx_model_usage_user (username),
                        INDEX idx_model_usage_trace (trace_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
            conn.commit()
        finally:
            conn.close()

    def _load_json(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not AUDIT_JSON.exists():
            return
        try:
            data = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
            if isinstance(data, list):
                self._memory = [x for x in data if isinstance(x, dict)][-MAX_RECORDS:]
        except Exception as e:
            logger.warning("model_usage_audit_json_load_failed", error=str(e))

    def _save_json(self) -> None:
        AUDIT_JSON.parent.mkdir(parents=True, exist_ok=True)
        try:
            AUDIT_JSON.write_text(
                json.dumps(self._memory[-MAX_RECORDS:], ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning("model_usage_audit_json_save_failed", error=str(e))

    def add(self, record: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        item = dict(record or {})
        item["created_at"] = str(item.get("created_at") or now.isoformat())
        item["model_id"] = str(item.get("model_id") or "")
        item["model_name"] = str(item.get("model_name") or "")
        item["provider"] = str(item.get("provider") or "")
        item["base_url"] = str(item.get("base_url") or "")
        item["session_id"] = str(item.get("session_id") or "")
        item["trace_id"] = str(item.get("trace_id") or "")
        item["channel"] = str(item.get("channel") or "")
        item["user_id"] = str(item.get("user_id") or "")
        item["username"] = str(item.get("username") or "")
        item["agent_name"] = str(item.get("agent_name") or "")
        item["success"] = bool(item.get("success"))
        item["latency_ms"] = int(item.get("latency_ms") or 0)
        item["prompt_chars"] = int(item.get("prompt_chars") or 0)
        item["response_chars"] = int(item.get("response_chars") or 0)
        item["prompt_tokens"] = int(item.get("prompt_tokens") or 0)
        item["completion_tokens"] = int(item.get("completion_tokens") or 0)
        item["total_tokens"] = int(item.get("total_tokens") or 0)
        item["error_code"] = str(item.get("error_code") or "")
        item["sensitive_input"] = bool(item.get("sensitive_input"))
        item["sensitive_output"] = bool(item.get("sensitive_output"))
        types = item.get("sensitive_types")
        if not isinstance(types, list):
            types = []
        item["sensitive_types"] = [str(x) for x in types if str(x).strip()]

        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        INSERT INTO {AUDIT_TABLE} (
                            created_at, model_id, model_name, provider, base_url, session_id, trace_id, channel,
                            user_id, username, agent_name, success, latency_ms, prompt_chars, response_chars,
                            prompt_tokens, completion_tokens, total_tokens, error_code,
                            sensitive_input, sensitive_output, sensitive_types_json, payload_json
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s, %s
                        )
                        """,
                        (
                            now,
                            item["model_id"],
                            item["model_name"],
                            item["provider"],
                            item["base_url"],
                            item["session_id"],
                            item["trace_id"],
                            item["channel"],
                            item["user_id"],
                            item["username"],
                            item["agent_name"],
                            1 if item["success"] else 0,
                            item["latency_ms"],
                            item["prompt_chars"],
                            item["response_chars"],
                            item["prompt_tokens"],
                            item["completion_tokens"],
                            item["total_tokens"],
                            item["error_code"],
                            1 if item["sensitive_input"] else 0,
                            1 if item["sensitive_output"] else 0,
                            json.dumps(item["sensitive_types"], ensure_ascii=False),
                            json.dumps(item, ensure_ascii=False, default=str),
                        ),
                    )
                conn.commit()
                conn.close()
            except Exception as e:
                logger.warning("model_usage_audit_mysql_insert_failed_fallback_json", error=str(e))

        self._load_json()
        self._memory.append(item)
        if len(self._memory) > MAX_RECORDS:
            self._memory = self._memory[-MAX_RECORDS:]
        self._save_json()

    def list(
        self,
        *,
        limit: int = 100,
        model_id: str = "",
        username: str = "",
        trace_id: str = "",
        session_id: str = "",
        sensitive_only: bool = False,
        success: str = "",
    ) -> list[dict[str, Any]]:
        n = max(1, min(int(limit or 100), 1000))
        success_norm = str(success or "").strip().lower()

        if self._pool:
            try:
                conn = self._pool.connection()
                where = ["1=1"]
                args: list[Any] = []
                if model_id:
                    where.append("model_id=%s")
                    args.append(model_id)
                if username:
                    where.append("username=%s")
                    args.append(username)
                if trace_id:
                    where.append("trace_id=%s")
                    args.append(trace_id)
                if session_id:
                    where.append("session_id=%s")
                    args.append(session_id)
                if sensitive_only:
                    where.append("(sensitive_input=1 OR sensitive_output=1)")
                if success_norm in {"true", "1", "yes"}:
                    where.append("success=1")
                elif success_norm in {"false", "0", "no"}:
                    where.append("success=0")
                args.append(n)
                sql = f"""
                    SELECT payload_json
                    FROM {AUDIT_TABLE}
                    WHERE {' AND '.join(where)}
                    ORDER BY id DESC
                    LIMIT %s
                """
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(args))
                    rows = cur.fetchall() or []
                conn.close()
                items: list[dict[str, Any]] = []
                for row in rows:
                    try:
                        payload = json.loads(row.get("payload_json") or "{}")
                    except Exception:
                        payload = {}
                    if isinstance(payload, dict):
                        items.append(payload)
                if items:
                    return items
            except Exception as e:
                logger.warning("model_usage_audit_mysql_list_failed_fallback_json", error=str(e))

        self._load_json()
        rows = list(self._memory)
        if model_id:
            rows = [x for x in rows if str(x.get("model_id") or "") == model_id]
        if username:
            rows = [x for x in rows if str(x.get("username") or "") == username]
        if trace_id:
            rows = [x for x in rows if str(x.get("trace_id") or "") == trace_id]
        if session_id:
            rows = [x for x in rows if str(x.get("session_id") or "") == session_id]
        if sensitive_only:
            rows = [x for x in rows if bool(x.get("sensitive_input")) or bool(x.get("sensitive_output"))]
        if success_norm in {"true", "1", "yes"}:
            rows = [x for x in rows if bool(x.get("success"))]
        elif success_norm in {"false", "0", "no"}:
            rows = [x for x in rows if not bool(x.get("success"))]
        rows.reverse()
        return rows[:n]

    def summary(self, *, hours: int = 24, model_id: str = "") -> dict[str, Any]:
        window = max(1, min(int(hours or 24), 24 * 30))
        rows = self.list(limit=5000, model_id=model_id)
        start = datetime.now(timezone.utc) - timedelta(hours=window)
        in_window: list[dict[str, Any]] = []
        for r in rows:
            try:
                ts = datetime.fromisoformat(str(r.get("created_at") or ""))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= start:
                    in_window.append(r)
            except Exception:
                continue
        total = len(in_window)
        total_tokens = sum(int(x.get("total_tokens") or 0) for x in in_window)
        success_count = sum(1 for x in in_window if bool(x.get("success")))
        sensitive_count = sum(1 for x in in_window if bool(x.get("sensitive_input")) or bool(x.get("sensitive_output")))
        by_model: dict[str, int] = {}
        for r in in_window:
            mid = str(r.get("model_id") or "unknown")
            by_model[mid] = by_model.get(mid, 0) + 1
        top_models = sorted(({"model_id": k, "calls": v} for k, v in by_model.items()), key=lambda x: x["calls"], reverse=True)[:8]
        return {
            "window_hours": window,
            "total_calls": total,
            "success_rate": round(success_count / total, 4) if total else 0.0,
            "sensitive_hit_rate": round(sensitive_count / total, 4) if total else 0.0,
            "total_tokens": total_tokens,
            "top_models": top_models,
        }


model_usage_audit_store = ModelUsageAuditStore()


def init_model_usage_audit_store(pool: Any | None) -> None:
    model_usage_audit_store.init(pool)
