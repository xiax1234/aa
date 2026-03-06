from __future__ import annotations

import pytest

from marsagent.core.capability_contract import resolve_capability_contract


def test_capability_contract_rejects_unsupported_binding_in_strict_mode():
    with pytest.raises(ValueError):
        resolve_capability_contract(
            "db_agent",
            {"bound_datasources": ["ds1"], "bound_mcp": ["svc1"]},
            strict=True,
        )


def test_capability_contract_returns_effective_capabilities():
    out = resolve_capability_contract(
        "apaas_agent",
        {
            "bound_apaas": ["apaas_1"],
            "bound_apaas_menus": {"apaas_1": ["项目收入管理"]},
            "bound_skills": ["s1"],
        },
        strict=True,
    )
    assert out.agent_type == "apaas_agent"
    assert set(out.effective_capabilities) == {"bound_apaas", "bound_apaas_menus", "bound_skills"}


@pytest.mark.parametrize(
    "agent_type,good_field,bad_field",
    [
        ("db_agent", "bound_datasources", "bound_mcp"),
        ("apaas_agent", "bound_apaas", "bound_datasources"),
        ("rag_agent", "bound_knowledge", "bound_browser"),
        ("mcp_agent", "bound_mcp", "bound_knowledge"),
        ("browser_agent", "bound_browser", "bound_apaas"),
        ("openclaw_agent", "bound_openclaw", "bound_datasources"),
    ],
)
def test_capability_contract_binding_matrix_strict(agent_type: str, good_field: str, bad_field: str):
    ok = resolve_capability_contract(agent_type, {good_field: ["x"]}, strict=True)
    assert good_field in ok.effective_capabilities
    with pytest.raises(ValueError):
        resolve_capability_contract(agent_type, {bad_field: ["x"]}, strict=True)


def test_capability_contract_composite_all_bindings_supported():
    payload = {
        "bound_datasources": ["d1"],
        "bound_apaas": ["a1"],
        "bound_apaas_menus": {"a1": ["项目收入管理"]},
        "bound_skills": ["s1"],
        "bound_knowledge": ["kb1"],
        "bound_mcp": ["m1"],
        "bound_browser": ["b1"],
        "bound_openclaw": ["o1"],
    }
    out = resolve_capability_contract("composite_agent", payload, strict=True)
    assert set(out.effective_capabilities) == set(payload.keys())
