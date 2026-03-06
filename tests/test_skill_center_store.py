from __future__ import annotations

import pytest

from marsagent.config.skill_center_store import SkillCenterStore


def test_skill_center_store_crud_and_filters(tmp_path):
    store = SkillCenterStore(tmp_path / "skills_center.json")

    created = store.create_skill(
        {
            "name": "合同查询",
            "description": "查询合同金额与状态",
            "category": "apaas",
            "tags": ["合同", "查询", "查询"],
            "operation_mode": "read",
        },
        created_by="admin",
    )
    assert created["id"].startswith("skill-")
    assert created["name"] == "合同查询"
    assert created["tags"] == ["合同", "查询"]

    items = store.list_skills()
    assert len(items) == 1
    assert items[0]["id"] == created["id"]

    by_q = store.list_skills(q="金额")
    assert len(by_q) == 1
    by_cat = store.list_skills(category="apaas")
    assert len(by_cat) == 1

    updated = store.update_skill(created["id"], {"enabled": False, "risk_level": "low"}, updated_by="admin2")
    assert updated["enabled"] is False
    assert updated["version"] == 2
    assert updated["updated_by"] == "admin2"

    disabled = store.list_skills(enabled=False)
    assert len(disabled) == 1
    assert disabled[0]["id"] == created["id"]

    assert store.delete_skill(created["id"]) is True
    assert store.get_skill(created["id"]) is None


def test_skill_center_store_reject_invalid_payload(tmp_path):
    store = SkillCenterStore(tmp_path / "skills_center.json")

    with pytest.raises(ValueError):
        store.create_skill({"name": "", "operation_mode": "read"}, created_by="admin")

    rec = store.create_skill({"id": "my-skill", "name": "测试技能"}, created_by="admin")
    assert rec["id"] == "my-skill"

    with pytest.raises(ValueError):
        store.create_skill({"id": "my-skill", "name": "重复"}, created_by="admin")

    with pytest.raises(ValueError):
        store.update_skill("my-skill", {"operation_mode": "unsafe"}, updated_by="admin")

