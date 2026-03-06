from marsagent.core.planner_utils import (
    _available_sources_from_instances,
    _extract_structured_fields,
    _has_breakout_signal,
    _needs_conflict_clarification,
)


def test_extract_structured_fields_month_and_business_line() -> None:
    fields = _extract_structured_fields("请查2026-02 aPaaS业务线收入")
    assert fields["month"] == "2026-02"
    assert fields["start_date"] == "2026-02-01"
    assert fields["business_line"] == "aPaaS业务线"


def test_available_sources_from_instances_maps_agent_types() -> None:
    instances = [
        {"agent_type": "db_agent"},
        {"agent_type": "apaas_agent"},
        {"agent_type": "rag_agent"},
        {"agent_type": "browser_agent"},
        {"agent_type": "lowcode_builder_agent"},
    ]
    sources = _available_sources_from_instances(instances)
    assert set(["db", "excel", "apaas", "rag", "browser", "lowcode"]).issubset(set(sources))


def test_conflict_clarification_signal() -> None:
    text = "基于上面的数据分析一下，但切换数据源到新系统重查"
    assert _has_breakout_signal(text)
    assert _needs_conflict_clarification(text)
