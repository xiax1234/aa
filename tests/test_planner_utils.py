from marsagent.core.planner_utils import (
    _detect_apaas_business_line,
    _extract_month_window,
    _has_breakout_signal,
    _is_analysis_only_request,
    _is_follow_up_analysis_request,
    _match_rule,
    _rule_match_score,
)


def test_extract_month_window_explicit() -> None:
    result = _extract_month_window("2026年2月的数据")
    assert result is not None
    assert result[0] == "2026-02-01"


def test_detect_apaas_business_line() -> None:
    result = _detect_apaas_business_line("aPaaS业务线的收入")
    assert result == "aPaaS"


def test_is_follow_up_analysis() -> None:
    assert _is_follow_up_analysis_request("基于上面的结果再分析") is True
    assert _is_follow_up_analysis_request("查一下商机") is False


def test_is_analysis_only() -> None:
    assert _is_analysis_only_request("帮我分析一下趋势") is True


def test_has_breakout_signal() -> None:
    assert _has_breakout_signal("切换数据源重查") is True
    assert _has_breakout_signal("继续分析") is False


def test_match_rule_should_accept_colloquial_issued_invoice_phrase() -> None:
    rule = {
        "enabled": True,
        "trigger_all_keywords": ["apaas", "项目收入管理", "已开票"],
    }
    assert _match_rule(rule, "在aPaaS项目收入管理里查本月已经开票明细") is True


def test_rule_match_score_should_match_by_examples_when_keywords_missing() -> None:
    rule = {
        "enabled": True,
        "trigger_all_keywords": ["apaas", "项目收入管理", "已开票"],
        "trigger_examples": [
            "帮我查项目收入管理里本月已经开票的数据",
            "查询 aPaaS 项目收入管理 已开票 明细",
        ],
        "semantic_threshold": 0.55,
    }
    score = _rule_match_score(rule, "请给我项目收入管理本月已开发票的明细")
    assert score > 0
