"""记忆管理系统：短期记忆（对话上下文）+ 共享记忆（智能体间数据传递）。

会话记忆持久化到 MySQL，重启不丢数据，支持审计。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


from marsagent.config.settings import settings
from marsagent.core.session_store import init_session_store, session_store  # noqa: F401
from marsagent.models.agent_messages import AgentMessage
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 大对象阈值（超过此大小的数据通过文件系统传递）
_LARGE_DATA_THRESHOLD = 512 * 1024  # 512KB
_SHARED_DATA_DIR = Path("config_data/shared_data")


class SharedMemory:
    """智能体间共享数据的专用存储。

    支持：
    - put(task_id, key, data) — 写入中间结果
    - get(task_id, key) — 读取其他 Agent 的结果
    - TTL 自动清理
    - 大数据通过文件系统 + 引用传递
    - 可选 Redis 后端
    """

    def __init__(self) -> None:
        self._store: dict[str, dict[str, Any]] = {}  # full_key -> {value, expires_at}
        self._redis = None

    def set_redis(self, redis_client: Any) -> None:
        """设置 Redis 后端。"""
        self._redis = redis_client

    async def put(
        self,
        task_id: str,
        key: str,
        data: Any,
        ttl: int = 3600,
    ) -> None:
        """写入共享数据。

        Args:
            task_id: 任务 ID（数据隔离维度）
            key: 数据键名
            data: 任意数据（dict, list, DataFrame 等）
            ttl: 过期时间（秒），默认 1 小时
        """
        full_key = f"{task_id}:{key}"
        serialized = self._serialize(data)

        # 大数据走文件系统
        if len(serialized) > _LARGE_DATA_THRESHOLD:
            file_path = self._write_to_file(full_key, serialized)
            value_to_store = {"__file_ref": str(file_path)}
            serialized = json.dumps(value_to_store, ensure_ascii=False)
            logger.info("shared_memory_large_data_to_file", key=full_key, size=len(serialized))

        if self._redis:
            await self._redis.set(
                f"shared:{full_key}",
                serialized,
                ex=ttl,
            )
        else:
            self._store[full_key] = {
                "value": serialized,
                "expires_at": time.time() + ttl,
            }

        logger.debug("shared_memory_put", task_id=task_id, key=key)

    async def put_message(self, task_id: str, key: str, message: AgentMessage, ttl: int = 3600) -> None:
        """写入类型化消息。"""
        await self.put(task_id, key, {"__agent_message__": message.model_dump(mode="json")}, ttl=ttl)

    async def get(self, task_id: str, key: str) -> Any:
        """读取共享数据。"""
        full_key = f"{task_id}:{key}"

        if self._redis:
            raw = await self._redis.get(f"shared:{full_key}")
            if raw is None:
                return None
        else:
            self._cleanup_expired()
            entry = self._store.get(full_key)
            if entry is None:
                return None
            raw = entry["value"]

        data = self._deserialize(raw)

        # 处理文件引用
        if isinstance(data, dict) and "__file_ref" in data:
            return self._read_from_file(data["__file_ref"])

        return data

    async def get_message(self, task_id: str, key: str) -> AgentMessage | None:
        """读取类型化消息。"""
        data = await self.get(task_id, key)
        if not isinstance(data, dict):
            return None
        payload = data.get("__agent_message__")
        if not isinstance(payload, dict):
            return None
        try:
            return AgentMessage.model_validate(payload)
        except Exception:
            return None

    async def get_all(self, task_id: str) -> dict[str, Any]:
        """获取指定任务的所有共享数据。"""
        prefix = f"{task_id}:"
        result = {}

        if self._redis:
            keys = []
            async for k in self._redis.scan_iter(f"shared:{prefix}*"):
                keys.append(k)
            for k in keys:
                raw = await self._redis.get(k)
                short_key = k.replace(f"shared:{prefix}", "")
                if raw:
                    data = self._deserialize(raw)
                    if isinstance(data, dict) and "__file_ref" in data:
                        data = self._read_from_file(data["__file_ref"])
                    result[short_key] = data
        else:
            self._cleanup_expired()
            for k, entry in self._store.items():
                if k.startswith(prefix):
                    short_key = k[len(prefix):]
                    data = self._deserialize(entry["value"])
                    if isinstance(data, dict) and "__file_ref" in data:
                        data = self._read_from_file(data["__file_ref"])
                    result[short_key] = data

        return result

    async def delete(self, task_id: str, key: str) -> None:
        """删除共享数据。"""
        full_key = f"{task_id}:{key}"
        if self._redis:
            await self._redis.delete(f"shared:{full_key}")
        else:
            entry = self._store.pop(full_key, None)
            if entry:
                data = self._deserialize(entry["value"])
                if isinstance(data, dict) and "__file_ref" in data:
                    self._delete_file(data["__file_ref"])

    async def clear_task(self, task_id: str) -> None:
        """清除指定任务的所有共享数据。"""
        prefix = f"{task_id}:"
        if self._redis:
            async for k in self._redis.scan_iter(f"shared:{prefix}*"):
                await self._redis.delete(k)
        else:
            keys_to_remove = [k for k in self._store if k.startswith(prefix)]
            for k in keys_to_remove:
                entry = self._store.pop(k)
                data = self._deserialize(entry["value"])
                if isinstance(data, dict) and "__file_ref" in data:
                    self._delete_file(data["__file_ref"])

    def _cleanup_expired(self) -> None:
        """清理过期条目（内存模式）。"""
        now = time.time()
        expired_keys = [k for k, v in self._store.items() if v["expires_at"] < now]
        for k in expired_keys:
            entry = self._store.pop(k)
            data = self._deserialize(entry["value"])
            if isinstance(data, dict) and "__file_ref" in data:
                self._delete_file(data["__file_ref"])

    @staticmethod
    def _serialize(data: Any) -> str:
        """序列化数据。支持 DataFrame 等特殊类型。"""
        try:
            import pandas as pd
            if isinstance(data, pd.DataFrame):
                return json.dumps({
                    "__type": "dataframe",
                    "columns": data.columns.tolist(),
                    "data": data.to_dict(orient="records"),
                    "shape": list(data.shape),
                }, ensure_ascii=False, default=str)
        except ImportError:
            pass

        return json.dumps(data, ensure_ascii=False, default=str)

    @staticmethod
    def _deserialize(raw: str) -> Any:
        """反序列化数据。"""
        data = json.loads(raw)

        # 还原 DataFrame
        if isinstance(data, dict) and data.get("__type") == "dataframe":
            try:
                import pandas as pd
                return pd.DataFrame(data["data"], columns=data["columns"])
            except ImportError:
                return data

        return data

    @staticmethod
    def _write_to_file(key: str, content: str) -> Path:
        """将大数据写入文件系统。"""
        _SHARED_DATA_DIR.mkdir(parents=True, exist_ok=True)
        safe_name = key.replace(":", "_").replace("/", "_")
        file_path = _SHARED_DATA_DIR / f"{safe_name}.json"
        file_path.write_text(content, encoding="utf-8")
        return file_path

    @staticmethod
    def _read_from_file(file_path: str) -> Any:
        """从文件系统读取数据。"""
        p = Path(file_path)
        if not p.exists():
            logger.warning("shared_memory_file_not_found", path=file_path)
            return None
        raw = p.read_text(encoding="utf-8")
        return json.loads(raw)

    @staticmethod
    def _delete_file(file_path: str) -> None:
        """删除文件系统中的数据文件。"""
        p = Path(file_path)
        if p.exists():
            p.unlink()


# ============================================================
# MySQL 会话存储
# ============================================================




class MemoryManager:
    """记忆管理器。

    支持三种记忆：
    1. 短期记忆（Session Memory）：基于 MySQL 持久化的对话上下文
    2. 共享记忆（Shared Memory）：智能体间的中间结果传递
    3. 长期记忆（Long-term Memory）：用户偏好

    会话记忆持久化到 MySQL，重启不丢数据。
    """

    def __init__(self) -> None:
        # 共享记忆
        self.shared = SharedMemory()
        # 长期记忆：user_id -> preferences
        self._long_term_memory: dict[str, dict[str, Any]] = {}
        # 旧接口兼容
        self._shared_memory: dict[str, Any] = {}

        self._redis = None

    async def init_redis(self, redis_url: str) -> None:
        """初始化 Redis 后端（可选，用于共享记忆加速）。"""
        try:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(redis_url, decode_responses=True)
            await self._redis.ping()
            self.shared.set_redis(self._redis)
            logger.info("memory_redis_connected", url=redis_url)
        except Exception as e:
            logger.warning("memory_redis_failed_using_local", error=str(e))
            self._redis = None

    # ============ 短期记忆（对话上下文 → MySQL）============

    async def add_message(self, session_id: str, role: str, content: str, **metadata: Any) -> None:
        """添加对话消息到会话记忆（持久化到 MySQL）。"""
        session_store.add_message(session_id, role, content, **metadata)

    async def get_messages(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """获取会话的对话历史。"""
        return session_store.get_messages(session_id, limit)

    async def clear_session(self, session_id: str) -> None:
        """清除会话记忆（删除会话和所有消息）。"""
        session_store.clear_session(session_id)

    async def list_sessions(
        self,
        limit: int = 50,
        keyword: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """列出会话，按最近更新排序；支持按关键词（标题）和时间范围筛选。"""
        return session_store.list_sessions(
            limit=limit,
            keyword=keyword,
            start_date=start_date,
            end_date=end_date,
        )

    async def update_session_title(self, session_id: str, title: str) -> None:
        """手动更新会话标题。"""
        session_store.update_session_title(session_id, title)

    # ============ 共享记忆（兼容旧接口）============

    async def set_shared(self, task_id: str, key: str, value: Any) -> None:
        """写入共享记忆（兼容旧接口，推荐使用 self.shared.put）。"""
        await self.shared.put(task_id, key, value)

    async def get_shared(self, task_id: str, key: str) -> Any:
        """读取共享记忆（兼容旧接口，推荐使用 self.shared.get）。"""
        return await self.shared.get(task_id, key)

    async def set_shared_message(self, task_id: str, key: str, message: AgentMessage, ttl: int = 3600) -> None:
        await self.shared.put_message(task_id, key, message, ttl=ttl)

    async def get_shared_message(self, task_id: str, key: str) -> AgentMessage | None:
        return await self.shared.get_message(task_id, key)

    async def get_all_shared(self, task_id: str) -> dict[str, Any]:
        """获取指定任务的所有共享记忆。"""
        return await self.shared.get_all(task_id)

    async def clear_shared(self, task_id: str) -> None:
        """清除指定任务的所有共享记忆。"""
        await self.shared.clear_task(task_id)

    # ============ 长期记忆（用户偏好）============

    async def set_user_preference(self, user_id: str, key: str, value: Any) -> None:
        """保存用户偏好。"""
        if user_id not in self._long_term_memory:
            self._long_term_memory[user_id] = {}
        self._long_term_memory[user_id][key] = value

    async def get_user_preference(self, user_id: str, key: str, default: Any = None) -> Any:
        """获取用户偏好。"""
        return self._long_term_memory.get(user_id, {}).get(key, default)


# 全局单例
memory_manager = MemoryManager()
