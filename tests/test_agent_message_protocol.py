from marsagent.core.memory import MemoryManager
from marsagent.models.agent_messages import AgentMessage, QueryResultPayload


def test_agent_message_model_validate():
    msg = AgentMessage(
        source_agent="db_agent",
        target_agent="sandbox_agent",
        payload_type="query_result",
        payload=QueryResultPayload(columns=["id"], rows=[{"id": 1}], row_count=1),
    )
    assert msg.source_agent == "db_agent"
    assert msg.payload_type == "query_result"


async def test_typed_shared_memory_roundtrip():
    mm = MemoryManager()
    msg = AgentMessage(
        source_agent="db_agent",
        target_agent="sandbox_agent",
        payload_type="query_result",
        payload=QueryResultPayload(columns=["name"], rows=[{"name": "mars"}], row_count=1),
    )
    await mm.set_shared_message("task-1", "step1", msg)
    loaded = await mm.get_shared_message("task-1", "step1")
    assert loaded is not None
    assert loaded.source_agent == "db_agent"
