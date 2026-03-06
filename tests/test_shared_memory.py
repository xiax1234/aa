"""SharedMemory and MemoryManager tests."""

import pytest

from marsagent.core.memory import MemoryManager, SharedMemory


class TestSharedMemory:
    def setup_method(self):
        self.mem = SharedMemory()

    @pytest.mark.asyncio
    async def test_put_and_get(self):
        await self.mem.put("task1", "key1", {"data": [1, 2, 3]})
        result = await self.mem.get("task1", "key1")
        assert result == {"data": [1, 2, 3]}

    @pytest.mark.asyncio
    async def test_get_nonexistent(self):
        result = await self.mem.get("missing_task", "missing_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_task_isolation(self):
        await self.mem.put("task1", "key", "value1")
        await self.mem.put("task2", "key", "value2")
        assert await self.mem.get("task1", "key") == "value1"
        assert await self.mem.get("task2", "key") == "value2"

    @pytest.mark.asyncio
    async def test_get_all(self):
        await self.mem.put("task1", "a", 10)
        await self.mem.put("task1", "b", 20)
        all_data = await self.mem.get_all("task1")
        assert all_data["a"] == 10
        assert all_data["b"] == 20

    @pytest.mark.asyncio
    async def test_delete(self):
        await self.mem.put("task1", "key1", "val")
        await self.mem.delete("task1", "key1")
        assert await self.mem.get("task1", "key1") is None

    @pytest.mark.asyncio
    async def test_clear_task(self):
        await self.mem.put("task1", "a", 1)
        await self.mem.put("task1", "b", 2)
        await self.mem.clear_task("task1")
        assert await self.mem.get("task1", "a") is None
        assert await self.mem.get("task1", "b") is None

    @pytest.mark.asyncio
    async def test_overwrite(self):
        await self.mem.put("task1", "key", "old")
        await self.mem.put("task1", "key", "new")
        assert await self.mem.get("task1", "key") == "new"

    @pytest.mark.asyncio
    async def test_serialization_dict(self):
        data = {"nested": {"list": [1, 2, 3]}, "string": "hello"}
        serialized = SharedMemory._serialize(data)
        deserialized = SharedMemory._deserialize(serialized)
        assert deserialized == data

    @pytest.mark.asyncio
    async def test_serialization_string(self):
        data = "simple string"
        serialized = SharedMemory._serialize(data)
        deserialized = SharedMemory._deserialize(serialized)
        assert deserialized == data

    @pytest.mark.asyncio
    async def test_serialization_number(self):
        serialized = SharedMemory._serialize(42)
        deserialized = SharedMemory._deserialize(serialized)
        assert deserialized == 42


class TestSharedMemoryDataFrame:
    @pytest.mark.asyncio
    async def test_dataframe_serialization(self):
        try:
            import pandas as pd
        except ImportError:
            pytest.skip("pandas not installed")

        df = pd.DataFrame({"name": ["Alice", "Bob"], "age": [30, 25]})
        serialized = SharedMemory._serialize(df)
        deserialized = SharedMemory._deserialize(serialized)
        assert isinstance(deserialized, pd.DataFrame)
        assert list(deserialized.columns) == ["name", "age"]
        assert len(deserialized) == 2


class TestMemoryManagerIntegration:
    """Test that MemoryManager properly delegates to SharedMemory."""

    def setup_method(self):
        self.mm = MemoryManager()

    @pytest.mark.asyncio
    async def test_set_and_get_shared(self):
        await self.mm.set_shared("t1", "k1", {"x": 1})
        result = await self.mm.get_shared("t1", "k1")
        assert result == {"x": 1}

    @pytest.mark.asyncio
    async def test_clear_shared(self):
        await self.mm.set_shared("t2", "a", 1)
        await self.mm.clear_shared("t2")
        assert await self.mm.get_shared("t2", "a") is None

    @pytest.mark.asyncio
    async def test_get_all_shared(self):
        await self.mm.set_shared("t3", "x", 10)
        await self.mm.set_shared("t3", "y", 20)
        all_data = await self.mm.get_all_shared("t3")
        assert all_data["x"] == 10
        assert all_data["y"] == 20
