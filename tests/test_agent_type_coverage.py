from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from marsagent.models.task_models import AgentTask


def _task(task_type: str, instruction: str, parameters: dict | None = None, context: dict | None = None) -> AgentTask:
    return AgentTask(
        task_type=task_type,
        instruction=instruction,
        parameters=parameters or {},
        context=context or {},
    )


@pytest.mark.asyncio
async def test_db_agent_entry_covered_with_no_datasource():
    from marsagent.agents.db_agent import DBAgent

    agent = DBAgent()
    with patch("marsagent.agents.db_agent.db_manager.list_datasources", return_value=[]):
        res = await agent.execute(_task("db_agent", "查询销售数据"))
    assert res.success is False
    assert "没有可用的数据源" in (res.error or "")


@pytest.mark.asyncio
async def test_browser_agent_entry_covered_without_systems():
    from marsagent.agents.browser_agent import BrowserAgent

    agent = BrowserAgent()
    with patch("marsagent.agents.browser_agent.get_all_systems", return_value={}):
        res = await agent.execute(_task("browser_agent", "打开系统页面"))
    assert res.success is False
    assert "没有配置任何老系统" in (res.error or "")


@pytest.mark.asyncio
async def test_browser_agent_can_bridge_from_apaas_system():
    from marsagent.agents.browser_agent import BrowserAgent

    agent = BrowserAgent()
    apaas_cfg = SimpleNamespace(
        url="http://apaas-prod.definesys.cn:30679/app/",
        username="u1",
        password_ref="",
        password="p1",
    )
    with patch("marsagent.agents.browser_agent.get_all_systems", return_value={}), \
         patch("marsagent.config.datasource_config.datasource_config.get_apaas_system", return_value=apaas_cfg), \
         patch.object(BrowserAgent, "_try_smart_browser", return_value=None), \
         patch.object(BrowserAgent, "_generate_summary", return_value="ok"), \
         patch("marsagent.agents.browser_agent.browser_tool.login_and_extract", new_callable=AsyncMock) as mock_login:
        mock_login.return_value = {
            "data": {"title": "todo", "table_data": {"total": 1, "rows": [{"状态": "待办"}]}},
            "current_url": "http://apaas-prod.definesys.cn:30679/app/",
        }
        res = await agent.execute(
            _task(
                "browser_agent",
                "查询我的待办",
                parameters={"apaas_system_id": "apaas-business-line", "navigate_to": "我的待办"},
            )
        )
    assert res.success is True


@pytest.mark.asyncio
async def test_browser_agent_marks_login_page_as_failure():
    from marsagent.agents.browser_agent import BrowserAgent

    agent = BrowserAgent()
    apaas_cfg = SimpleNamespace(
        url="http://apaas-prod.definesys.cn:30679/app/",
        username="u1",
        password_ref="",
        password="p1",
    )
    with patch("marsagent.agents.browser_agent.get_all_systems", return_value={}), \
         patch("marsagent.config.datasource_config.datasource_config.get_apaas_system", return_value=apaas_cfg), \
         patch.object(BrowserAgent, "_try_smart_browser", return_value=None), \
         patch("marsagent.agents.browser_agent.browser_tool.login_and_extract", new_callable=AsyncMock) as mock_login:
        mock_login.return_value = {
            "data": {
                "title": "得帆云社区服务平台",
                "page_text": "手机号登录 验证码登录 密码登录",
                "tables": [],
            },
            "current_url": "https://www.demetercloud.com/community/login",
        }
        res = await agent.execute(
            _task(
                "browser_agent",
                "查询我的待办",
                parameters={"apaas_system_id": "apaas-business-line", "navigate_to": "我的待办"},
            )
        )
    assert res.success is False
    assert res.error_code == "BROWSER_NOT_AUTHENTICATED"


