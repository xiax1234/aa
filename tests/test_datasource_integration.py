"""数据源对话场景完整集成测试。

覆盖范围：
1. 数据库工具层（真实 SQLite，无 mock）
2. Text-to-SQL 生成（mock LLM）
3. DB Agent 完整执行流程（mock LLM + 真实 DB）
4. Orchestrator 编排流程（mock LLM + 真实 DB）
5. API 端点集成（FastAPI TestClient + 真实 DB）
6. 多轮对话 + 会话记忆
7. 图表自动生成
8. 错误处理 + 重规划
"""

import json
import os
import sys
from pathlib import Path
from contextlib import ExitStack, suppress
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# 测试环境变量
os.environ.setdefault("MARS_VAULT_KEY", "test-vault-key-for-testing-only")
os.environ.setdefault("MARS_LLM__API_KEY", "test-key")
os.environ.setdefault("MARS_LLM__BASE_URL", "http://localhost:11434/v1")

DEMO_DB_PATH = PROJECT_ROOT / "demo_data.db"


# ============================================================
# Fixtures
# ============================================================


@pytest.fixture
def real_db_manager():
    """使用真实 demo_data.db 的 DatabaseManager。"""
    from marsagent.models.schemas import DataSourceConfig
    from marsagent.tools.db_tools import DatabaseManager

    mgr = DatabaseManager()
    config = DataSourceConfig(
        id="demo_sqlite",
        name="演示数据库",
        type="sqlite",
        connection_url=f"sqlite:///{DEMO_DB_PATH}",
        read_only=True,
    )
    mgr.add_datasource(config)
    yield mgr
    mgr.close_all()


@pytest.fixture
def mock_llm_response():
    """创建一个可配置的 mock LLM。"""

    def _make(content: str):
        mock_resp = MagicMock()
        mock_resp.content = content
        mock_llm = AsyncMock()
        mock_llm.ainvoke.return_value = mock_resp
        return mock_llm

    return _make


@pytest.fixture
def api_client_with_real_db():
    """Use real lifespan and register demo_sqlite datasource for API tests."""
    from marsagent.models.schemas import DataSourceConfig
    from marsagent.tools.db_tools import db_manager
    from marsagent.config.datasource_config import datasource_config

    demo_cfg = DataSourceConfig(
        id="demo_sqlite",
        name="演示数据库",
        type="sqlite",
        connection_url=f"sqlite:///{DEMO_DB_PATH}",
        read_only=True,
    )
    db_manager.add_datasource(demo_cfg)
    datasource_config.add_datasource(demo_cfg)
    try:
        datasource_config.save_to_file()
    except Exception:
        pass

    auth_user = {"username": "admin", "role": "admin"}
    auth_patches = [
        "marsagent.routers.system._require_admin",
        "marsagent.routers.datasources._require_admin",
        "marsagent.routers.mcp_services._require_admin",
        "marsagent.routers.browser_systems._require_admin",
        "marsagent.routers.apaas._require_admin",
        "marsagent.routers.openclaw._require_admin",
    ]
    with ExitStack() as stack:
        for target in auth_patches:
            stack.enter_context(patch(target, return_value=auth_user))
        from fastapi.testclient import TestClient
        from marsagent.main import app
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c

    with suppress(Exception):
        db_manager.close_datasource("demo_sqlite")


# ============================================================
# 1. 数据库工具层（真实 SQLite）
# ============================================================


