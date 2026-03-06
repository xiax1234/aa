"""Agent 续问相关逻辑单元测试。"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestDbAgentReflectAndFix:
    @pytest.mark.asyncio
    async def test_returns_fixed_sql(self) -> None:
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        mock_response = MagicMock()
        mock_response.content = "SELECT invoice_date, amount FROM invoices WHERE YEAR(invoice_date)=2026"

        with patch("marsagent.agents.db_agent.get_llm") as mock_get_llm:
            mock_get_llm.return_value.ainvoke = AsyncMock(return_value=mock_response)
            fixed = await agent._reflect_and_fix_sql(
                original_sql="SELECT invoiceDate, amount FROM invoices WHERE YEAR(invoiceDate)=2026",
                error_message="Unknown column 'invoiceDate'",
                schema_text="CREATE TABLE invoices (invoice_date DATE, amount DECIMAL(10,2));",
                instruction="查 2026 发票",
            )

        assert fixed is not None
        assert "SELECT" in fixed.upper()
        assert "invoice_date" in fixed

    @pytest.mark.asyncio
    async def test_returns_none_on_same_sql(self) -> None:
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        original = "SELECT * FROM t WHERE x = 1"
        mock_response = MagicMock()
        mock_response.content = original

        with patch("marsagent.agents.db_agent.get_llm") as mock_get_llm:
            mock_get_llm.return_value.ainvoke = AsyncMock(return_value=mock_response)
            fixed = await agent._reflect_and_fix_sql(
                original_sql=original,
                error_message="some error",
                schema_text="CREATE TABLE t (x INT)",
                instruction="查数据",
            )

        assert fixed is None

    @pytest.mark.asyncio
    async def test_returns_none_on_llm_error(self) -> None:
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        with patch("marsagent.agents.db_agent.get_llm") as mock_get_llm:
            mock_get_llm.return_value.ainvoke = AsyncMock(side_effect=Exception("llm down"))
            fixed = await agent._reflect_and_fix_sql(
                original_sql="SELECT * FROM t",
                error_message="error",
                schema_text="schema",
                instruction="查数据",
            )

        assert fixed is None

    @pytest.mark.asyncio
    async def test_returns_none_on_non_select(self) -> None:
        from marsagent.agents.db_agent import DBAgent

        agent = DBAgent()
        mock_response = MagicMock()
        mock_response.content = "I cannot fix this SQL"

        with patch("marsagent.agents.db_agent.get_llm") as mock_get_llm:
            mock_get_llm.return_value.ainvoke = AsyncMock(return_value=mock_response)
            fixed = await agent._reflect_and_fix_sql(
                original_sql="SELECT * FROM t",
                error_message="error",
                schema_text="schema",
                instruction="查数据",
            )

        assert fixed is None


class TestPlannerFollowupFields:
    def test_model_has_followup_fields(self) -> None:
        from marsagent.core.planner import PlannerSelectionRaw

        sel = PlannerSelectionRaw(
            selected_agent="inst-1",
            reason="test",
            is_followup=True,
            followup_action="switch_dimension",
        )
        assert sel.is_followup is True
        assert sel.followup_action == "switch_dimension"

    def test_default_values(self) -> None:
        from marsagent.core.planner import PlannerSelectionRaw

        sel = PlannerSelectionRaw()
        assert sel.is_followup is False
        assert sel.followup_action == ""