@pytest.mark.asyncio
async def test_browser_agent_marks_js_runtime_unavailable_as_failure():
    from marsagent.agents.browser_agent import BrowserAgent

    agent = BrowserAgent()
    apaas_cfg = SimpleNamespace(
        url="http://apaas-prod.definesys.cn:30679/app/",
        username="u1",
        password_ref="",
        password="p1",
    )
    with patch("marsagent.agents.browser_agent.get_all_systems", return_value={}), \
         patch("marsagent.config.datasource_config.datasource_config.get_apaas_system", return_value=apaas_cfg), \
         patch.object(BrowserAgent, "_try_smart_browser", return_value=None), \
         patch("marsagent.agents.browser_agent.browser_tool.login_and_extract", new_callable=AsyncMock) as mock_login:
        mock_login.return_value = {
            "data": {
                "title": "得帆云 | aPaaS业务线",
                "page_text": "We're sorry but apaas-single-app doesn't work properly without JavaScript enabled.",
                "tables": [{"columns": ["1"], "rows": [["1"], ["2"]]}],
            },
            "current_url": "http://apaas-prod.definesys.cn:30679/app/...",
        }
        res = await agent.execute(
            _task(
                "browser_agent",
                "查询我的待办",
                parameters={"apaas_system_id": "apaas-business-line", "navigate_to": "我的待办"},
            )
        )
    assert res.success is False
    assert res.error_code == "BROWSER_JS_RUNTIME_UNAVAILABLE"


@pytest.mark.asyncio
async def test_browser_agent_returns_deterministic_empty_when_target_reached_but_no_rows():
    from marsagent.agents.browser_agent import BrowserAgent

    agent = BrowserAgent()
    apaas_cfg = SimpleNamespace(
        url="http://apaas-prod.definesys.cn:30679/app/",
        username="u1",
        password_ref="",
        password="p1",
    )
    with patch("marsagent.agents.browser_agent.get_all_systems", return_value={}), \
         patch("marsagent.config.datasource_config.datasource_config.get_apaas_system", return_value=apaas_cfg), \
         patch.object(BrowserAgent, "_try_smart_browser", return_value=None), \
         patch("marsagent.agents.browser_agent.browser_tool.login_and_extract", new_callable=AsyncMock) as mock_login:
        mock_login.return_value = {
            "data": {
                "title": "得帆云 | aPaaS业务线",
                "page_text": "我的待办 （0条数据） 流程标题 状态",
                "tables": [{"columns": ["1"], "rows": [["1"], ["2"]]}],
            },
            "current_url": "http://apaas-prod.definesys.cn:30679/app/todo",
        }
        res = await agent.execute(
            _task(
                "browser_agent",
                "查询我的待办",
                parameters={"apaas_system_id": "apaas-business-line", "navigate_to": "我的待办"},
            )
        )
    assert res.success is True
    assert "未检索到可用业务记录" in (res.summary or "")
    assert bool((res.metadata or {}).get("empty_result")) is True


def test_browser_agent_normalize_apaas_login_url():
    from marsagent.agents.browser_agent import BrowserAgent

    normalized = BrowserAgent._normalize_login_url(
        "http://apaas-prod.definesys.cn:30679/app/",
        "apaas-business-line",
    )
    assert normalized.endswith("/app/account/login")


def test_browser_agent_placeholder_table_detection():
    from marsagent.agents.browser_agent import BrowserAgent

    assert BrowserAgent._is_placeholder_table({"columns": ["1"], "rows": [["1"], ["2"]]}) is True
    assert BrowserAgent._is_placeholder_table({"columns": ["状态"], "rows": [["待办"]]}) is False


