from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    import marsagent.routers.skills as skills_module
    from marsagent.config.skill_center_store import SkillCenterStore

    monkeypatch.setattr(
        skills_module,
        "_require_admin",
        lambda _request: {"username": "admin", "role": "admin"},
    )
    monkeypatch.setattr(skills_module, "skill_center_store", SkillCenterStore(tmp_path / "skills_center.json"))

    app = FastAPI()
    app.include_router(skills_module.router)
    return TestClient(app)


def test_skills_router_crud(client: TestClient):
    create_resp = client.post(
        "/api/v1/skills",
        json={
            "id": "skill-contract-query",
            "name": "合同查询技能",
            "description": "用于查询合同数据",
            "category": "apaas",
            "tags": ["合同", "查询"],
            "operations": ["query"],
            "intent_scope": ["合同", "收入"],
            "operation_mode": "read",
            "requires_confirmation": False,
            "risk_level": "low",
            "bindings": [{"type": "apaas", "system_id": "apaas-1"}],
            "enabled": True,
            "meta": {"owner": "ops"},
        },
    )
    assert create_resp.status_code == 200
    item = create_resp.json()
    assert item["id"] == "skill-contract-query"

    list_resp = client.get("/api/v1/skills")
    assert list_resp.status_code == 200
    assert list_resp.json()["count"] == 1

    get_resp = client.get("/api/v1/skills/skill-contract-query")
    assert get_resp.status_code == 200
    assert get_resp.json()["name"] == "合同查询技能"

    update_resp = client.put(
        "/api/v1/skills/skill-contract-query",
        json={"enabled": False, "risk_level": "medium"},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["enabled"] is False
    assert update_resp.json()["risk_level"] == "medium"

    del_resp = client.delete("/api/v1/skills/skill-contract-query")
    assert del_resp.status_code == 200
    assert del_resp.json()["ok"] is True


def test_skills_router_usage(client: TestClient, monkeypatch):
    import marsagent.routers.skills as skills_module
    from types import SimpleNamespace

    resp1 = client.post(
        "/api/v1/skills",
        json={
            "id": "skill-contract-query",
            "name": "合同查询技能",
            "operation_mode": "read",
        },
    )
    assert resp1.status_code == 200
    resp2 = client.post(
        "/api/v1/skills",
        json={
            "id": "skill-approve",
            "name": "合同审批技能",
            "operation_mode": "write",
            "requires_confirmation": True,
        },
    )
    assert resp2.status_code == 200

    monkeypatch.setattr(
        skills_module,
        "load_agent_configs",
        lambda: {
            "apaas_agent": {
                "skills": ["id:skill-contract-query", {"name": "合同审批技能"}],
            }
        },
    )
    monkeypatch.setattr(
        skills_module.agent_instance_store,
        "list_instances",
        lambda _scope, _username, _is_admin: [
            {"config": {"skills": [{"id": "skill-contract-query"}]}},
        ],
    )
    monkeypatch.setattr(
        skills_module.datasource_config,
        "list_openclaw_systems",
        lambda: [
            SimpleNamespace(
                skills_catalog=[
                    {"name": "合同审批技能"},
                ]
            )
        ],
    )

    usage_resp = client.get("/api/v1/skills/usage")
    assert usage_resp.status_code == 200
    payload = usage_resp.json()
    assert payload["count"] == 2
    by_id = {item["id"]: item for item in payload["items"]}
    assert by_id["skill-contract-query"]["total_ref_count"] >= 2
    assert by_id["skill-approve"]["total_ref_count"] >= 2
    assert payload["summary"]["used_skills"] >= 1


def test_skills_router_migrate_endpoint(client: TestClient, monkeypatch):
    import marsagent.routers.skills as skills_module

    monkeypatch.setattr(
        skills_module,
        "migrate_existing_skills",
        lambda **_kwargs: {
            "ok": True,
            "dry_run": False,
            "overwrite": False,
            "candidates": 3,
            "created": 2,
            "updated": 0,
            "skipped": 1,
            "errors": 0,
            "by_source": {"agent_config": 2, "apaas_system": 1},
            "items": [],
        },
    )
    resp = client.post("/api/v1/skills/migrate-existing", json={"dry_run": False, "overwrite": False})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["created"] == 2


def test_skills_router_deduplicate_endpoint(client: TestClient, monkeypatch):
    import marsagent.routers.skills as skills_module

    monkeypatch.setattr(
        skills_module,
        "deduplicate_skills",
        lambda **_kwargs: {
            "ok": True,
            "dry_run": False,
            "groups": 2,
            "updated": 2,
            "removed": 3,
            "errors": 0,
            "items": [],
        },
    )
    resp = client.post("/api/v1/skills/deduplicate", json={"dry_run": False})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["groups"] == 2
    assert data["removed"] == 3
