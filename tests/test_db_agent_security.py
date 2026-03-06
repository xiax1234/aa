"""DBAgent SQL 注入与危险语句拦截测试（task-013）。"""

from unittest.mock import patch

import pytest

from marsagent.agents.db_agent import DBAgent
from marsagent.models.schemas import DataSourceConfig, DataSourceType
from marsagent.models.task_models import AgentTask


@pytest.fixture
def mock_ds():
    return DataSourceConfig(
        id="mysql_test",
        name="测试库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/test",
        included_tables=["users"],
    )


@pytest.mark.asyncio
async def test_dangerous_sql_blocked_returns_error(mock_ds):
    """传入危险 SQL 时返回 success=False 并带明确错误信息。"""
    agent = DBAgent()
    task = AgentTask(
        instruction="统计用户数",
        parameters={"datasource_id": "mysql_test", "sql": "DROP TABLE users"},
    )
    schema = {"tables": [{"name": "users", "columns": []}], "current_database": "test"}
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[mock_ds]), \
         patch("marsagent.agents.db_agent.db_manager.get_schema", return_value=schema), \
         patch("marsagent.agents.db_agent.db_manager.get_schema_text", return_value=""), \
         patch("marsagent.agents.db_agent.db_manager.execute_query") as mock_exec:
        result = await agent._execute(task)
    assert result.success is False
    assert "危险" in result.error or "阻止" in result.error
    mock_exec.assert_not_called()


@pytest.mark.asyncio
async def test_dangerous_sql_blocked_logs_audit(mock_ds):
    """拦截危险 SQL 时记录审计日志 db_agent_dangerous_sql_blocked。"""
    from marsagent.agents import db_agent
    with patch.object(db_agent.logger, "warning") as mock_log:
        agent = DBAgent()
        task = AgentTask(
            instruction="执行",
            parameters={
                "datasource_id": "mysql_test",
                "sql": "INSERT INTO users VALUES (1)",
                "_trace_id": "trace-1",
            },
        )
        schema = {"tables": [{"name": "users", "columns": []}], "current_database": "test"}
        with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[mock_ds]), \
             patch("marsagent.agents.db_agent.db_manager.get_schema", return_value=schema), \
             patch("marsagent.agents.db_agent.db_manager.get_schema_text", return_value=""), \
             patch("marsagent.agents.db_agent.db_manager.execute_query"):
            await agent._execute(task)
        calls = [c for c in mock_log.call_args_list if len(c[0]) >= 1 and c[0][0] == "db_agent_dangerous_sql_blocked"]
        assert len(calls) >= 1
        assert calls[0][1].get("reason") == "dangerous_sql"
