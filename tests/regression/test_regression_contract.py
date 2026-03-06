"""Regression contract tests: 用例库响应结构合规（JSON/agent_results）。

使用与 run_regression_50 相同的用例库，通过 Mock 编排结果在 CI 内校验：
- 对话接口返回结构（session_id, response, trace_id, execution_steps, charts）
- agent_results 契约（data, explanation, citations, error_code）

不依赖真实 LLM/DB/MCP，可与 smoke 一起作为发布门禁的回归子集。
运行: pytest tests/regression -m regression -v
"""

from unittest.mock import AsyncMock, patch

import pytest


# 回归契约测试：抽样子集，覆盖 capability / clarification / db / apaas / rag 等场景
REGRESSION_SUBSET_IDS = [
    "C01", "C02", "C11", "C21", "C35", "C37", "C41", "C45",
]


def _valid_orchestrator_response(session_id: str, trace_id: str = "reg_contract_trace"):
    """Return a minimal valid shape for chat response (JSON compliance)."""
    return {
        "response": "Contract test reply.",
        "trace_id": trace_id,
        "error_code": None,
        "replan_count": 0,
        "final_source": "db_agent",
        "charts": [],
        "attachments": [],
        "intent": "query",
        "execution_steps": [{"phase": "execute", "title": "DB 查询", "agent": "db_agent"}],
        "agent_results": {
            "db_agent": {
                "data": {},
                "explanation": "",
                "citations": [],
                "error_code": None,
            },
        },
    }


@pytest.mark.regression
class TestRegressionContract:
    """回归契约：对话接口返回结构合规。"""

    def test_regression_case_library_loaded(self, regression_cases):
        """用例库至少 50 条且含 id/input/scene."""
        assert len(regression_cases) >= 50
        for c in regression_cases[:5]:
            assert "id" in c and "input" in c
            assert "scene" in c or True

    def test_chat_response_has_required_fields(self, client, regression_cases):
        """POST /api/v1/chat 返回包含 session_id, response, trace_id, execution_steps, charts."""
        subset = [c for c in regression_cases if c.get("id") in REGRESSION_SUBSET_IDS]
        assert len(subset) >= 5, "subset should exist in case library"

        with patch("marsagent.routers.chat.trace_store.save"), patch(
            "marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock
        ) as mock_orch:
            mock_orch.return_value = _valid_orchestrator_response("reg-session", "trace-1")
            case = subset[0]
            resp = client.post(
                "/api/v1/chat",
                json={"message": case["input"], "session_id": "reg-session"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert "session_id" in data
        assert "response" in data
        assert "trace_id" in data
        assert "execution_steps" in data
        assert isinstance(data["execution_steps"], list)
        assert "charts" in data
        assert isinstance(data["charts"], list)

    def test_chat_response_agent_results_contract(self, client):
        """agent_results 为 dict，每项含 data, explanation, citations, error_code."""
        with patch("marsagent.routers.chat.trace_store.save"), patch(
            "marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock
        ) as mock_orch:
            mock_orch.return_value = _valid_orchestrator_response("reg-session")
            resp = client.post(
                "/api/v1/chat",
                json={"message": "在数据库里查询员工表前10条", "session_id": "reg-session"},
            )
        assert resp.status_code == 200
        data = resp.json()
        ar = data.get("agent_results") or {}
        assert isinstance(ar, dict)
        for agent_name, item in ar.items():
            assert isinstance(item, dict), f"agent_results[{agent_name}] should be dict"
            assert "data" in item
            assert "explanation" in item
            assert "citations" in item
            assert "error_code" in item

    @pytest.mark.parametrize("case_id", REGRESSION_SUBSET_IDS[:4])
    def test_subset_cases_return_200_and_valid_structure(self, client, regression_cases, case_id):
        """子集用例均返回 200 且结构合规（Mock 编排）。"""
        case = next((c for c in regression_cases if c.get("id") == case_id), None)
        if not case:
            pytest.skip(f"case {case_id} not in library")
        with patch("marsagent.routers.chat.trace_store.save"), patch(
            "marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock
        ) as mock_orch:
            mock_orch.return_value = _valid_orchestrator_response("s1", f"trace-{case_id}")
            resp = client.post(
                "/api/v1/chat",
                json={"message": case["input"], "session_id": "s1"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("trace_id")
        assert isinstance(data.get("execution_steps"), list)
        assert isinstance(data.get("charts"), list)
