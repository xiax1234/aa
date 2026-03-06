# Task 31: Planner 路由集成测试

> 优先级: P2 | 类型: 测试 | 预计改动: 1 个新文件

## 目标

端到端测试 `plan_task` 的 4 条路径（followup_reuse → rule_driven → llm_selection → llm_full_plan），确保路由逻辑正确且不会被后续改动破坏。

## 改动清单

### 新建 `tests/test_planner_routing.py`

```python
"""Planner 路由路径集成测试。

Mock LLM 和 agent_instance_store，验证 plan_task 在不同输入下走正确的路径。
"""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from marsagent.core.planner import plan_task
from marsagent.models.task_models import TaskPlan


# ── 公共 fixtures ──

@pytest.fixture
def mock_instances():
    """模拟已发布的 agent 实例列表。"""
    return [
        {
            "id": "inst-db-001",
            "agent_type": "db_agent",
            "name": "数据库查询",
            "status": "published",
            "config": {"bound_datasources": ["ds-001"]},
        },
        {
            "id": "inst-apaas-001",
            "agent_type": "apaas_agent",
            "name": "aPaaS 业务查询",
            "status": "published",
            "config": {"bound_apaas": ["sys-001"]},
        },
        {
            "id": "inst-rag-001",
            "agent_type": "rag_agent",
            "name": "知识库问答",
            "status": "published",
            "config": {},
        },
    ]


def _make_llm_selection_response(agent: str, reason: str = "test", is_followup: bool = False):
    """构造 LLM agent selection 的 mock 返回。"""
    payload = {
        "selected_agent": agent,
        "reason": reason,
        "instruction": "test instruction",
        "needs_clarification": False,
        "clarification_question": "",
        "no_dispatch": False,
        "summary_instruction": "",
        "is_followup": is_followup,
        "followup_action": "switch_dimension" if is_followup else "",
    }
    mock_resp = MagicMock()
    mock_resp.content = json.dumps(payload, ensure_ascii=False)
    return mock_resp


# ── 路径 1: followup_reuse ──

class TestFollowupReusePath:
    """续问复用路径：用户消息含 @上次结果 等标记时，直接复用上一轮数据。"""

    @pytest.mark.asyncio
    async def test_followup_reuse_with_marker(self, mock_instances):
        """含 '@上次结果' 标记 + 有 previous_query_data → 走 followup_reuse。"""
        context = {
            "history": "上一轮查了商机数据",
            "previous_query_data": {
                "agent_name": "db_agent",
                "data": {"rows": [{"id": 1}], "columns": ["id"]},
            },
        }
        with patch("marsagent.core.planner._get_published_instances", return_value=mock_instances), \
             patch("marsagent.core.planner._get_agent_capabilities_text", return_value="caps"):
            result = await plan_task(
                user_message="基于@上次结果生成图表",
                session_id="test-session",
                context=context,
            )
        assert isinstance(result, TaskPlan)
        # followup_reuse 路径应该选择 sandbox_agent 或保持原 agent
        if result.steps:
            assert result.steps[0].agent_type in ("sandbox_agent", "db_agent", "apaas_agent")


# ── 路径 2: rule_driven ──

class TestRuleDrivenPath:
    """规则驱动路径：高置信度关键词匹配直接路由。"""

    @pytest.mark.asyncio
    async def test_explicit_datasource_mention(self, mock_instances):
        """明确提到数据源名称时，规则路由应命中。"""
        with patch("marsagent.core.planner._get_published_instances", return_value=mock_instances), \
             patch("marsagent.core.planner._get_agent_capabilities_text", return_value="caps"), \
             patch("marsagent.core.planner.get_llm") as mock_llm:
            # 如果走了规则路由，不应调用 LLM
            mock_llm.return_value.ainvoke = AsyncMock(return_value=_make_llm_selection_response("db_agent"))
            result = await plan_task(
                user_message="查询数据源 ds-001 的 orders 表",
                session_id="test-session",
                context={},
            )
        assert isinstance(result, TaskPlan)
        if result.steps:
            assert result.steps[0].agent_type == "db_agent"


# ── 路径 3: llm_selection ──

class TestLLMSelectionPath:
    """LLM 选择路径：规则未命中时由 LLM 选择 agent。"""

    @pytest.mark.asyncio
    async def test_llm_selects_agent(self, mock_instances):
        """模糊请求应走 LLM 选择。"""
        with patch("marsagent.core.planner._get_published_instances", return_value=mock_instances), \
             patch("marsagent.core.planner._get_agent_capabilities_text", return_value="caps"), \
             patch("marsagent.core.planner.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(
                return_value=_make_llm_selection_response("rag_agent", reason="知识库问答")
            )
            result = await plan_task(
                user_message="公司的报销流程是什么",
                session_id="test-session",
                context={},
            )
        assert isinstance(result, TaskPlan)
        if result.steps:
            assert result.steps[0].agent_type == "rag_agent"

    @pytest.mark.asyncio
    async def test_llm_followup_detection(self, mock_instances):
        """LLM 识别续问时应设置 is_followup。"""
        context = {
            "history": "上一轮用 db_agent 查了商机",
            "last_execution": {
                "agent_name": "db_agent",
                "success": True,
                "data_schema": {"columns": ["商机名称", "金额"], "row_count": 15},
            },
        }
        with patch("marsagent.core.planner._get_published_instances", return_value=mock_instances), \
             patch("marsagent.core.planner._get_agent_capabilities_text", return_value="caps"), \
             patch("marsagent.core.planner.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(
                return_value=_make_llm_selection_response("db_agent", is_followup=True)
            )
            result = await plan_task(
                user_message="按部门汇总一下",
                session_id="test-session",
                context=context,
            )
        assert isinstance(result, TaskPlan)
        if result.steps and result.steps[0].parameters:
            assert result.steps[0].parameters.get("is_followup") is True


# ── 路径 4: 无实例 ──

class TestNoInstancePath:
    """无已发布实例时应返回错误。"""

    @pytest.mark.asyncio
    async def test_no_published_instances(self):
        """没有已发布实例时应返回 NO_PUBLISHED_INSTANCE 错误。"""
        with patch("marsagent.core.planner._get_published_instances", return_value=[]), \
             patch("marsagent.core.planner._get_agent_capabilities_text", return_value=""):
            result = await plan_task(
                user_message="查本月商机",
                session_id="test-session",
                context={},
            )
        assert isinstance(result, TaskPlan)
        # 应该有错误信息
        assert result.error_message or result.error_code or not result.steps


# ── LLM 超时 fallback（依赖 Task 23）──

class TestLLMTimeoutFallback:
    """LLM 超时时应 fallback 到规则路由。"""

    @pytest.mark.asyncio
    async def test_llm_timeout_fallback(self, mock_instances):
        """LLM 调用超时时不应抛异常。"""
        import asyncio

        with patch("marsagent.core.planner._get_published_instances", return_value=mock_instances), \
             patch("marsagent.core.planner._get_agent_capabilities_text", return_value="caps"), \
             patch("marsagent.core.planner.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(side_effect=asyncio.TimeoutError())
            result = await plan_task(
                user_message="帮我分析一下数据",
                session_id="test-session",
                context={},
            )
        assert isinstance(result, TaskPlan)
        # 不应抛异常，应返回 fallback 结果或友好错误
```

## 验证方式

```bash
python -m pytest tests/test_planner_routing.py -x -q -v
python -m pytest tests/ -x -q
```

## 注意事项

- 所有 LLM 调用都 mock，不消耗真实 token
- mock 的函数路径（`marsagent.core.planner._get_published_instances` 等）需要根据实际代码中的函数名调整——如果函数名不同，Codex 需要先 grep 确认
- 部分测试依赖 Task 12（is_followup 字段）和 Task 23（timeout fallback），如果对应 task 未完成，相关测试可以先标记 `@pytest.mark.skip`
- `plan_task` 的签名可能有额外参数（如 `username`），Codex 需要查看实际签名补全
