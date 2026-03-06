"""Critical-path smoke tests for release gate.

Covers: chat entry → plan → agent → result; system health; capabilities;
DB agent path; MCP agent path; aPaaS agent path.
Run in CI or locally: pytest tests/smoke -m smoke -v
"""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.smoke
class TestSmokeChatPlanAgentResult:
    """Smoke: 对话入口 → 编排 → 单 agent 执行 → 结果返回."""

    def test_chat_entry_to_response(self, client):
        """POST /api/v1/chat returns 200 and valid response shape (orchestrator path)."""
        with patch("marsagent.routers.chat.trace_store.save"), patch(
            "marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock
        ) as mock_orch:
            mock_orch.return_value = {
                "response": "Smoke reply.",
                "trace_id": "smoke_trace_001",
                "error_code": None,
                "replan_count": 0,
                "final_source": "db_agent",
                "charts": [],
                "attachments": [],
                "intent": "query",
                "execution_steps": [{"phase": "execute", "title": "DB 查询"}],
                "agent_results": {"db_agent": {"success": True, "data": {}}},
            }
            resp = client.post(
                "/api/v1/chat",
                json={"message": "查询销售总额", "session_id": "smoke_session"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["session_id"] == "smoke_session"
        assert "response" in data
        assert data["trace_id"] == "smoke_trace_001"
        assert "execution_steps" in data


@pytest.mark.smoke
class TestSmokeSystemReadiness:
    """Smoke: 系统健康与能力发现."""

    def test_health_ready(self, client):
        """GET /api/v1/system/health returns healthy."""
        resp = client.get("/api/v1/system/health")
        assert resp.status_code == 200
        assert resp.json().get("status") == "healthy"

    def test_capabilities_discovery(self, client):
        """GET /api/v1/system/capabilities returns datasources, mcp, apaas, browser, openclaw."""
        resp = client.get("/api/v1/system/capabilities")
        assert resp.status_code == 200
        data = resp.json()
        for key in ("datasources", "mcp_services", "browser_systems", "openclaw_systems"):
            assert key in data


@pytest.mark.smoke
class TestSmokeDbAgentPath:
    """Smoke: DB 查询能力路径 (agent-type bindings)."""

    def test_db_agent_allowed_bindings(self, client):
        """GET db_agent allowed-bindings returns bound_datasources."""
        resp = client.get("/api/v1/agent-types/db_agent/allowed-bindings")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("agent_type") == "db_agent"
        assert "bound_datasources" in data.get("allowed_bindings", [])


@pytest.mark.smoke
class TestSmokeMcpPath:
    """Smoke: MCP 调用能力路径."""

    def test_mcp_agent_allowed_bindings(self, client):
        """GET mcp_agent allowed-bindings returns bound_mcp."""
        resp = client.get("/api/v1/agent-types/mcp_agent/allowed-bindings")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("agent_type") == "mcp_agent"
        assert "bound_mcp" in data.get("allowed_bindings", [])


@pytest.mark.smoke
class TestSmokeApaasPath:
    """Smoke: aPaaS 菜单/执行能力路径."""

    def test_apaas_agent_allowed_bindings(self, client):
        """GET apaas_agent allowed-bindings returns bound_apaas / bound_apaas_menus / bound_skills."""
        resp = client.get("/api/v1/agent-types/apaas_agent/allowed-bindings")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("agent_type") == "apaas_agent"
        allowed = set(data.get("allowed_bindings", []))
        assert allowed & {"bound_apaas", "bound_apaas_menus", "bound_skills"}