class TestDatabaseToolsReal:
    """直接使用 demo_data.db 测试数据库操作。"""

    def test_connection(self, real_db_manager):
        assert real_db_manager.test_connection("demo_sqlite") is True

    def test_schema_discovery(self, real_db_manager):
        schema = real_db_manager.get_schema("demo_sqlite")
        table_names = [t["name"] for t in schema["tables"]]
        assert "sales" in table_names
        assert "employees" in table_names
        assert "inventory" in table_names

    def test_schema_columns(self, real_db_manager):
        schema = real_db_manager.get_schema("demo_sqlite")
        sales = next(t for t in schema["tables"] if t["name"] == "sales")
        col_names = [c["name"] for c in sales["columns"]]
        assert "product" in col_names
        assert "amount" in col_names
        assert "quantity" in col_names
        assert "region" in col_names

    def test_schema_text(self, real_db_manager):
        text = real_db_manager.get_schema_text("demo_sqlite")
        assert "sales" in text
        assert "product" in text
        assert "amount" in text

    def test_simple_query(self, real_db_manager):
        result = real_db_manager.execute_query("demo_sqlite", "SELECT * FROM sales LIMIT 5")
        assert result["row_count"] == 5
        assert "product" in result["columns"]
        assert len(result["rows"]) == 5

    def test_aggregate_query(self, real_db_manager):
        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT product, SUM(amount) as total FROM sales GROUP BY product ORDER BY total DESC",
        )
        assert result["row_count"] == 4  # 4个产品
        assert result["rows"][0]["product"] == "智能手机"
        assert result["rows"][0]["total"] == 861624.0

    def test_top5_products(self, real_db_manager):
        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT product, ROUND(SUM(amount),2) as total_amount FROM sales GROUP BY product ORDER BY total_amount DESC LIMIT 5",
        )
        products = [r["product"] for r in result["rows"]]
        assert products == ["智能手机", "笔记本电脑", "平板电脑", "耳机"]

    def test_region_sales(self, real_db_manager):
        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT region, SUM(amount) as total FROM sales GROUP BY region ORDER BY total DESC",
        )
        assert result["row_count"] == 4
        regions = [r["region"] for r in result["rows"]]
        assert "华东" in regions

    def test_employee_query(self, real_db_manager):
        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT department, COUNT(*) as cnt, AVG(salary) as avg_sal FROM employees GROUP BY department",
        )
        assert result["row_count"] >= 3
        depts = [r["department"] for r in result["rows"]]
        assert "技术部" in depts

    def test_inventory_query(self, real_db_manager):
        result = real_db_manager.execute_query("demo_sqlite", "SELECT * FROM inventory")
        assert result["row_count"] == 11

    def test_inventory_alert(self, real_db_manager):
        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT product, warehouse, quantity, min_stock FROM inventory WHERE quantity < min_stock",
        )
        assert result["row_count"] >= 1
        assert any(r["product"] == "耳机" for r in result["rows"])

    def test_max_rows_truncation(self, real_db_manager):
        result = real_db_manager.execute_query("demo_sqlite", "SELECT * FROM sales", max_rows=3)
        assert result["row_count"] == 3
        assert result["truncated"] is True

    def test_readonly_blocks_write(self, real_db_manager):
        from marsagent.utils.exceptions import QueryExecutionError
        with pytest.raises(QueryExecutionError):
            real_db_manager.execute_query("demo_sqlite", "DELETE FROM sales WHERE id = 1")

    def test_readonly_blocks_drop(self, real_db_manager):
        from marsagent.utils.exceptions import QueryExecutionError
        with pytest.raises(QueryExecutionError):
            real_db_manager.execute_query("demo_sqlite", "DROP TABLE sales")

    def test_invalid_sql(self, real_db_manager):
        from marsagent.utils.exceptions import QueryExecutionError
        with pytest.raises(QueryExecutionError):
            real_db_manager.execute_query("demo_sqlite", "SELECT * FROM nonexistent_table")

    def test_nonexistent_datasource(self, real_db_manager):
        from marsagent.utils.exceptions import DataSourceNotFoundError
        with pytest.raises(DataSourceNotFoundError):
            real_db_manager.get_engine("nonexistent")


# ============================================================
# 2. 图表自动生成
# ============================================================


