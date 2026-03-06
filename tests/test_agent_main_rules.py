import pytest

from marsagent.core.agent_main_rules import (
    _default_rules,
    check_agent_main_rules,
    normalize_agent_main_rules,
    validate_agent_main_rules,
)


def test_default_rules_validate_and_health_check() -> None:
    """内置默认规则应通过校验且健康检查无 error。"""
    rules = _default_rules()
    assert len(rules) >= 5
    validate_agent_main_rules(rules)
    warnings = check_agent_main_rules(rules)
    errors = [w for w in warnings if w.get("level") == "error"]
    assert not errors, f"default rules should have no errors: {errors}"


def test_default_rules_structure_and_ids() -> None:
    """默认规则应包含现网主要场景的 id 与 target_agent_type。"""
    rules = _default_rules()
    ids = {r.get("id") for r in rules if r.get("id")}
    assert "apaas_invoice_monthly_issued" in ids
    assert "apaas_invoice_monthly" in ids
    assert "apaas_opportunity_query" in ids
    assert "db_deterministic_table_query" in ids
    assert "rag_deterministic_qa" in ids
    assert "lowcode_crm_builder" in ids
    agents = {r.get("target_agent_type") for r in rules if r.get("target_agent_type")}
    assert "apaas_agent" in agents
    assert "db_agent" in agents
    assert "rag_agent" in agents
    assert "lowcode_builder_agent" in agents
    for r in rules:
        assert r.get("trigger_all_keywords"), f"rule {r.get('id')} should have trigger_all_keywords"
        assert r.get("instruction_template") is not None


def test_validate_agent_main_rules_detects_duplicate_id() -> None:
    rules = [
        {"id": "dup", "enabled": True, "intent": "i1", "target_agent_type": "apaas_agent", "trigger_all_keywords": ["a"]},
        {"id": "dup", "enabled": True, "intent": "i2", "target_agent_type": "db_agent", "trigger_all_keywords": ["b"]},
    ]
    with pytest.raises(ValueError):
        validate_agent_main_rules(rules)


def test_normalize_agent_main_rules_includes_new_fields() -> None:
    out = normalize_agent_main_rules(
        [{"id": "r1", "enabled": True, "intent": "i1", "target_agent_type": "apaas_agent", "trigger_all_keywords": ["a"]}]
    )
    assert out[0]["target_instance_id"] == ""
    assert isinstance(out[0]["trigger_examples"], list)
    assert 0.5 <= float(out[0]["semantic_threshold"]) <= 0.95
