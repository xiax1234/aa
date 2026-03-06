from marsagent.core.agent_capabilities import build_agent_capability_cards


def test_build_agent_capability_cards_includes_apaas_menus_and_skills() -> None:
    instances = [
        {
            "id": "inst1",
            "name": "aPaaS业务线查询",
            "description": "查询业务线数据",
            "agent_type": "apaas_agent",
            "enabled": True,
            "config": {
                "skills": ["项目收入管理", {"name": "商机管理"}],
                "bound_apaas": ["apaas-business-line"],
            },
        }
    ]
    cards = build_agent_capability_cards(instances)
    assert len(cards) == 1
    card = cards[0]
    assert card["instance_id"] == "inst1"
    assert "项目收入管理" in card["skills"]
    assert isinstance(card["available_menus"], list)
    assert "required_context" in card


def test_build_agent_capability_cards_skips_disabled() -> None:
    instances = [
        {"id": "inst1", "name": "x", "agent_type": "db_agent", "enabled": False, "config": {}},
        {"id": "inst2", "name": "y", "agent_type": "db_agent", "enabled": True, "config": {}},
    ]
    cards = build_agent_capability_cards(instances)
    assert len(cards) == 1
    assert cards[0]["instance_id"] == "inst2"
