"""对话反馈持久化存储：MySQL 优先，失败回退 JSON。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

FEEDBACK_TABLE = "marsagent_chat_feedback"
# 固定到项目根目录，避免因启动目录不同而读写到错误文件
FEEDBACK_JSON = Path(__file__).resolve().parents[2] / "feedback_records.json"


class FeedbackStore:
    def __init__(self) -> None:
        self._pool: Any | None = None
        self._memory: dict[str, dict[str, Any]] = {}

    def init(self, pool: Any | None) -> None:
        self._pool = pool
        if pool:
            self._ensure_table()
        self._load_json()

    # ── DDL ──

    def _ensure_table(self) -> None:
        if not self._pool:
            return
        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {FEEDBACK_TABLE} (
                        id VARCHAR(64) PRIMARY KEY,
                        session_id VARCHAR(128) NOT NULL DEFAULT '',
                        trace_id VARCHAR(64) NOT NULL DEFAULT '',
                        message_index INT NOT NULL DEFAULT -1,
                        rating TINYINT NOT NULL DEFAULT 0,
                        comment TEXT NULL,
                        username VARCHAR(64) NOT NULL DEFAULT '',
                        created_at DATETIME NOT NULL,
                        doc_updated TINYINT(1) NOT NULL DEFAULT 0,
                        INDEX idx_fb_session (session_id),
                        INDEX idx_fb_trace (trace_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                try:
                    cur.execute(f"ALTER TABLE {FEEDBACK_TABLE} ADD COLUMN doc_updated TINYINT(1) NOT NULL DEFAULT 0")
                except Exception:
                    pass
            conn.commit()
        finally:
            conn.close()

    # ── JSON fallback ──

    def _load_json(self) -> None:
        if not FEEDBACK_JSON.exists():
            return
        try:
            data = json.loads(FEEDBACK_JSON.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._memory = data
                for rec in self._memory.values():
                    if isinstance(rec, dict) and "doc_updated" not in rec:
                        rec["doc_updated"] = False
        except Exception as e:
            logger.warning("feedback_store_json_load_failed", error=str(e))

    def _save_json(self) -> None:
        try:
            FEEDBACK_JSON.write_text(
                json.dumps(self._memory, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            logger.warning("feedback_store_json_save_failed", error=str(e))

    # ── CRUD ──

    def save(self, record: dict[str, Any]) -> dict[str, Any]:
        """保存一条反馈，返回完整记录。"""
        record = dict(record)
        session_id = str(record.get("session_id") or "")
        trace_id = str(record.get("trace_id") or "")
        message_index = int(record.get("message_index", -1))
        username = str(record.get("username") or "")
        fb_id = str(record.get("id") or self._find_existing_id(session_id, trace_id, message_index, username) or uuid.uuid4().hex[:16])
        record["id"] = fb_id
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        record.setdefault("created_at", now.isoformat())
        record.setdefault("doc_updated", False)

        rating = int(record.get("rating", 0))
        comment = str(record.get("comment") or "")
        doc_updated = 1 if record.get("doc_updated") else 0

        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        INSERT INTO {FEEDBACK_TABLE}
                            (id, session_id, trace_id, message_index, rating, comment, username, created_at, doc_updated)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            rating=VALUES(rating),
                            comment=VALUES(comment)
                        """,
                        (fb_id, session_id, trace_id, message_index, rating, comment, username, now, doc_updated),
                    )
                conn.commit()
                conn.close()
            except Exception as e:
                logger.warning("feedback_store_save_mysql_failed", error=str(e))

        if "doc_updated" not in record:
            record["doc_updated"] = bool(doc_updated)
        self._memory[fb_id] = record
        self._save_json()
        return record

    def _find_existing_id(self, session_id: str, trace_id: str, message_index: int, username: str) -> str:
        """按会话+消息定位已存在反馈，支持重复提交时覆盖。"""
        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    if trace_id:
                        cur.execute(
                            f"SELECT id FROM {FEEDBACK_TABLE} WHERE session_id=%s AND trace_id=%s AND username=%s ORDER BY created_at DESC LIMIT 1",
                            (session_id, trace_id, username),
                        )
                    else:
                        cur.execute(
                            f"SELECT id FROM {FEEDBACK_TABLE} WHERE session_id=%s AND message_index=%s AND username=%s ORDER BY created_at DESC LIMIT 1",
                            (session_id, message_index, username),
                        )
                    row = cur.fetchone()
                conn.close()
                if row:
                    if isinstance(row, dict):
                        return str(row.get("id") or "")
                    if isinstance(row, (list, tuple)) and row:
                        return str(row[0] or "")
            except Exception:
                pass

        for rec in self._memory.values():
            if str(rec.get("session_id") or "") != session_id:
                continue
            if str(rec.get("username") or "") != username:
                continue
            if trace_id:
                if str(rec.get("trace_id") or "") == trace_id:
                    return str(rec.get("id") or "")
            elif int(rec.get("message_index", -1)) == message_index:
                return str(rec.get("id") or "")
        return ""

    def list_by_session(self, session_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """按 session_id 查询反馈列表。"""
        limit = max(1, min(int(limit or 100), 500))
        session_id = (session_id or "").strip()

        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"SELECT id, session_id, trace_id, message_index, rating, comment, username, created_at, doc_updated "
                        f"FROM {FEEDBACK_TABLE} WHERE session_id=%s ORDER BY created_at DESC LIMIT %s",
                        (session_id, limit),
                    )
                    rows = cur.fetchall() or []
                conn.close()
                if rows:
                    return [dict(r) for r in rows]
            except Exception as e:
                logger.warning("feedback_store_list_mysql_failed", error=str(e))

        # fallback: memory
        items = [v for v in self._memory.values() if str(v.get("session_id") or "") == session_id]
        for it in items:
            it.setdefault("doc_updated", False)
        items.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        return items[:limit]

    def stats(self) -> dict[str, Any]:
        """全局反馈统计。"""
        total = 0
        positive = 0
        negative = 0

        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"SELECT rating, COUNT(*) as cnt FROM {FEEDBACK_TABLE} GROUP BY rating"
                    )
                    rows = cur.fetchall() or []
                conn.close()
                for r in rows:
                    cnt = int(r.get("cnt", 0) if isinstance(r, dict) else r[1])
                    rat = int(r.get("rating", 0) if isinstance(r, dict) else r[0])
                    total += cnt
                    if rat > 0:
                        positive += cnt
                    elif rat < 0:
                        negative += cnt
                if total > 0:
                    return {"total": total, "positive": positive, "negative": negative}
            except Exception as e:
                logger.warning("feedback_store_stats_mysql_failed", error=str(e))

        # fallback: memory
        for v in self._memory.values():
            total += 1
            r = int(v.get("rating", 0))
            if r > 0:
                positive += 1
            elif r < 0:
                negative += 1
        return {"total": total, "positive": positive, "negative": negative}

    def list_feedback(self, rating: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """全局反馈列表，可选按评分过滤。"""
        limit = max(1, min(int(limit or 100), 500))

        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    if rating is None:
                        cur.execute(
                            f"SELECT id, session_id, trace_id, message_index, rating, comment, username, created_at, doc_updated "
                            f"FROM {FEEDBACK_TABLE} ORDER BY created_at DESC LIMIT %s",
                            (limit,),
                        )
                    else:
                        cur.execute(
                            f"SELECT id, session_id, trace_id, message_index, rating, comment, username, created_at, doc_updated "
                            f"FROM {FEEDBACK_TABLE} WHERE rating=%s ORDER BY created_at DESC LIMIT %s",
                            (rating, limit),
                        )
                    rows = cur.fetchall() or []
                conn.close()
                if rows:
                    return [dict(r) for r in rows]
            except Exception as e:
                logger.warning("feedback_store_list_feedback_mysql_failed", error=str(e))

        items = list(self._memory.values())
        if rating is not None:
            items = [x for x in items if int(x.get("rating", 0)) == rating]
        for it in items:
            it.setdefault("doc_updated", False)
        items.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        return items[:limit]

    def set_doc_updated(self, feedback_id: str, value: bool) -> bool:
        """将某条反馈标记为已更新文档/未更新文档。返回是否成功。"""
        feedback_id = (feedback_id or "").strip()
        if not feedback_id:
            return False
        val = 1 if value else 0
        if self._pool:
            try:
                conn = self._pool.connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"UPDATE {FEEDBACK_TABLE} SET doc_updated=%s WHERE id=%s",
                        (val, feedback_id),
                    )
                    ok = cur.rowcount > 0
                conn.commit()
                conn.close()
                if ok and feedback_id in self._memory:
                    self._memory[feedback_id]["doc_updated"] = value
                    self._save_json()
                return bool(ok)
            except Exception as e:
                logger.warning("feedback_store_set_doc_updated_mysql_failed", error=str(e))
                return False
        if feedback_id in self._memory:
            self._memory[feedback_id]["doc_updated"] = value
            self._save_json()
            return True
        return False


feedback_store = FeedbackStore()


def init_feedback_store(pool: Any | None) -> None:
    feedback_store.init(pool)
