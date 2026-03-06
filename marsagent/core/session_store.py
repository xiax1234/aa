"""会话持久化存储：基于 MySQL 的消息历史管理、会话列表、自动压缩。"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any

import pymysql
from dbutils.pooled_db import PooledDB

from marsagent.config.settings import settings
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

class SessionStore:
    """MySQL 持久化会话存储；无 MySQL 时自动退化为进程内内存存储。

    使用本地 MySQL 存储所有会话和消息，重启不丢数据。
    通过 DBUtils 连接池管理连接，线程安全。
    若未连接 MySQL，使用内存存储（重启后清空）。
    """

    def __init__(self) -> None:
        self._pool: PooledDB | None = None
        self._initialized = False
        # 无 MySQL 时的内存回退：session_id -> { title, created_at, updated_at, message_count }
        self._memory_sessions: dict[str, dict[str, Any]] = {}
        # session_id -> [ { role, content, metadata, created_at }, ... ] 时间正序
        self._memory_messages: dict[str, list[dict[str, Any]]] = {}

    def _use_memory(self) -> bool:
        """是否使用内存存储（未连接 MySQL）。"""
        return self._pool is None

    def init(self, host: str = "localhost", port: int = 3306,
             user: str = "marsagent", password: str = "marsagent2026",
             database: str = "marsagent", pool_size: int = 5,
             pool_recycle: int = 3600) -> None:
        """初始化 MySQL 连接池并创建表结构。"""
        try:
            self._pool = PooledDB(
                creator=pymysql,
                maxconnections=pool_size,
                mincached=1,
                maxcached=pool_size,
                blocking=True,
                maxusage=pool_recycle,
                host=host,
                port=port,
                user=user,
                password=password,
                database=database,
                charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor,
                autocommit=False,
            )
            self._init_tables()
            self._initialized = True
            logger.info("session_store_mysql_initialized",
                        host=host, port=port, database=database)
        except Exception as e:
            logger.error("session_store_mysql_init_failed", error=str(e))
            raise

    def _get_conn(self) -> pymysql.Connection:
        """从连接池获取连接。"""
        if not self._pool:
            raise RuntimeError("SessionStore 未初始化，请先调用 init()")
        return self._pool.connection()

    def _init_tables(self) -> None:
        """初始化数据库表结构。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS sessions (
                        session_id VARCHAR(64) PRIMARY KEY,
                        title VARCHAR(200) NOT NULL DEFAULT '新对话',
                        user_id VARCHAR(64) DEFAULT NULL,
                        created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
                        updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
                        message_count INT DEFAULT 0,
                        INDEX idx_sessions_updated (updated_at),
                        INDEX idx_sessions_user (user_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        id BIGINT AUTO_INCREMENT PRIMARY KEY,
                        session_id VARCHAR(64) NOT NULL,
                        role VARCHAR(20) NOT NULL,
                        content LONGTEXT NOT NULL,
                        metadata JSON DEFAULT NULL,
                        created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
                        INDEX idx_messages_session (session_id),
                        FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        """粗略估算 token 数（中文/英文混合场景，按 4 字符约 1 token）。"""
        return max(1, len(text or "") // 4)

    @staticmethod
    def _is_compacted_message(msg: dict[str, Any]) -> bool:
        meta = msg.get("metadata") or {}
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:
                meta = {}
        return bool(isinstance(meta, dict) and meta.get("context_compacted"))

    def _build_compaction_summary(self, to_compact: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
        """把旧消息压缩为单条系统摘要。"""
        from marsagent.utils.helpers import now_iso

        max_chars = max(800, int(settings.memory.compact_max_summary_chars or 4000))
        keep_lines = max(12, int(settings.memory.compact_summary_max_lines or 40))
        marker = settings.memory.compact_marker_text or "Automatically compacted context"

        lines: list[str] = []
        compacted_prev_count = 0
        compacted_prev_token = 0
        for item in to_compact:
            role = str(item.get("role") or "unknown")
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            if self._is_compacted_message(item):
                compacted_prev_count += 1
                compacted_prev_token += self._estimate_tokens(content)
                continue
            role_label = {"user": "U", "assistant": "A", "system": "S"}.get(role, "X")
            one = content.replace("\n", " ").strip()
            if len(one) > 180:
                one = one[:177] + "..."
            lines.append(f"{role_label}: {one}")
            if len(lines) >= keep_lines:
                break

        body = "\n".join(lines)
        if len(body) > max_chars:
            body = body[: max_chars - 3] + "..."

        header = f"[{marker}] 已自动压缩历史上下文，保留关键信息摘要："
        if compacted_prev_count > 0:
            header += f"（含 {compacted_prev_count} 段既有摘要）"
        summary = f"{header}\n{body}".strip()
        meta = {
            "context_compacted": True,
            "compacted_message_count": len(to_compact),
            "compacted_at": now_iso(),
            "compacted_prev_summary_count": compacted_prev_count,
            "compacted_prev_summary_tokens": compacted_prev_token,
            "marker": marker,
        }
        return summary, meta

    def _auto_compact_session_if_needed(self, session_id: str) -> None:
        """会话超阈值时自动压缩历史上下文，防止上下文无限膨胀。"""
        if not bool(settings.memory.auto_compact_enabled):
            return
        trigger_messages = max(4, int(settings.memory.compact_trigger_messages or 120))
        keep_recent = max(2, int(settings.memory.compact_keep_recent_messages or 36))
        min_compact = max(2, int(settings.memory.compact_min_messages_to_summarize or 20))
        trigger_tokens = max(0, int(settings.memory.compact_trigger_tokens or 0))

        if self._use_memory():
            msgs = list(self._memory_messages.get(session_id) or [])
            if len(msgs) <= trigger_messages:
                return
            total_tokens = sum(self._estimate_tokens(str(m.get("content") or "")) for m in msgs)
            if trigger_tokens > 0 and total_tokens <= trigger_tokens:
                return
            if len(msgs) - keep_recent < min_compact:
                return
            to_compact = msgs[:-keep_recent]
            tail = msgs[-keep_recent:]
            summary, meta = self._build_compaction_summary(to_compact)
            from marsagent.utils.helpers import now_iso

            compacted_msg = {
                "role": "system",
                "content": summary,
                "metadata": {**meta, "_skip_auto_compact": True},
                "created_at": now_iso(),
            }
            self._memory_messages[session_id] = [compacted_msg, *tail]
            if session_id in self._memory_sessions:
                self._memory_sessions[session_id]["message_count"] = len(self._memory_messages[session_id])
                self._memory_sessions[session_id]["updated_at"] = now_iso()
            logger.info(
                "session_context_compacted",
                session_id=session_id,
                backend="memory",
                compacted=len(to_compact),
                kept=keep_recent,
            )
            return

        # MySQL 模式
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT message_count FROM sessions WHERE session_id = %s",
                    (session_id,),
                )
                row = cursor.fetchone() or {}
                count = int(row.get("message_count") or 0)
                if count <= trigger_messages:
                    return

                cursor.execute(
                    "SELECT id, role, content, metadata, created_at FROM messages "
                    "WHERE session_id = %s ORDER BY id ASC",
                    (session_id,),
                )
                rows = cursor.fetchall() or []
                if len(rows) <= trigger_messages:
                    return
                total_tokens = sum(self._estimate_tokens(str(r.get("content") or "")) for r in rows)
                if trigger_tokens > 0 and total_tokens <= trigger_tokens:
                    return
                if len(rows) - keep_recent < min_compact:
                    return

                to_compact = rows[:-keep_recent]
                tail_first_id = int(rows[-keep_recent]["id"])
                summary, meta = self._build_compaction_summary(to_compact)
                meta["_skip_auto_compact"] = True
                meta_json = json.dumps(meta, ensure_ascii=False, default=str)
                from marsagent.utils.helpers import now_iso

                now = now_iso()
                cursor.execute(
                    "DELETE FROM messages WHERE session_id = %s AND id < %s",
                    (session_id, tail_first_id),
                )
                cursor.execute(
                    "INSERT INTO messages (session_id, role, content, metadata, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (session_id, "system", summary, meta_json, now),
                )
                cursor.execute(
                    "UPDATE sessions SET updated_at = %s, message_count = (SELECT COUNT(*) FROM messages WHERE session_id = %s) "
                    "WHERE session_id = %s",
                    (now, session_id, session_id),
                )
            conn.commit()
            logger.info(
                "session_context_compacted",
                session_id=session_id,
                backend="mysql",
                compacted=len(to_compact),
                kept=keep_recent,
            )
        except Exception as e:
            conn.rollback()
            logger.warning("session_context_compact_failed", session_id=session_id, error=str(e))
        finally:
            conn.close()

    def add_message(self, session_id: str, role: str, content: str, **metadata: Any) -> None:
        """添加消息到会话。"""
        from marsagent.utils.helpers import now_iso

        now = now_iso()
        if self._use_memory():
            if session_id not in self._memory_sessions:
                self._memory_sessions[session_id] = {
                    "session_id": session_id,
                    "title": content[:80] if role == "user" else "新对话",
                    "user_id": None,
                    "created_at": now,
                    "updated_at": now,
                    "message_count": 0,
                }
            if session_id not in self._memory_messages:
                self._memory_messages[session_id] = []
            self._memory_sessions[session_id]["updated_at"] = now
            self._memory_sessions[session_id]["message_count"] = (
                self._memory_sessions[session_id]["message_count"] + 1
            )
            if role == "user" and self._memory_sessions[session_id]["title"] == "新对话":
                self._memory_sessions[session_id]["title"] = content[:80]
            self._memory_messages[session_id].append(
                {"role": role, "content": content, "metadata": metadata, "created_at": now}
            )
            if not bool(metadata.get("_skip_auto_compact")):
                self._auto_compact_session_if_needed(session_id)
            return

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                now = now_iso()

                # 检查 session 是否存在
                cursor.execute(
                    "SELECT session_id, title, message_count FROM sessions WHERE session_id = %s",
                    (session_id,),
                )
                existing = cursor.fetchone()

                if not existing:
                    title = content[:80] if role == "user" else "新对话"
                    cursor.execute(
                        "INSERT INTO sessions (session_id, title, created_at, updated_at, message_count) "
                        "VALUES (%s, %s, %s, %s, 1)",
                        (session_id, title, now, now),
                    )
                else:
                    if role == "user" and existing["title"] == "新对话":
                        cursor.execute(
                            "UPDATE sessions SET title = %s, updated_at = %s, message_count = message_count + 1 "
                            "WHERE session_id = %s",
                            (content[:80], now, session_id),
                        )
                    else:
                        cursor.execute(
                            "UPDATE sessions SET updated_at = %s, message_count = message_count + 1 "
                            "WHERE session_id = %s",
                            (now, session_id),
                        )

                # 插入消息
                meta_json = json.dumps(metadata, ensure_ascii=False, default=str) if metadata else None
                cursor.execute(
                    "INSERT INTO messages (session_id, role, content, metadata, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (session_id, role, content, meta_json, now),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        if not bool(metadata.get("_skip_auto_compact")):
            self._auto_compact_session_if_needed(session_id)

    def get_messages(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """获取会话消息历史。"""
        if self._use_memory():
            rows = (self._memory_messages.get(session_id) or [])[-limit:]
            return [
                {"role": r["role"], "content": r["content"], **(r.get("metadata") or {})}
                for r in rows
            ]

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT role, content, metadata, created_at FROM messages "
                    "WHERE session_id = %s ORDER BY id DESC LIMIT %s",
                    (session_id, limit),
                )
                rows = cursor.fetchall()

            messages = []
            for row in reversed(rows):  # 反转回时间正序
                msg: dict[str, Any] = {"role": row["role"], "content": row["content"]}
                if row["metadata"]:
                    try:
                        extra = row["metadata"] if isinstance(row["metadata"], dict) else json.loads(row["metadata"])
                        msg.update(extra)
                    except (json.JSONDecodeError, TypeError):
                        pass
                messages.append(msg)
            return messages
        finally:
            conn.close()

    def clear_session(self, session_id: str) -> None:
        """删除会话及其所有消息。"""
        if self._use_memory():
            self._memory_sessions.pop(session_id, None)
            self._memory_messages.pop(session_id, None)
            return

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                # CASCADE 会自动删除 messages
                cursor.execute("DELETE FROM sessions WHERE session_id = %s", (session_id,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_sessions(
        self,
        limit: int = 50,
        user_id: str | None = None,
        keyword: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """列出会话，按最近更新排序；支持按关键词（标题）和时间范围筛选。"""
        if self._use_memory():
            items = list(self._memory_sessions.values())
            if user_id:
                items = [x for x in items if x.get("user_id") == user_id]
            if keyword and keyword.strip():
                kw = keyword.strip().lower()
                items = [x for x in items if (x.get("title") or "").lower().find(kw) >= 0]
            if start_date or end_date:
                items = self._filter_sessions_by_date_range(items, start_date, end_date)
            items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
            result = []
            for item in items[:limit]:
                r = dict(item)
                for k in ("created_at", "updated_at"):
                    if r.get(k) and hasattr(r[k], "isoformat"):
                        r[k] = r[k].isoformat()
                result.append(r)
            return result

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                conditions = []
                params: list[Any] = []
                if user_id:
                    conditions.append("user_id = %s")
                    params.append(user_id)
                if keyword and keyword.strip():
                    conditions.append("title LIKE %s")
                    params.append(f"%{keyword.strip()}%")
                if start_date:
                    conditions.append("updated_at >= %s")
                    params.append(f"{start_date.strip()} 00:00:00")
                if end_date:
                    conditions.append("updated_at <= %s")
                    params.append(f"{end_date.strip()} 23:59:59")
                where = (" AND " + " AND ".join(conditions)) if conditions else ""
                sql = (
                    "SELECT session_id, title, user_id, created_at, updated_at, message_count "
                    f"FROM sessions{where} ORDER BY updated_at DESC LIMIT %s"
                )
                params.append(limit)
                cursor.execute(sql, tuple(params))
                rows = cursor.fetchall()
            result = []
            for row in rows:
                item = dict(row)
                for k in ("created_at", "updated_at"):
                    if item.get(k) and hasattr(item[k], "isoformat"):
                        item[k] = item[k].isoformat()
                result.append(item)
            return result
        finally:
            conn.close()

    @staticmethod
    def _filter_sessions_by_date_range(
        items: list[dict[str, Any]],
        start_date: str | None,
        end_date: str | None,
    ) -> list[dict[str, Any]]:
        """按 updated_at 在 [start_date, end_date] 内过滤会话（仅内存模式用）。"""
        def _parse_dt(v: Any) -> float:
            if v is None:
                return 0.0
            if hasattr(v, "timestamp"):
                return v.timestamp()
            if isinstance(v, str):
                try:
                    dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
                    return dt.timestamp()
                except Exception:
                    return 0.0
            return 0.0

        if not start_date and not end_date:
            return items
        out = []
        for x in items:
            t = _parse_dt(x.get("updated_at"))
            if start_date:
                try:
                    start_ts = datetime.strptime(start_date.strip()[:10], "%Y-%m-%d").timestamp()
                    if t < start_ts:
                        continue
                except Exception:
                    pass
            if end_date:
                try:
                    end_ts = datetime.strptime(end_date.strip()[:10], "%Y-%m-%d").replace(
                        hour=23, minute=59, second=59, microsecond=999999
                    ).timestamp()
                    if t > end_ts:
                        continue
                except Exception:
                    pass
            out.append(x)
        return out

    def update_session_title(self, session_id: str, title: str) -> None:
        """更新会话标题。"""
        if self._use_memory():
            if session_id in self._memory_sessions:
                self._memory_sessions[session_id]["title"] = title
            return

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE sessions SET title = %s WHERE session_id = %s",
                    (title, session_id),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def session_exists(self, session_id: str) -> bool:
        """检查会话是否存在。"""
        if self._use_memory():
            return session_id in self._memory_sessions

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1 FROM sessions WHERE session_id = %s", (session_id,))
                return cursor.fetchone() is not None
        finally:
            conn.close()

    def get_session_meta(self, session_id: str) -> dict[str, Any] | None:
        """获取会话元信息。"""
        if self._use_memory():
            item = self._memory_sessions.get(session_id)
            if not item:
                return None
            r = dict(item)
            for k in ("created_at", "updated_at"):
                if r.get(k) and hasattr(r[k], "isoformat"):
                    r[k] = r[k].isoformat()
            return r

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT session_id, title, user_id, created_at, updated_at, message_count "
                    "FROM sessions WHERE session_id = %s",
                    (session_id,),
                )
                row = cursor.fetchone()
            if row:
                item = dict(row)
                for k in ("created_at", "updated_at"):
                    if item.get(k) and hasattr(item[k], "isoformat"):
                        item[k] = item[k].isoformat()
                return item
            return None
        finally:
            conn.close()

    def get_stats(self) -> dict[str, Any]:
        """获取会话存储统计信息。"""
        if self._use_memory():
            session_count = len(self._memory_sessions)
            message_count = sum(len(msgs) for msgs in self._memory_messages.values())
            return {
                "sessions": session_count,
                "messages": message_count,
                "backend": "memory",
            }

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS cnt FROM sessions")
                session_count = cursor.fetchone()["cnt"]
                cursor.execute("SELECT COUNT(*) AS cnt FROM messages")
                message_count = cursor.fetchone()["cnt"]
            return {
                "sessions": session_count,
                "messages": message_count,
                "backend": "mysql",
            }
        finally:
            conn.close()


# 全局会话存储单例
session_store = SessionStore()


def init_session_store() -> None:
    """从配置初始化 MySQL 会话存储。在应用启动时调用。"""
    from marsagent.config.settings import settings

    cfg = settings.mysql
    session_store.init(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        database=cfg.database,
        pool_size=cfg.pool_size,
        pool_recycle=cfg.pool_recycle,
    )
