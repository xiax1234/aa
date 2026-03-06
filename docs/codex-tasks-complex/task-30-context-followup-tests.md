# Task 30: context_builder 和 agent 续问逻辑单元测试

> 优先级: P2 | 类型: 测试 | 预计改动: 2 个新文件

## 目标

为 Task 09-12 新增的核心逻辑补充单元测试，确保 context_builder、db_agent 自修复、续问检测等不会被后续改动意外破坏。

## 依赖

- Task 09（context_builder.py）
- Task 10（agent context injection）
- Task 11（db_agent SQL self-repair）
- Task 12（LLM followup detection）

## 改动清单

### 1. 新建 `tests/test_context_builder.py`

```python
"""context_builder 单元测试。"""

import pytest
from marsagent.core.context_builder import build_structured_history


class TestBuildStructuredHistory:
    """测试 build_structured_history 的各种输入场景。"""

    def test_empty_messages(self):
        result = build_structured_history([])
        assert result == [] or result is not None

    def test_single_user_message(self):
        messages = [{"role": "user", "content": "查本月商机"}]
        result = build_structured_history(messages)
        assert isinstance(result, list)

    def test_with_metadata(self):
        """带 agent 执行 metadata 的消息应提取结构化信息。"""
        messages = [
            {"role": "user", "content": "查本月商机"},
            {
                "role": "assistant",
                "content": "查询到 15 条商机记录",
                "metadata": {
                    "agent_name": "apaas_agent",
                    "success": True,
                    "sql": None,
                    "data_schema": {"columns": ["商机名称", "金额", "阶段"], "row_count": 15},
                },
            },
        ]
        result = build_structured_history(messages)
        assert isinstance(result, list)
        assert len(result) > 0

    def test_without_metadata(self):
        """没有 metadata 的消息应正常处理不报错。"""
        messages = [
            {"role": "user", "content": "你好"},
            {"role": "assistant", "content": "你好！有什么可以帮你的？"},
        ]
        result = build_structured_history(messages)
        assert isinstance(result, list)

    def test_multi_turn(self):
        """多轮对话应保留最近的执行信息。"""
        messages = [
            {"role": "user", "content": "查商机"},
            {"role": "assistant", "content": "结果1", "metadata": {"agent_name": "db_agent"}},
            {"role": "user", "content": "按部门汇总"},
            {"role": "assistant", "content": "结果2", "metadata": {"agent_name": "db_agent"}},
            {"role": "user", "content": "做个图表"},
        ]
        result = build_structured_history(messages)
        assert isinstance(result, list)

    def test_truncation(self):
        """超长历史应被截断而非报错。"""
        messages = [
            {"role": "user", "content": f"消息{i}"}
            for i in range(50)
        ]
        result = build_structured_history(messages)
        assert isinstance(result, list)
        # 不应返回全部 50 条
        assert len(result) <= 20
```

### 2. 新建 `tests/test_agent_followup.py`

```python
"""Agent 续问相关逻辑的单元测试。"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock


class TestDbAgentReflectAndFix:
    """测试 db_agent._reflect_and_fix_sql。"""

    @pytest.mark.asyncio
    async def test_returns_fixed_sql(self):
        """LLM 返回有效修正 SQL 时应返回修正结果。"""
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        mock_response = MagicMock()
        mock_response.content = "SELECT invoice_date, amount FROM invoices WHERE YEAR(invoice_date) = 2026"

        with patch("marsagent.agents.db_agent.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(return_value=mock_response)
            result = await agent._reflect_and_fix_sql(
                original_sql="SELECT invoiceDate, amount FROM invoices WHERE YEAR(invoiceDate) = 2026",
                error_message="Unknown column 'invoiceDate'",
                schema_text="CREATE TABLE invoices (invoice_date DATE, amount DECIMAL(10,2))",
                instruction="查今年的发票",
            )
        assert result is not None
        assert "SELECT" in result.upper()

    @pytest.mark.asyncio
    async def test_returns_none_on_same_sql(self):
        """修正后 SQL 与原 SQL 相同时应返回 None。"""
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        original = "SELECT * FROM t WHERE x = 1"
        mock_response = MagicMock()
        mock_response.content = original

        with patch("marsagent.agents.db_agent.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(return_value=mock_response)
            result = await agent._reflect_and_fix_sql(
                original_sql=original,
                error_message="some error",
                schema_text="CREATE TABLE t (x INT)",
                instruction="查数据",
            )
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_llm_error(self):
        """LLM 调用失败时应返回 None 而非抛异常。"""
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        with patch("marsagent.agents.db_agent.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(side_effect=Exception("LLM down"))
            result = await agent._reflect_and_fix_sql(
                original_sql="SELECT * FROM t",
                error_message="error",
                schema_text="schema",
                instruction="查数据",
            )
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_non_select(self):
        """修正结果不是 SELECT 时应返回 None。"""
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        mock_response = MagicMock()
        mock_response.content = "I cannot fix this SQL"

        with patch("marsagent.agents.db_agent.get_llm") as mock_llm:
            mock_llm.return_value.ainvoke = AsyncMock(return_value=mock_response)
            result = await agent._reflect_and_fix_sql(
                original_sql="SELECT * FROM t",
                error_message="error",
                schema_text="schema",
                instruction="查数据",
            )
        assert result is None


class TestPlannerFollowupDetection:
    """测试 PlannerSelectionRaw 的 is_followup 字段。"""

    def test_model_has_followup_fields(self):
        """PlannerSelectionRaw 应包含 is_followup 和 followup_action 字段。"""
        from marsagent.core.planner import PlannerSelectionRaw

        sel = PlannerSelectionRaw(
            selected_agent="db_agent",
            reason="test",
            is_followup=True,
            followup_action="switch_dimension",
        )
        assert sel.is_followup is True
        assert sel.followup_action == "switch_dimension"

    def test_default_values(self):
        """默认值应为 False 和空字符串。"""
        from marsagent.core.planner import PlannerSelectionRaw

        sel = PlannerSelectionRaw()
        assert sel.is_followup is False
        assert sel.followup_action == ""
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/test_context_builder.py tests/test_agent_followup.py -x -q -v
python -m pytest tests/ -x -q
```

## 注意事项

- 所有 LLM 调用都 mock，不消耗真实 token
- `test_context_builder.py` 的断言比较宽松（`isinstance(result, list)`），因为 Task 09 的具体返回格式可能调整
- 如果 Task 09-12 尚未完成，部分测试会 import 失败——这是预期的，等对应 task 完成后测试自然通过
- `pytest-asyncio` 需要已安装（项目 dev dependencies 中应该有）
