from __future__ import annotations

from datetime import date
from unittest.mock import patch

from marsagent.agents.apaas_agent import APaaSAgent


def test_split_keywords_handles_combined_cn() -> None:
    assert APaaSAgent._split_keywords(["商机、项目收入管理的数据"]) == ["商机", "项目收入管理"]


def test_guess_keywords_from_instruction() -> None:
    text = "帮我查一下系统中的商机数据和项目收入管理的数据，分析一下aPaaS业务线今年的情况"
    keys = APaaSAgent._guess_menu_keywords_from_instruction(text)
    # order may vary slightly, but should include these signals
    assert "商机" in keys
    assert any(k in keys for k in ("项目收入管理", "项目金额"))
    # 仅在明确报表/统计语境下才提取“业务线报表”，避免菜单误派发
    assert not any("业务线" in k for k in keys)


def test_guess_keywords_from_instruction_prefers_todo_menu() -> None:
    text = "查询2026-02 aPaaS业务线我的待办前10条并统计状态"
    keys = APaaSAgent._guess_menu_keywords_from_instruction(text)
    assert "我的待办" in keys


def test_resolve_menu_suggestions_prefers_related_candidates() -> None:
    # Minimal menu tree resembling the screenshot's list.
    menus = [
        {"id": "m1", "menuName": "商机金额明细", "menuType": "MODEL", "formId": "f1"},
        {"id": "m2", "menuName": "项目过程管理", "menuType": "MODEL", "formId": "f2"},
        {"id": "m3", "menuName": "aPaaS业务线报表", "menuType": "MODEL", "formId": "f3"},
    ]
    resolved, missing, suggestions = APaaSAgent._resolve_menus_from_keywords(
        menus,
        ["商机", "项目收入管理", "业务线报表"],
    )
    assert not missing
    names = [m["menuName"] for _, m in resolved]
    assert "商机金额明细" in names
    assert "aPaaS业务线报表" in names
    # 项目收入管理没有精确菜单时，至少要落到项目相关菜单
    assert any("项目" in n for n in names)
    assert suggestions["商机"][0] == "商机金额明细"


def test_apply_allowed_menu_scope_filters_by_id_name_form() -> None:
    menus = [
        {"id": "m1", "menuName": "商机金额明细", "menuType": "MODEL", "formId": "f1"},
        {"id": "m2", "menuName": "商机管理", "menuType": "MODEL", "formId": "f2"},
        {"id": "m3", "menuName": "项目收入管理", "menuType": "MODEL", "formId": "f3"},
    ]
    allowed = [
        {"id": "m2", "menuName": "商机管理", "formId": "f2"},
        {"menuName": "项目收入管理"},
    ]
    scoped = APaaSAgent._apply_allowed_menu_scope(menus, allowed)
    names = [m["menuName"] for m in scoped]
    assert "商机管理" in names
    assert "项目收入管理" in names
    assert "商机金额明细" not in names


def test_menu_confirmation_needed_when_specific_term_not_matched() -> None:
    resolved = [("商机管理", {"menuName": "商机金额明细"})]
    suggestions = {"商机管理": ["商机金额明细", "商机管理"]}
    assert APaaSAgent._is_menu_confirmation_needed(
        instruction="查询商机管理的数据",
        explicit_menu="",
        resolved=resolved,
        suggestions=suggestions,
    )


def test_extract_explicit_menu_hint_supports_normal_query_template() -> None:
    text = "在aPaaS系统中查询「商机管理」菜单，仅返回业务线=aPaaS业务线。"
    assert APaaSAgent._extract_explicit_menu_hint(text) == "商机管理"


def test_extract_year_month_hint_supports_relative_month_words() -> None:
    with patch("marsagent.agents.apaas_agent.date") as mock_date:
        mock_date.today.return_value = date(2026, 2, 17)
        mock_date.side_effect = lambda *args, **kwargs: date(*args, **kwargs)

        assert APaaSAgent._extract_year_month_hint("查询本月预计开票") == (2026, 2)
        assert APaaSAgent._extract_year_month_hint("查询这个月预计开票") == (2026, 2)
        assert APaaSAgent._extract_year_month_hint("查询上个月预计开票") == (2026, 1)
        assert APaaSAgent._extract_year_month_hint("查询下个月预计开票") == (2026, 3)


