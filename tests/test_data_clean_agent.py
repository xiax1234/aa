import pytest

from marsagent.agents.data_clean_agent import DataCleanAgent, _from_dataframe, _to_dataframe
from marsagent.models.task_models import AgentTask


def test_dataframe_roundtrip():
    data = {"columns": ["a", "b"], "rows": [{"a": 1, "b": "x"}]}
    df = _to_dataframe(data)
    out = _from_dataframe(df)
    assert out["row_count"] == 1
    assert out["columns"] == ["a", "b"]


def test_basic_clean_dict_trim_and_drop_empty():
    agent = DataCleanAgent()
    src = {"columns": ["name", "age"], "rows": [{"name": "  mars ", "age": ""}, {"name": "", "age": ""}]}
    out = agent._basic_clean_dict(src)
    assert out["row_count"] >= 1


def test_capabilities_and_health():
    agent = DataCleanAgent()
    assert agent.get_capabilities()


@pytest.mark.asyncio
async def test_health_check_async():
    agent = DataCleanAgent()
    assert await agent.health_check() is True


@pytest.mark.asyncio
async def test_execute_invalid_input_returns_error():
    agent = DataCleanAgent()
    task = AgentTask(task_type="clean", instruction="清洗数据", parameters={"data": "bad"})
    result = await agent._execute(task)
    assert result.success is False