@pytest.mark.asyncio
async def test_browser_agent_apaas_bridge_has_higher_priority_than_auto_match():
    from marsagent.agents.browser_agent import BrowserAgent

    agent = BrowserAgent()
    apaas_cfg = SimpleNamespace(
        url="http://apaas-prod.definesys.cn:30679/app/",
        username="u1",
        password_ref="",
        password="p1",
    )
    browser_systems = {
        "community": {
            "id": "community",
            "name": "得帆社区",
            "login_url": "https://edu.definesys.cn/community/login/",
            "username": "u2",
            "password": "p2",
        }
    }
    with patch("marsagent.agents.browser_agent.get_all_systems", return_value=browser_systems), \
         patch("marsagent.config.datasource_config.datasource_config.get_apaas_system", return_value=apaas_cfg), \
         patch.object(BrowserAgent, "_try_smart_browser", return_value=None), \
         patch.object(BrowserAgent, "_generate_summary", return_value="ok"), \
         patch("marsagent.agents.browser_agent.browser_tool.login_and_extract", new_callable=AsyncMock) as mock_login:
        mock_login.return_value = {
            "data": {"title": "todo", "table_data": {"total": 1, "rows": [{"状态": "待办"}]}},
            "current_url": "http://apaas-prod.definesys.cn:30679/app/home",
        }
        res = await agent.execute(
            _task(
                "browser_agent",
                "查询我的待办",
                parameters={"apaas_system_id": "apaas-business-line", "navigate_to": "我的待办"},
            )
        )
    assert res.success is True
    assert "apaas-prod.definesys.cn:30679/app/account/login" in str(mock_login.call_args.kwargs.get("login_url"))


@pytest.mark.asyncio
async def test_mcp_agent_entry_covered_without_services():
    from marsagent.agents.mcp_agent import MCPAgent

    agent = MCPAgent()
    with patch("marsagent.agents.mcp_agent.mcp_client.list_services", return_value=[]):
        res = await agent.execute(_task("mcp_agent", "调用MCP工具"))
    assert res.success is False
    assert "没有注册任何 MCP 服务" in (res.error or "")


@pytest.mark.asyncio
async def test_composite_agent_entry_covered_without_bindings():
    from marsagent.agents.composite_agent import CompositeAgent

    agent = CompositeAgent()
    res = await agent.execute(
        _task(
            "composite_agent",
            "帮我查一下本月收入",
            parameters={"instance_config": {}},
        )
    )
    assert res.success is False
    assert "未绑定任何能力" in (res.error or "")


@pytest.mark.asyncio
async def test_rag_agent_entry_covered_with_empty_docs():
    from marsagent.agents.rag_agent import RAGAgent

    agent = RAGAgent()
    with patch("marsagent.agents.rag_agent.vector_store.query", return_value=[]):
        res = await agent.execute(_task("rag_agent", "低代码是什么", parameters={"collection": "default"}))
    assert res.success is True
    assert "没有找到" in (res.summary or "")


@pytest.mark.asyncio
async def test_file_agent_entry_covered_without_file_path():
    from marsagent.agents.file_agent import FileAgent

    agent = FileAgent()
    res = await agent.execute(_task("file_agent", "分析这个文件"))
    assert res.success is False
    assert "file_path" in (res.error or "")


@pytest.mark.asyncio
async def test_sandbox_agent_entry_covered_with_inline_code():
    from marsagent.agents.sandbox_agent import SandboxAgent

    agent = SandboxAgent()
    code = "result = {'summary': 'ok', 'data': {'value': 1}}"
    res = await agent.execute(_task("sandbox_agent", "执行代码", parameters={"code": code}))
    assert res.success is True
    assert "ok" in (res.summary or "")


@pytest.mark.asyncio
async def test_api_agent_entry_covered_without_url():
    from marsagent.agents.api_agent import APIAgent

    agent = APIAgent()
    res = await agent.execute(_task("api_agent", "调用接口"))
    assert res.success is False
    assert "缺少 API URL" in (res.error or "")


@pytest.mark.asyncio
async def test_data_clean_agent_entry_covered_without_dataset():
    from marsagent.agents.data_clean_agent import DataCleanAgent

    agent = DataCleanAgent()
    res = await agent.execute(_task("data_clean_agent", "清洗数据", context={}))
    assert res.success is False
    assert "没有收到需要清洗的数据" in (res.error or "")