class TestChartGeneration:
    """测试从查询结果自动生成图表。"""

    def test_bar_chart_from_sales(self, real_db_manager):
        from marsagent.tools.chart_tools import auto_chart_from_data

        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT product, SUM(amount) as total FROM sales GROUP BY product ORDER BY total DESC",
        )
        charts = auto_chart_from_data("销售额排名", result["columns"], result["rows"])

        # 应该生成: 表格 + 饼图(<=10行 + 1个数值列) + 柱状图
        assert len(charts) >= 2
        chart_types = [c.chart_type for c in charts]
        assert "table" in chart_types
        assert "bar" in chart_types or "pie" in chart_types

    def test_pie_chart_conditions(self, real_db_manager):
        from marsagent.tools.chart_tools import auto_chart_from_data

        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT product, SUM(amount) as total FROM sales GROUP BY product",
        )
        charts = auto_chart_from_data("分布图", result["columns"], result["rows"])
        chart_types = [c.chart_type for c in charts]
        # 4 行 + 1 数值列 → 应该有饼图
        assert "pie" in chart_types

    def test_no_chart_for_empty_data(self):
        from marsagent.tools.chart_tools import auto_chart_from_data
        charts = auto_chart_from_data("空数据", [], [])
        assert charts == []

    def test_table_chart_always_present(self, real_db_manager):
        from marsagent.tools.chart_tools import auto_chart_from_data

        result = real_db_manager.execute_query("demo_sqlite", "SELECT * FROM sales LIMIT 5")
        charts = auto_chart_from_data("销售明细", result["columns"], result["rows"])
        assert charts[0].chart_type == "table"

    def test_chart_data_structure(self, real_db_manager):
        from marsagent.tools.chart_tools import auto_chart_from_data

        result = real_db_manager.execute_query(
            "demo_sqlite",
            "SELECT region, SUM(amount) as total FROM sales GROUP BY region",
        )
        charts = auto_chart_from_data("区域销售", result["columns"], result["rows"])
        bar_chart = next((c for c in charts if c.chart_type == "bar"), None)
        if bar_chart:
            assert "categories" in bar_chart.data
            assert "series" in bar_chart.data
            assert len(bar_chart.data["categories"]) == 4


# ============================================================
# 3. DB Agent 执行流程（mock LLM + 真实 DB）
# ============================================================


