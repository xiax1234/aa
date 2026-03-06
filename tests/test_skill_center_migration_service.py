from __future__ import annotations

from types import SimpleNamespace

from marsagent.config.skill_center_store import SkillCenterStore
from marsagent.services import skill_center_migration_service as migration


def test_migrate_existing_skills_collects_from_multiple_sources(tmp_path, monkeypatch):
    store = SkillCenterStore(tmp_path / "skills_center.json")
    monkeypatch.setattr(migration, "skill_center_store", store)

    monkeypatch.setattr(
        migration,
        "load_agent_configs",
        lambda: {
            "db_agent": {
                "skills": [
                    {"name": "合同查询", "description": "查询合同", "operations": ["query"]},
                    "项目统计",
                ]
            }
        },
    )
    monkeypatch.setattr(
        migration.agent_instance_store,
        "list_instances",
        lambda _scope, _user, _is_admin: [
            {"id": "ins_1", "agent_type": "apaas_agent", "config": {"skills": [{"id": "inst_skill", "name": "实例技能"}]}},
        ],
    )
    monkeypatch.setattr(
        migration.datasource_config,
        "list_apaas_systems",
        lambda: [
            SimpleNamespace(
                id="apaas1",
                name="aPaaS业务线",
                allowed_menus=[{"id": "m1", "menuName": "客户管理", "menuType": "MODEL", "formId": "f1", "path": "客户管理"}],
            )
        ],
    )
    monkeypatch.setattr(
        migration,
        "build_apaas_skills",
        lambda _name, _menus: [
            {"id": "apaas_skill_1", "name": "aPaaS菜单查询", "description": "按菜单查数据", "operations": ["query"]},
        ],
    )
    monkeypatch.setattr(
        migration.datasource_config,
        "list_openclaw_systems",
        lambda: [SimpleNamespace(id="oc1", name="OpenClaw生产", skills_catalog=[{"name": "query_orders", "description": "查询订单"}])],
    )

    result = migration.migrate_existing_skills(actor="admin", dry_run=False, overwrite=False)
    assert result["ok"] is True
    assert result["created"] >= 5
    assert result["errors"] == 0

    items = store.list_skills()
    names = {str(x.get("name") or "") for x in items}
    assert "合同查询" in names
    assert "项目统计" in names
    assert "实例技能" in names
    assert "aPaaS菜单查询" in names
    assert "query_orders" in names


def test_migrate_existing_skills_dry_run_does_not_write(tmp_path, monkeypatch):
    store = SkillCenterStore(tmp_path / "skills_center.json")
    monkeypatch.setattr(migration, "skill_center_store", store)
    monkeypatch.setattr(migration, "load_agent_configs", lambda: {"db_agent": {"skills": ["仅预览技能"]}})
    monkeypatch.setattr(migration.agent_instance_store, "list_instances", lambda *_args: [])
    monkeypatch.setattr(migration.datasource_config, "list_apaas_systems", lambda: [])
    monkeypatch.setattr(migration.datasource_config, "list_openclaw_systems", lambda: [])

    result = migration.migrate_existing_skills(actor="admin", dry_run=True, overwrite=False)
    assert result["dry_run"] is True
    assert result["created"] == 1
    assert store.list_skills() == []


def test_deduplicate_skills_merges_cross_system_duplicates(tmp_path, monkeypatch):
    store = SkillCenterStore(tmp_path / "skills_center.json")
    monkeypatch.setattr(migration, "skill_center_store", store)

    s1 = store.create_skill(
        {
            "id": "apaas_sales_form_delete",
            "name": "表单删除记录",
            "description": "在「销售管理」删除表单记录（高风险操作，需要二次确认）。",
            "category": "form_crud",
            "tags": ["apaas:apaas-system", "销售管理", "apaas"],
            "agent_types": ["apaas_agent"],
            "operations": ["delete"],
            "operation_mode": "write",
            "requires_confirmation": True,
            "risk_level": "high",
            "bindings": [{"type": "apaas", "id": "apaas-system", "name": "销售管理"}],
            "meta": {"source": "apaas_system", "system_id": "apaas-system"},
        },
        created_by="admin",
    )
    s2 = store.create_skill(
        {
            "id": "apaas_biz_form_delete",
            "name": "表单删除记录",
            "description": "在「aPaaS业务线」删除表单记录（高风险操作，需要二次确认）。",
            "category": "form_crud",
            "tags": ["apaas:apaas-business-line", "aPaaS业务线", "apaas"],
            "agent_types": ["apaas_agent"],
            "operations": ["delete"],
            "operation_mode": "write",
            "requires_confirmation": True,
            "risk_level": "high",
            "bindings": [{"type": "apaas", "id": "apaas-business-line", "name": "aPaaS业务线"}],
            "meta": {"source": "apaas_system", "system_id": "apaas-business-line"},
        },
        created_by="admin",
    )

    result = migration.deduplicate_skills(actor="admin", dry_run=False)
    assert result["ok"] is True
    assert result["groups"] == 1
    assert result["updated"] == 1
    assert result["removed"] == 1

    all_items = store.list_skills()
    assert len(all_items) == 1
    merged = all_items[0]
    assert merged["name"] == "表单删除记录"
    bindings = merged.get("bindings") or []
    ids = {str(x.get("id") or "") for x in bindings if isinstance(x, dict)}
    assert "apaas-system" in ids
    assert "apaas-business-line" in ids
    meta = merged.get("meta") or {}
    assert s2["id"] in set(meta.get("merged_from_ids") or []) or s1["id"] in set(meta.get("merged_from_ids") or [])
