"""DBAgent catalog-mode tests."""

from unittest.mock import AsyncMock, patch

import pytest

from marsagent.agents.db_agent import DBAgent
from marsagent.models.schemas import DataSourceConfig, DataSourceType
from marsagent.models.task_models import AgentTask


@pytest.mark.asyncio
async def test_db_agent_returns_config_table_catalog_without_schema_query():
    agent = DBAgent()
    ds = DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
        included_tables=["agent_definitions", "applications", "tasks"],
    )

    task = AgentTask(
        instruction="查询数字员工数据库中有哪些表",
        parameters={"datasource_id": "mysql_aiagent"},
    )

    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema") as mock_get_schema:
        result = await agent._execute(task)

    assert result.success is True
    assert result.metadata.get("mode") == "config_table_catalog"
    assert result.data["row_count"] == 3
    assert result.data["columns"][:3] == ["table_name", "table_code", "table_comment"]
    assert "| 表名称 | 表编码 | 表说明 |" in result.summary
    assert "| agent_definitions |" in result.summary
    assert "agent_definitions" in result.summary
    mock_get_schema.assert_not_called()


@pytest.mark.asyncio
async def test_db_agent_catalog_mode_for_database_has_what_data_phrase():
    agent = DBAgent()
    ds = DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
        included_tables=["a", "b"],
    )
    task = AgentTask(
        instruction="查询数字员工T数据库中有哪些数据",
        parameters={"datasource_id": "mysql_aiagent"},
    )
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema") as mock_get_schema:
        result = await agent._execute(task)
    assert result.success is True
    assert result.metadata.get("mode") == "config_table_catalog"
    mock_get_schema.assert_not_called()


@pytest.mark.asyncio
async def test_db_agent_catalog_mode_for_table_count_phrase():
    agent = DBAgent()
    ds = DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
        included_tables=["a", "b", "c"],
    )
    task = AgentTask(
        instruction="有多少张表？",
        parameters={"datasource_id": "mysql_aiagent"},
    )
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema") as mock_get_schema:
        result = await agent._execute(task)
    assert result.success is True
    assert result.data["row_count"] == 3
    assert result.metadata.get("mode") == "config_table_catalog"
    mock_get_schema.assert_not_called()


@pytest.mark.asyncio
async def test_db_agent_prefers_original_user_message_for_catalog_intent():
    agent = DBAgent()
    ds = DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
        included_tables=["a", "b"],
    )
    task = AgentTask(
        # 规划器可能扩写出字段/主键等探测词
        instruction="查询数据库中所有数据表的名称、字段名、数据类型及主键信息",
        parameters={
            "datasource_id": "mysql_aiagent",
            "_user_message": "数据库中有哪些数据",
        },
    )
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema") as mock_get_schema:
        result = await agent._execute(task)
    assert result.success is True
    assert result.metadata.get("mode") == "config_table_catalog"
    mock_get_schema.assert_not_called()


@pytest.mark.asyncio
async def test_db_agent_uses_catalog_snapshot_when_included_tables_is_empty():
    agent = DBAgent()
    ds = DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
        included_tables=[],
        catalog_tables=["a", "b", "c"],
    )
    task = AgentTask(
        instruction="数据库中有哪些数据",
        parameters={"datasource_id": "mysql_aiagent"},
    )
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema") as mock_get_schema:
        result = await agent._execute(task)
    assert result.success is True
    assert result.data["row_count"] == 3
    assert result.metadata.get("mode") == "config_table_catalog"
    assert result.metadata.get("catalog_source") == "catalog_snapshot"
    assert result.data["rows"][0]["table_code"] == "a"
    mock_get_schema.assert_not_called()


@pytest.mark.asyncio
async def test_db_agent_raw_mode_prefers_original_user_message():
    agent = DBAgent()
    ds = DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
        included_tables=["ai_assistants"],
    )
    task = AgentTask(
        # 规划器扩写可能加入“不要聚合”
        instruction="查询 ai_assistants，返回完整结果集，不聚合、不统计",
        parameters={
            "datasource_id": "mysql_aiagent",
            # 用户原始意图其实是分析
            "_user_message": "请分析 ai_assistants 的状态分布",
        },
    )
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema", return_value={"tables": [{"name": "ai_assistants", "columns": []}]}), \
         patch("marsagent.agents.db_agent.db_manager.get_schema_text", return_value=""), \
         patch("marsagent.agents.db_agent.db_manager.execute_query", return_value={
             "columns": ["status", "cnt"],
             "rows": [{"status": "ACTIVE", "cnt": 3}],
             "row_count": 1,
         }), \
         patch.object(DBAgent, "_text_to_sql", AsyncMock(return_value="SELECT status, COUNT(*) AS cnt FROM ai_assistants GROUP BY status")), \
         patch.object(DBAgent, "_generate_analysis", AsyncMock(return_value="analysis_summary")) as mock_analysis:
        result = await agent._execute(task)
    assert result.success is True
    assert result.summary == "analysis_summary"
    mock_analysis.assert_awaited_once()