class TestDBAgentExecution:
    """测试 DB Agent 的 Text-to-SQL + 执行 + 分析全流程。"""

    @pytest.mark.asyncio
    async def test_text_to_sql_and_execute(self, real_db_manager, mock_llm_response):
        """模拟 LLM 生成 SQL，用真实 DB 执行。"""
        from marsagent.agents.db_agent import DBAgent
        from marsagent.models.task_models import AgentTask

        agent = DBAgent()
        task = AgentTask(
            task_type="db_agent",
            instruction="查询销售额最高的前5个产品",
            parameters={"datasource_id": "demo_sqlite"},
        )

        sql_llm = mock_llm_response(
            "SELECT product, SUM(amount) as total FROM sales GROUP BY product ORDER BY total DESC LIMIT 5"
        )
        analysis_llm = mock_llm_response(
            "销售数据显示智能手机以86万销售额排名第一，笔记本电脑紧随其后。"
        )

        call_count = 0
        async def side_effect(messages):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return sql_llm.ainvoke.return_value
            return analysis_llm.ainvoke.return_value

        mock_llm = AsyncMock()
        mock_llm.ainvoke.side_effect = side_effect

        with patch("marsagent.agents.db_agent.get_llm", return_value=mock_llm), \
             patch("marsagent.agents.db_agent.db_manager", real_db_manager):
            result = await agent._execute(task)

        assert result.success is True
        assert result.data["row_count"] == 4
        assert result.data["rows"][0]["product"] == "智能手机"
        assert result.data["sql"] is not None
        assert len(result.charts) >= 1
        assert result.metadata["datasource_id"] == "demo_sqlite"

    @pytest.mark.asyncio
    async def test_dangerous_sql_blocked(self, real_db_manager, mock_llm_response):
        """验证危险 SQL 被阻止。"""
        from marsagent.agents.db_agent import DBAgent
        from marsagent.models.task_models import AgentTask

        agent = DBAgent()
        task = AgentTask(
            task_type="db_agent",
            instruction="删除所有销售数据",
            parameters={"datasource_id": "demo_sqlite", "sql": "DROP TABLE sales"},
        )

        with patch("marsagent.agents.db_agent.db_manager", real_db_manager):
            result = await agent._execute(task)

        assert result.success is False
        assert "危险" in result.error

    @pytest.mark.asyncio
    async def test_auto_select_datasource(self, real_db_manager, mock_llm_response):
        """未指定 datasource_id 时自动匹配第一个。"""
        from marsagent.agents.db_agent import DBAgent
        from marsagent.models.task_models import AgentTask

        agent = DBAgent()
        task = AgentTask(
            task_type="db_agent",
            instruction="查询员工信息",
            parameters={},  # 不指定 datasource_id
        )

        sql_llm = mock_llm_response("SELECT * FROM employees LIMIT 5")
        analysis_llm = mock_llm_response("共查询到5名员工。")

        call_count = 0
        async def side_effect(messages):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return sql_llm.ainvoke.return_value
            return analysis_llm.ainvoke.return_value

        mock_llm = AsyncMock()
        mock_llm.ainvoke.side_effect = side_effect

        with patch("marsagent.agents.db_agent.get_llm", return_value=mock_llm), \
             patch("marsagent.agents.db_agent.db_manager", real_db_manager):
            result = await agent._execute(task)

        assert result.success is True
        assert result.metadata["datasource_id"] == "demo_sqlite"

    @pytest.mark.asyncio
    async def test_empty_result(self, real_db_manager, mock_llm_response):
        """查询返回空结果时的处理。"""
        from marsagent.agents.db_agent import DBAgent
        from marsagent.models.task_models import AgentTask

        agent = DBAgent()
        task = AgentTask(
            task_type="db_agent",
            instruction="查询不存在的数据",
            parameters={"datasource_id": "demo_sqlite", "sql": "SELECT * FROM sales WHERE product = '不存在的产品'"},
        )

        with patch("marsagent.agents.db_agent.db_manager", real_db_manager):
            result = await agent._execute(task)

        assert result.success is True
        assert result.data["row_count"] == 0
        assert result.summary == "查询结果为空。"

    def test_capabilities_include_datasources(self, real_db_manager):
        """验证 DB Agent 的能力描述包含数据源信息。"""
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()

        with patch("marsagent.agents.db_agent.db_manager", real_db_manager):
            caps = agent.get_capabilities()

        cap_names = [c.name for c in caps]
        assert any("演示数据库" in n for n in cap_names)
        # 应该有数据库查询 + 数据分析 + 每个数据源的能力
        assert len(caps) >= 3


# ============================================================
# 4. Orchestrator 编排流程
# ============================================================


class TestOrchestratorFlow:
    """测试 LangGraph 编排器的核心流程。"""

    def test_graph_structure(self):
        from marsagent.core.orchestrator import build_orchestrator_graph
        graph = build_orchestrator_graph()
        compiled = graph.compile()
        assert compiled is not None

    def test_should_execute_with_steps(self):
        from marsagent.core.orchestrator import should_execute
        from marsagent.models.task_models import TaskPlan, TaskStep

        plan = TaskPlan(
            user_message="查询销售数据",
            intent="数据查询",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="SELECT * FROM sales")],
        )
        assert should_execute({"task_plan": plan}) == "execute"

    def test_should_not_execute_without_steps(self):
        from marsagent.core.orchestrator import should_execute
        from marsagent.models.task_models import TaskPlan

        plan = TaskPlan(user_message="你好", intent="闲聊")
        assert should_execute({"task_plan": plan}) == "merge"

    def test_should_replan_on_primary_failure(self):
        from marsagent.core.orchestrator import should_replan
        from marsagent.models.agent_models import AgentResult
        from marsagent.models.task_models import StepRole, TaskPlan, TaskStep

        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="q", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=False, error="连接失败")},
            "replan_count": 0,
            "max_replans": 2,
        }
        assert should_replan(state) == "execute"

    def test_no_replan_when_max_reached(self):
        from marsagent.core.orchestrator import should_replan
        from marsagent.models.agent_models import AgentResult
        from marsagent.models.task_models import StepRole, TaskPlan, TaskStep

        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="q", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=False, error="fail")},
            "replan_count": 2,
            "max_replans": 2,
        }
        assert should_replan(state) == "end"