@pytest.mark.asyncio
async def test_report_agent_entry_covered(tmp_path: Path):
    from marsagent.agents.report_agent import ReportAgent

    agent = ReportAgent()
    fake_sections = [{"title": "结论", "content": "测试章节", "table": None, "chart_image": None}]
    with patch("marsagent.agents.report_agent.REPORT_DIR", tmp_path), \
         patch.object(ReportAgent, "_generate_report_content", return_value=("测试摘要", fake_sections)):
        res = await agent.execute(_task("report_agent", "生成测试报告", parameters={"format": "html"}, context={}))
    assert res.success is True
    assert "报告已生成" in (res.summary or "")
    assert any(p.name.endswith(".md") for p in tmp_path.iterdir())


@pytest.mark.asyncio
async def test_notification_agent_entry_covered_without_recipients():
    from marsagent.agents.notification_agent import NotificationAgent

    agent = NotificationAgent()
    res = await agent.execute(_task("notification_agent", "发送通知", parameters={"channel": "email"}))
    assert res.success is False
    assert "收件人" in ((res.error or "") + (res.summary or ""))


@pytest.mark.asyncio
async def test_apaas_agent_entry_covered_without_systems():
    from marsagent.agents.apaas_agent import APaaSAgent

    agent = APaaSAgent()
    with patch("marsagent.agents.apaas_agent._get_apaas_systems", return_value={}):
        res = await agent.execute(_task("apaas_agent", "查询业务数据"))
    assert res.success is False
    assert "没有配置任何 aPaaS 系统" in (res.error or "")


@pytest.mark.asyncio
async def test_openclaw_agent_entry_covered_without_systems():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[]):
        res = await agent.execute(_task("openclaw_agent", "调用 openclaw"))
    assert res.success is False
    assert "没有可用的 OpenClaw 系统" in (res.error or "")


@pytest.mark.asyncio
async def test_openclaw_agent_requires_confirmation_gate():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    fake_system = SimpleNamespace(id="oc1", name="OpenClaw-1", enabled=True)
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[fake_system]):
        res = await agent.execute(
            _task(
                "openclaw_agent",
                "执行高风险动作",
                parameters={"system_id": "oc1", "requires_confirmation": True},
            )
        )
    assert res.success is True
    assert "需要人工确认" in (res.summary or "")
    assert bool((res.metadata or {}).get("requires_confirmation")) is True


@pytest.mark.asyncio
async def test_openclaw_agent_auto_select_skill_from_catalog():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    fake_system = SimpleNamespace(
        id="oc1",
        name="OpenClaw-1",
        enabled=True,
        skills_catalog=[
            {"name": "query_sales", "description": "查询销售数据", "requires_confirmation": False},
            {"name": "approve_payment", "description": "付款审批", "requires_confirmation": True},
        ],
    )
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[fake_system]), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.get_system", return_value=fake_system), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {"status_code": 200, "request_path": "/api/v1/skills/query_sales/invoke", "data": {"ok": True}}
        res = await agent.execute(
            _task(
                "openclaw_agent",
                "请帮我执行 query_sales 并返回本月汇总",
                parameters={"system_id": "oc1"},
            )
        )
    assert res.success is True
    assert (res.metadata or {}).get("skill_name") == "query_sales"
    called_kwargs = mock_call.await_args.kwargs
    assert called_kwargs.get("skill_name") == "query_sales"


@pytest.mark.asyncio
async def test_openclaw_agent_skill_catalog_requires_confirmation():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    fake_system = SimpleNamespace(
        id="oc1",
        name="OpenClaw-1",
        enabled=True,
        skills_catalog=[{"name": "approve_payment", "description": "付款审批", "requires_confirmation": True}],
    )
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[fake_system]), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.get_system", return_value=fake_system):
        res = await agent.execute(
            _task(
                "openclaw_agent",
                "执行 approve_payment 流程",
                parameters={"system_id": "oc1"},
            )
        )
    assert res.success is True
    assert bool((res.metadata or {}).get("requires_confirmation")) is True
