from __future__ import annotations

from marsagent.core.routing_policy import normalize_skill_constraints, select_skill_with_policy


def test_normalize_skill_constraints_infers_write_mode() -> None:
    skill = {"id": "s1", "name": "新增客户", "operations": ["create"]}
    out = normalize_skill_constraints(skill)
    assert out["operation_mode"] == "write"
    assert "create" in out["intent_scope"]


def test_routing_policy_prefers_read_for_query() -> None:
    skills = [
        {"id": "s_write", "name": "新增客户", "operations": ["create"], "category": "form_crud"},
        {"id": "s_read", "name": "查询客户", "operations": ["query"], "category": "form_crud"},
    ]
    picked, explain = select_skill_with_policy(skills=skills, intent="query", user_text="统计近三个月工单")
    assert picked is not None
    assert picked["id"] == "s_read"
    assert explain["selected"]["id"] == "s_read"


def test_routing_policy_blocks_write_without_confirmation() -> None:
    skills = [
        {"id": "s_write", "name": "删除客户", "operations": ["delete"], "category": "form_crud"},
        {"id": "s_read", "name": "查询客户", "operations": ["query"], "category": "form_crud"},
    ]
    picked, explain = select_skill_with_policy(skills=skills, intent="delete", user_text="删除张三公司")
    assert picked is not None
    assert picked["id"] == "s_read"
    assert explain["safety_gate"] == "write_confirmation_required"


def test_routing_policy_allows_write_with_confirmation() -> None:
    skills = [
        {"id": "s_write", "name": "删除客户", "operations": ["delete"], "category": "form_crud"},
        {"id": "s_read", "name": "查询客户", "operations": ["query"], "category": "form_crud"},
    ]
    picked, explain = select_skill_with_policy(skills=skills, intent="delete", user_text="确认删除张三公司")
    assert picked is not None
    assert picked["id"] == "s_write"
    assert explain["safety_gate"] == "passed"