def test_followup_dimension_analysis_detection() -> None:
    assert APaaSAgent._is_followup_dimension_analysis_request("按照AC归属团队做个分析") is True
    assert APaaSAgent._is_followup_dimension_analysis_request("重新查询项目收入管理并分析") is False


def test_followup_dimension_hint_extract() -> None:
    assert APaaSAgent._extract_followup_dimension_hint("按照AC归属团队做个分析") == "AC归属团队"


def test_invoice_semantic_guard_for_issued_mode() -> None:
    rows = [
        {"付款状态": "已开票", "项目": "A"},
        {"付款状态": "未开票", "项目": "B"},
        {"付款状态": "待开票", "项目": "C"},
    ]
    out, desc = APaaSAgent._apply_invoice_semantic_guard(rows, "issued")
    assert len(out) == 1
    assert out[0]["项目"] == "A"
    assert "剔除2条" in desc


def test_invoice_semantic_guard_for_planned_mode() -> None:
    rows = [
        {"付款状态": "预计开票", "项目": "A"},
        {"付款状态": "未开票", "项目": "B"},
        {"付款状态": "已开票", "项目": "C"},
        {"项目": "D"},  # 无状态字段应保留
    ]
    out, desc = APaaSAgent._apply_invoice_semantic_guard(rows, "planned", instruction="查2月预计开票清单")
    assert len(out) == 4
    assert {x["项目"] for x in out} == {"A", "B", "C", "D"}
    assert "通过" in desc


def test_invoice_semantic_guard_for_planned_pending_query() -> None:
    rows = [
        {"付款状态": "预计开票", "项目": "A"},
        {"付款状态": "未开票", "项目": "B"},
        {"付款状态": "已开票", "项目": "C"},
    ]
    out, desc = APaaSAgent._apply_invoice_semantic_guard(rows, "planned", instruction="查2月待开票清单")
    assert len(out) == 2
    assert {x["项目"] for x in out} == {"A", "B"}
    assert "剔除1条" in desc


def test_followup_dimension_request_should_allow_colloquial_query_word() -> None:
    assert APaaSAgent._is_followup_dimension_analysis_request("帮我查按客户经理分析金额") is True


def test_followup_reuse_analysis_supports_filter_and_topn_amount_rank() -> None:
    previous_menus = [
        {
            "menu": "项目收入管理",
            "rows": [
                {"客户经理": "张三", "付款状态": "未开票", "阶段金额": "100"},
                {"客户经理": "李四", "付款状态": "未开票", "阶段金额": "200"},
                {"客户经理": "张三", "付款状态": "已开票", "阶段金额": "300"},
            ],
        }
    ]

    result = APaaSAgent._analyze_previous_rows_by_dimension(
        "按客户经理分析未开票金额Top1",
        previous_menus,
        system_name="aPaaS业务线",
    )
    assert result is not None
    assert result.success is True
    assert "筛选条件" in (result.summary or "")
    data = result.data or {}
    rows = data.get("rows") if isinstance(data, dict) else []
    assert isinstance(rows, list)
    assert len(rows) == 1
    assert rows[0].get("客户经理") == "李四"


def test_invoice_question_detection_should_ignore_planner_keyword_noise() -> None:
    text = (
        "帮我查一下项目收入管理中aPaaS业务线的2月份预计开票的有哪些？"
        "（需求关键词：商机管理、项目收入管理、金额）"
    )
    assert APaaSAgent._is_invoice_plan_question(text) is True


def test_invoice_menu_should_skip_confirmation_when_project_income_already_resolved() -> None:
    noisy_instruction = (
        "帮我查一下项目收入管理中aPaaS业务线的2月份预计开票的有哪些？"
        "（需求关键词：商机管理、项目收入管理、金额）"
    )
    resolved = [("项目收入管理", {"menuName": "项目收入管理"})]
    suggestions = {
        "项目收入管理": ["项目收入管理", "商机管理"],
    }
    assert APaaSAgent._is_menu_confirmation_needed(
        instruction=noisy_instruction,
        explicit_menu="",
        resolved=resolved,
        suggestions=suggestions,
    ) is True
    assert APaaSAgent._should_skip_menu_confirmation(noisy_instruction, resolved) is True
