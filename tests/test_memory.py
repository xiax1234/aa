"""记忆系统测试。"""

import pytest

from marsagent.core.memory import MemoryManager
from marsagent.config.settings import settings


class TestMemoryManager:
    def setup_method(self):
        self.memory = MemoryManager()

    @pytest.mark.asyncio
    async def test_session_memory(self):
        await self.memory.clear_session("s1")
        await self.memory.add_message("s1", "user", "hello")
        await self.memory.add_message("s1", "assistant", "hi there")

        messages = await self.memory.get_messages("s1")
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[1]["content"] == "hi there"

    @pytest.mark.asyncio
    async def test_session_memory_limit(self):
        await self.memory.clear_session("s2")
        for i in range(20):
            await self.memory.add_message("s2", "user", f"msg {i}")

        messages = await self.memory.get_messages("s2", limit=5)
        assert len(messages) == 5
        assert messages[0]["content"] == "msg 15"

    @pytest.mark.asyncio
    async def test_clear_session(self):
        await self.memory.add_message("s3", "user", "hello")
        await self.memory.clear_session("s3")
        messages = await self.memory.get_messages("s3")
        assert len(messages) == 0

    @pytest.mark.asyncio
    async def test_shared_memory(self):
        await self.memory.set_shared("task1", "result", {"data": [1, 2, 3]})
        result = await self.memory.get_shared("task1", "result")
        assert result == {"data": [1, 2, 3]}

    @pytest.mark.asyncio
    async def test_shared_memory_isolation(self):
        await self.memory.set_shared("task1", "key1", "value1")
        await self.memory.set_shared("task2", "key1", "value2")

        assert await self.memory.get_shared("task1", "key1") == "value1"
        assert await self.memory.get_shared("task2", "key1") == "value2"

    @pytest.mark.asyncio
    async def test_clear_shared(self):
        await self.memory.set_shared("task3", "a", 1)
        await self.memory.set_shared("task3", "b", 2)
        await self.memory.clear_shared("task3")

        assert await self.memory.get_shared("task3", "a") is None
        assert await self.memory.get_shared("task3", "b") is None

    @pytest.mark.asyncio
    async def test_get_all_shared(self):
        await self.memory.set_shared("task4", "x", 10)
        await self.memory.set_shared("task4", "y", 20)

        all_data = await self.memory.get_all_shared("task4")
        assert all_data["x"] == 10
        assert all_data["y"] == 20

    @pytest.mark.asyncio
    async def test_user_preference(self):
        await self.memory.set_user_preference("user1", "theme", "dark")
        pref = await self.memory.get_user_preference("user1", "theme")
        assert pref == "dark"

        default = await self.memory.get_user_preference("user1", "nonexistent", "default_val")
        assert default == "default_val"

    @pytest.mark.asyncio
    async def test_session_auto_compaction_enabled(self):
        sid = "compact_enabled_case"
        await self.memory.clear_session(sid)

        bak = {
            "auto_compact_enabled": settings.memory.auto_compact_enabled,
            "compact_trigger_messages": settings.memory.compact_trigger_messages,
            "compact_keep_recent_messages": settings.memory.compact_keep_recent_messages,
            "compact_min_messages_to_summarize": settings.memory.compact_min_messages_to_summarize,
            "compact_marker_text": settings.memory.compact_marker_text,
        }
        try:
            settings.memory.auto_compact_enabled = True
            settings.memory.compact_trigger_messages = 6
            settings.memory.compact_keep_recent_messages = 3
            settings.memory.compact_min_messages_to_summarize = 2
            settings.memory.compact_marker_text = "Automatically compacted context"

            for i in range(8):
                role = "user" if i % 2 == 0 else "assistant"
                await self.memory.add_message(sid, role, f"message {i}")

            messages = await self.memory.get_messages(sid, limit=50)
            assert len(messages) <= 5
            assert any("Automatically compacted context" in str(m.get("content") or "") for m in messages)
        finally:
            settings.memory.auto_compact_enabled = bak["auto_compact_enabled"]
            settings.memory.compact_trigger_messages = bak["compact_trigger_messages"]
            settings.memory.compact_keep_recent_messages = bak["compact_keep_recent_messages"]
            settings.memory.compact_min_messages_to_summarize = bak["compact_min_messages_to_summarize"]
            settings.memory.compact_marker_text = bak["compact_marker_text"]
            await self.memory.clear_session(sid)

    @pytest.mark.asyncio
    async def test_session_auto_compaction_disabled(self):
        sid = "compact_disabled_case"
        await self.memory.clear_session(sid)

        bak = settings.memory.auto_compact_enabled
        try:
            settings.memory.auto_compact_enabled = False
            for i in range(8):
                await self.memory.add_message(sid, "user", f"raw {i}")
            messages = await self.memory.get_messages(sid, limit=50)
            assert len(messages) == 8
        finally:
            settings.memory.auto_compact_enabled = bak
            await self.memory.clear_session(sid)
