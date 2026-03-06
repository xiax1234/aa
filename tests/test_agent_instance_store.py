from unittest.mock import patch

import pytest

from marsagent.config.agent_instance_store import (
    AgentInstanceStore,
    AGENT_TYPE_ALLOWED_BINDINGS,
    _is_supported_agent_type,
    _normalize_agent_type,
    _validate_bindings,
)


def test_normalize_agent_type_alias() -> None:
    assert _normalize_agent_type("video_agent") == "video_gen_agent"
    assert _normalize_agent_type("video_gen") == "video_gen_agent"


def test_supported_agent_type_accepts_registered_dynamic() -> None:
    with patch("marsagent.core.registry.agent_registry.list_names", return_value=["custom_agent"]):
        assert _is_supported_agent_type("custom_agent") is True


def test_supported_agent_type_video_gen_agent() -> None:
    assert _is_supported_agent_type("video_gen_agent") is True


def test_supported_agent_type_composite_agent() -> None:
    assert _is_supported_agent_type("composite_agent") is True
    assert "bound_datasources" in AGENT_TYPE_ALLOWED_BINDINGS["composite_agent"]


def test_validate_bindings_rejects_disallowed_for_db_agent() -> None:
    with pytest.raises(ValueError) as ei:
        _validate_bindings("db_agent", {"bound_knowledge": ["kb1"]})
    assert "不支持绑定 bound_knowledge" in str(ei.value)


def test_validate_bindings_accepts_allowed_for_apaas_agent() -> None:
    _validate_bindings(
        "apaas_agent",
        {"bound_apaas": ["apaas-1"], "bound_apaas_menus": {"apaas-1": ["客户管理"]}, "bound_skills": ["name:查询"]},
    )


def test_store_create_rejects_disallowed_binding() -> None:
    store = AgentInstanceStore()
    with pytest.raises(ValueError):
        store.create(
            name="x",
            agent_type="db_agent",
            created_by="u1",
            config={"bound_knowledge": ["kb1"]},
        )