# ============================================================
# 5. API 端点集成（真实 DB）
# ============================================================


class TestAPIWithRealDB:
    """使用真实 demo_sqlite 测试 API 端点。"""

    def test_health(self, api_client_with_real_db):
        resp = api_client_with_real_db.get("/api/v1/system/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"

    def test_list_datasources(self, api_client_with_real_db):
        resp = api_client_with_real_db.get("/api/v1/datasources")
        assert resp.status_code == 200
        ds_list = resp.json()["datasources"]
        assert len(ds_list) >= 1
        assert any(ds["id"] == "demo_sqlite" for ds in ds_list)

    def test_datasource_connection(self, api_client_with_real_db):
        resp = api_client_with_real_db.post("/api/v1/datasources/demo_sqlite/test")
        assert resp.status_code == 200
        data = resp.json()
        assert data["connected"] is True

    def test_list_tables(self, api_client_with_real_db):
        resp = api_client_with_real_db.get("/api/v1/datasources/demo_sqlite/tables")
        assert resp.status_code == 200
        data = resp.json()
        table_names = [t["name"] for t in data["tables"]]
        assert "sales" in table_names
        assert "employees" in table_names
        assert data["total_tables"] >= 3

    def test_query_sales(self, api_client_with_real_db):
        resp = api_client_with_real_db.post(
            "/api/v1/datasources/demo_sqlite/query",
            json={"sql": "SELECT * FROM sales LIMIT 5", "max_rows": 5},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["row_count"] == 5
        assert "product" in data["columns"]

    def test_query_aggregate(self, api_client_with_real_db):
        resp = api_client_with_real_db.post(
            "/api/v1/datasources/demo_sqlite/query",
            json={
                "sql": "SELECT product, SUM(amount) as total FROM sales GROUP BY product ORDER BY total DESC LIMIT 5"
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["row_count"] == 4
        assert data["rows"][0]["product"] == "智能手机"

    def test_query_empty_sql_rejected(self, api_client_with_real_db):
        resp = api_client_with_real_db.post(
            "/api/v1/datasources/demo_sqlite/query",
            json={"sql": ""},
        )
        assert resp.status_code == 400

    def test_query_invalid_sql(self, api_client_with_real_db):
        resp = api_client_with_real_db.post(
            "/api/v1/datasources/demo_sqlite/query",
            json={"sql": "SELECT * FROM nonexistent_table"},
        )
        assert resp.status_code == 400

    def test_chat_with_mocked_orchestrator(self, api_client_with_real_db):
        """测试 chat API（mock orchestrator 结果）。"""
        with patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {
                "response": "智能手机以861624元排名第一",
                "charts": [{"chart_type": "bar", "title": "销售额", "data": {}}],
                "attachments": [],
                "intent": "数据查询",
                "execution_steps": [
                    {"phase": "intent", "title": "理解意图", "status": "done"},
                    {"phase": "execute", "title": "db_agent 查询", "status": "done"},
                ],
                "agent_results": {},
            }
            resp = api_client_with_real_db.post(
                "/api/v1/chat",
                json={"message": "查询销售额最高的产品", "session_id": "test_session"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert "智能手机" in data["response"]
        assert data["intent"] == "数据查询"
        assert len(data["charts"]) == 1
        assert len(data["execution_steps"]) == 2

    def test_session_endpoints(self, api_client_with_real_db):
        resp = api_client_with_real_db.get("/api/v1/chat/sessions")
        assert resp.status_code == 200
        assert "sessions" in resp.json()

    def test_chat_history(self, api_client_with_real_db):
        resp = api_client_with_real_db.get("/api/v1/chat/test_session")
        assert resp.status_code == 200
        assert resp.json()["session_id"] == "test_session"


# ============================================================
# 6. SQL 安全检查
# ============================================================


class TestSQLSafety:
    """验证 SQL 注入防护和危险操作拦截。"""

    def test_dangerous_sql_detection(self):
        from marsagent.utils.helpers import is_dangerous_sql
        assert is_dangerous_sql("DROP TABLE sales") is True
        assert is_dangerous_sql("DELETE FROM employees") is True
        assert is_dangerous_sql("TRUNCATE TABLE sales") is True
        assert is_dangerous_sql("INSERT INTO sales VALUES (1,2,3)") is True

    def test_safe_sql_passes(self):
        from marsagent.utils.helpers import is_dangerous_sql
        assert is_dangerous_sql("SELECT * FROM sales") is False
        assert is_dangerous_sql("SELECT product, SUM(amount) FROM sales GROUP BY product") is False

    def test_readonly_enforcement(self, real_db_manager):
        from marsagent.utils.exceptions import QueryExecutionError

        dangerous_sqls = [
            "DROP TABLE sales",
            "DELETE FROM sales",
            "UPDATE sales SET amount = 0",
            "INSERT INTO sales VALUES (99, '2026-01-01', '测试', '测试', 1, 1.0, 1.0)",
        ]
        for sql in dangerous_sqls:
            with pytest.raises(QueryExecutionError):
                real_db_manager.execute_query("demo_sqlite", sql)


# ============================================================
# 7. Planner 规划输出解析
# ============================================================


class TestPlannerParsing:
    """测试 Planner 对 LLM 输出的解析。"""
    _FAKE_INSTANCES = [
        {
            "id": "inst-db",
            "name": "DB查询",
            "agent_type": "db_agent",
            "description": "数据库查询",
            "config": {},
            "enabled": True,
        }
    ]
    _FAKE_INSTANCES_MULTI = _FAKE_INSTANCES + [
        {
            "id": "inst-sandbox",
            "name": "沙箱分析",
            "agent_type": "sandbox_agent",
            "description": "统计分析",
            "config": {},
            "enabled": True,
        }
    ]

    @pytest.mark.asyncio
    async def test_parse_single_step_plan(self, mock_llm_response):
        from marsagent.core.planner import plan_task

        plan_json = json.dumps({
            "intent": "查询销售额",
            "strategy": "single",
            "steps": [{
                "step_id": 1,
                "agent_name": "db_agent",
                "instruction": "查询销售额最高的产品",
                "parameters": {"datasource_id": "demo_sqlite"},
                "depends_on": [],
                "result_key": "step1_result",
                "role": "primary",
                "confidence": "high",
            }],
            "parallel_groups": [[1]],
            "summary_instruction": "展示销售额排名",
        })

        mock_llm = mock_llm_response(plan_json)

        with patch("marsagent.core.planner.get_llm", return_value=mock_llm), \
             patch("marsagent.core.planner._get_published_instances", return_value=self._FAKE_INSTANCES), \
             patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), \
             patch("marsagent.core.planner._build_queryframe_plan", return_value=None), \
             patch("marsagent.core.planner._build_followup_reuse_plan", return_value=None), \
             patch("marsagent.core.planner._select_agent_with_llm", return_value=None), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get_capabilities_summary.return_value = "db_agent: 数据库查询"
            plan = await plan_task("查询销售额最高的产品")

        assert plan.intent == "查询销售额"
        assert plan.strategy.value == "single"
        assert len(plan.steps) == 1
        assert plan.steps[0].agent_name == "db_agent"
        assert plan.steps[0].role.value == "primary"
        assert plan.steps[0].parameters["datasource_id"] == "demo_sqlite"

    @pytest.mark.asyncio
    async def test_parse_parallel_plan(self, mock_llm_response):
        from marsagent.core.planner import plan_task

        plan_json = json.dumps({
            "intent": "查询并分析销售数据",
            "strategy": "parallel_explore",
            "steps": [
                {
                    "step_id": 1,
                    "agent_name": "db_agent",
                    "instruction": "查询销售数据",
                    "parameters": {"datasource_id": "demo_sqlite"},
                    "depends_on": [],
                    "role": "primary",
                    "confidence": "high",
                },
                {
                    "step_id": 2,
                    "agent_name": "sandbox_agent",
                    "instruction": "统计分析",
                    "parameters": {},
                    "depends_on": [1],
                    "role": "supplement",
                    "confidence": "medium",
                },
            ],
            "parallel_groups": [[1], [2]],
            "summary_instruction": "综合数据和分析结果",
        })

        mock_llm = mock_llm_response(plan_json)

        with patch("marsagent.core.planner.get_llm", return_value=mock_llm), \
             patch("marsagent.core.planner._get_published_instances", return_value=self._FAKE_INSTANCES_MULTI), \
             patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), \
             patch("marsagent.core.planner._build_queryframe_plan", return_value=None), \
             patch("marsagent.core.planner._build_followup_reuse_plan", return_value=None), \
             patch("marsagent.core.planner._select_agent_with_llm", return_value=None), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get_capabilities_summary.return_value = "db_agent: 查询\nsandbox_agent: 分析"
            plan = await plan_task("查询并分析销售数据")

        assert plan.strategy.value == "parallel_explore"
        assert len(plan.steps) == 2
        assert plan.steps[0].role.value == "primary"
        assert plan.steps[1].role.value == "supplement"
        assert plan.steps[1].depends_on == [1]

    @pytest.mark.asyncio
    async def test_parse_invalid_json_fallback(self, mock_llm_response):
        from marsagent.core.planner import plan_task

        mock_llm = mock_llm_response("这不是 JSON")

        with patch("marsagent.core.planner.get_llm", return_value=mock_llm), \
             patch("marsagent.core.planner._get_published_instances", return_value=self._FAKE_INSTANCES), \
             patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), \
             patch("marsagent.core.planner._build_queryframe_plan", return_value=None), \
             patch("marsagent.core.planner._build_followup_reuse_plan", return_value=None), \
             patch("marsagent.core.planner._select_agent_with_llm", return_value=None), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get_capabilities_summary.return_value = "db_agent: 查询"
            plan = await plan_task("测试")

        assert plan.intent == "parse_error"
        assert len(plan.steps) == 0

    @pytest.mark.asyncio
    async def test_no_agents_available(self):
        from marsagent.core.planner import plan_task

        with patch("marsagent.core.planner._get_published_instances", return_value=[]):
            plan = await plan_task("测试")

        assert plan.intent == "no_published_instances"


# ============================================================
# 8. ExecutionTracer
# ============================================================


class TestExecutionTracer:
    @pytest.mark.asyncio
    async def test_full_trace_lifecycle(self):
        from marsagent.core.orchestrator import ExecutionTracer

        tracer = ExecutionTracer()
        s0 = await tracer.add_step("intent", "理解意图", status="running")
        tracer.update_step(s0, status="done", detail="数据查询")

        s1 = await tracer.add_step("execute", "执行 db_agent", status="running", agent="db_agent")
        tracer.update_step(s1, status="done", detail="成功", data={"sql": "SELECT ...", "row_count": 4})

        s2 = await tracer.add_step("merge", "综合结果", status="done")

        steps = tracer.to_list()
        assert len(steps) == 3
        assert steps[0]["status"] == "done"
        assert steps[1]["agent"] == "db_agent"
        assert steps[1]["data"]["row_count"] == 4
        assert steps[2]["phase"] == "merge"

    @pytest.mark.asyncio
    async def test_tracer_callback(self):
        callback = AsyncMock()
        from marsagent.core.orchestrator import ExecutionTracer

        tracer = ExecutionTracer(callback=callback)
        await tracer.add_step("test", "Test Step")
        callback.assert_called_once()
