"""API end-to-end tests using FastAPI TestClient.

These tests mock external dependencies (LLM, DB, Redis) to test
the API endpoints in isolation.
"""

import asyncio
import json
import sys
import types
from contextlib import ExitStack
from subprocess import CompletedProcess
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from marsagent.core.auto_onboarding import build_apaas_onboarding_draft
from marsagent.models.schemas import DataSourceType


@pytest.fixture
def client():
    """Use real lifespan; patch router-level auth guards only."""
    auth_user = {"username": "admin", "role": "admin"}
    auth_patches = [
        "marsagent.routers.system._require_admin",
        "marsagent.routers.datasources._require_admin",
        "marsagent.routers.mcp_services._require_admin",
        "marsagent.routers.browser_systems._require_admin",
        "marsagent.routers.apaas._require_admin",
        "marsagent.routers.openclaw._require_admin",
    ]
    with ExitStack() as stack:
        for target in auth_patches:
            stack.enter_context(patch(target, return_value=auth_user))
        from marsagent.main import app
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c


class TestRootEndpoint:
    def test_root(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "MarsAgent"
        assert data["version"] == "0.1.0"


def test_normalize_datasource_type_handles_enum_and_str():
    from marsagent.routers.datasources import _normalize_datasource_type

    assert _normalize_datasource_type("mysql") == "mysql"
    assert _normalize_datasource_type(DataSourceType.MYSQL) == "mysql"
    assert _normalize_datasource_type("DataSourceType.MYSQL") == "mysql"


def test_pick_default_allowed_menus_includes_todo_type():
    from marsagent.routers.apaas import _pick_default_allowed_menus

    menus = [
        {"id": "g1", "menuName": "分组", "menuType": "GROUP", "formId": "", "path": "分组"},
        {"id": "t1", "menuName": "流程中心/我的待办", "menuType": "TODO", "formId": "", "path": "流程中心/我的待办"},
        {"id": "m1", "menuName": "项目收入管理", "menuType": "MODEL", "formId": "f1", "path": "基础数据/项目收入管理"},
    ]
    picked = _pick_default_allowed_menus(menus, limit=10)
    ids = [m.get("id") for m in picked]
    assert "t1" in ids
    assert "m1" in ids
    assert "g1" not in ids


def test_extract_ui_actions_filters_and_deduplicates():
    from marsagent.routers.chat import _extract_ui_actions

    actions = _extract_ui_actions(
        {
            "step1": {
                "data": {
                    "actions": [
                        {"type": "open_url", "url": "https://a.example.com/doc/1", "label": "打开1", "auto_open": True},
                        {"type": "open_url", "url": "javascript:alert(1)", "label": "bad"},
                    ]
                },
                "metadata": {},
            },
            "step2": {
                "data": {},
                "metadata": {
                    "actions": [
                        {"type": "open_url", "url": "https://a.example.com/doc/1", "label": "重复"},
                        {"type": "open_url", "url": "http://a.example.com/doc/2", "label": "打开2"},
                    ]
                },
            },
        }
    )
    assert len(actions) == 2
    assert actions[0]["url"] == "https://a.example.com/doc/1"
    assert actions[0]["auto_open"] is True
    assert actions[1]["url"] == "http://a.example.com/doc/2"


class TestSystemEndpoints:
    def test_health(self, client):
        resp = client.get("/api/v1/system/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"

    def test_token_usage(self, client):
        resp = client.get("/api/v1/system/token-usage")
        assert resp.status_code == 200
        data = resp.json()
        assert "total_tokens" in data
        assert "within_budget" in data

    def test_resource_pools(self, client):
        resp = client.get("/api/v1/system/resource-pools")
        assert resp.status_code == 200
        data = resp.json()
        assert "browser" in data
        assert "sandbox" in data

    def test_capabilities(self, client):
        resp = client.get("/api/v1/system/capabilities")
        assert resp.status_code == 200
        data = resp.json()
        assert "datasources" in data
        assert "mcp_services" in data
        assert "browser_systems" in data
        assert "openclaw_systems" in data

    def test_health_board(self, client):
        resp = client.get("/api/v1/system/health-board")
        assert resp.status_code == 200
        data = resp.json()
        assert "overall_score" in data
        assert "board" in data
        assert isinstance(data["board"], list)

    def test_dependency_health_check(self, client):
        """统一依赖健康检查接口返回 results 与 summary。"""
        mock_result = {
            "results": {"llm": [{"id": "chat-x", "ok": True, "message": "连接成功"}], "mcp": []},
            "summary": {"ok_count": 1, "fail_count": 0},
        }
        with patch(
            "marsagent.services.dependency_health.run_dependency_health_check",
            new=AsyncMock(return_value=mock_result),
        ):
            resp = client.post("/api/v1/system/dependency-health", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data
        assert "summary" in data
        assert data["summary"]["ok_count"] == 1
        assert data["results"]["llm"][0]["id"] == "chat-x"

    def test_models(self, client):
        with patch("marsagent.routers.system.list_models", return_value=[{"model_id": "default", "model_name": "gpt-4o"}]), \
             patch("marsagent.routers.system.get_active_model_id", return_value="default"):
            resp = client.get("/api/v1/system/models")
        assert resp.status_code == 200
        data = resp.json()
        assert data["active_model_id"] == "default"
        assert len(data["models"]) == 1

    def test_set_active_model(self, client):
        with patch("marsagent.routers.system.set_active_model_id", return_value=True), \
             patch("marsagent.routers.system.get_active_model_id", return_value="model_b"):
            resp = client.post("/api/v1/system/models/active", json={"model_id": "model_b"})
        assert resp.status_code == 200
        assert resp.json()["active_model_id"] == "model_b"

    def test_get_agent_main_rules(self, client):
        with patch("marsagent.routers.system.rules_file_path", return_value="config_data/agent_main_rules.json"), \
             patch("marsagent.routers.system.load_agent_main_rules", return_value=[{"id": "r1"}]):
            resp = client.get("/api/v1/system/agent-main-rules")
        assert resp.status_code == 200
        data = resp.json()
        assert data["rules_file"].endswith("agent_main_rules.json")
        assert data["rules"][0]["id"] == "r1"

    def test_update_agent_main_rules(self, client):
        with patch("marsagent.routers.system.save_agent_main_rules") as mock_save, \
             patch("marsagent.routers.system.rules_file_path", return_value="config_data/agent_main_rules.json"), \
             patch("marsagent.routers.system.load_agent_main_rules", side_effect=[[{"id": "r1"}], [{"id": "r2"}]]), \
             patch("marsagent.routers.system.config_audit_store.add") as mock_audit_add:
            resp = client.put("/api/v1/system/agent-main-rules", json={"rules": [{"id": "r2"}]})
        assert resp.status_code == 200
        mock_save.assert_called_once()
        mock_audit_add.assert_called_once()

    def test_config_audit_list(self, client):
        with patch("marsagent.routers.system.config_audit_store.list", return_value=[{"event_id": "cfg_1"}]):
            resp = client.get("/api/v1/system/config-audit?limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1
        assert data["items"][0]["event_id"] == "cfg_1"

    def test_config_audit_rollback_agent_main_rules(self, client):
        event = {"event_id": "cfg_1", "entity_type": "agent_main_rules", "entity_id": "global", "before": [{"id": "r_old"}], "after": [{"id": "r_new"}]}
        with patch("marsagent.routers.system.config_audit_store.get", return_value=event), \
             patch("marsagent.routers.system.save_agent_main_rules") as mock_save, \
             patch("marsagent.routers.system.config_audit_store.add") as mock_add:
            resp = client.post("/api/v1/system/config-audit/cfg_1/rollback", json={})
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        mock_save.assert_called_once()
        mock_add.assert_called_once()

    def test_get_planner_settings(self, client):
        with patch("marsagent.config.planner_settings_store.get_planner_settings", return_value={"no_rule_mode": "llm_dispatch"}):
            resp = client.get("/api/v1/system/planner-settings")
        assert resp.status_code == 200
        assert resp.json()["settings"]["no_rule_mode"] == "llm_dispatch"

    def test_update_planner_settings(self, client):
        with patch("marsagent.config.planner_settings_store.get_planner_settings", return_value={"no_rule_mode": "llm_dispatch"}), \
             patch("marsagent.config.planner_settings_store.set_planner_settings", return_value={"no_rule_mode": "ask_user"}):
            resp = client.put("/api/v1/system/planner-settings", json={"no_rule_mode": "ask_user"})
        assert resp.status_code == 200
        assert resp.json()["settings"]["no_rule_mode"] == "ask_user"

    def test_get_datasource_agent_mapping(self, client):
        """GET /api/v1/system/datasource-agent-mapping 返回 source_to_agent 与 source_guard。"""
        resp = client.get("/api/v1/system/datasource-agent-mapping")
        assert resp.status_code == 200
        data = resp.json()
        assert "source_to_agent" in data
        assert "source_guard" in data
        assert isinstance(data["source_to_agent"], dict)
        assert "db" in data["source_to_agent"]
        assert data["source_to_agent"]["db"] == "db_agent"

    def test_update_datasource_agent_mapping(self, client):
        """PUT /api/v1/system/datasource-agent-mapping 支持部分更新。"""
        with patch(
            "marsagent.config.datasource_agent_mapping_store.set_datasource_agent_mapping",
            return_value={"source_to_agent": {"db": "db_agent", "mcp": "mcp_agent"}, "source_guard": {}},
        ):
            resp = client.put(
                "/api/v1/system/datasource-agent-mapping",
                json={"source_to_agent": {"mcp": "mcp_agent"}},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert "mapping" in data
        assert data["mapping"]["source_to_agent"].get("mcp") == "mcp_agent"

    def test_run_regression(self, client):
        with patch("marsagent.routers.system.subprocess.run") as mock_run:
            mock_run.return_value = CompletedProcess(
                args=[],
                returncode=0,
                stdout=json.dumps({"report": "reports/regression/x.json", "total": 50, "passed": 50}),
                stderr="",
            )
            resp = client.post("/api/v1/regression/run", json={"base_url": "http://127.0.0.1:8000"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_run_regression_failed(self, client):
        with patch("marsagent.routers.system.subprocess.run") as mock_run:
            mock_run.return_value = CompletedProcess(
                args=[],
                returncode=1,
                stdout="",
                stderr="boom",
            )
            resp = client.post("/api/v1/regression/run", json={"base_url": "http://127.0.0.1:8000"})
        assert resp.status_code == 500


class TestAgentEndpoints:
    def test_list_agents(self, client):
        resp = client.get("/api/v1/agents")
        assert resp.status_code == 200
        data = resp.json()
        assert "agents" in data

    def test_agent_health_not_found(self, client):
        resp = client.get("/api/v1/agents/nonexistent/health")
        assert resp.status_code == 404

    def test_agent_type_allowed_bindings(self, client):
        resp = client.get("/api/v1/agent-types/db_agent/allowed-bindings")
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_type"] == "db_agent"
        assert "bound_datasources" in data["allowed_bindings"]

    def test_agent_type_allowed_bindings_not_found(self, client):
        resp = client.get("/api/v1/agent-types/not_exists/allowed-bindings")
        assert resp.status_code == 404

    @pytest.mark.parametrize(
        "agent_type,expected",
        [
            ("db_agent", {"bound_datasources"}),
            ("apaas_agent", {"bound_apaas", "bound_apaas_menus", "bound_skills"}),
            ("rag_agent", {"bound_knowledge"}),
            ("mcp_agent", {"bound_mcp"}),
            ("browser_agent", {"bound_browser"}),
            ("openclaw_agent", {"bound_openclaw"}),
            (
                "composite_agent",
                {
                    "bound_datasources",
                    "bound_apaas",
                    "bound_apaas_menus",
                    "bound_skills",
                    "bound_knowledge",
                    "bound_mcp",
                    "bound_browser",
                    "bound_openclaw",
                },
            ),
        ],
    )
    def test_agent_type_allowed_bindings_matrix(self, client, agent_type, expected):
        resp = client.get(f"/api/v1/agent-types/{agent_type}/allowed-bindings")
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_type"] == agent_type
        assert set(data["allowed_bindings"]) == set(expected)
        # 不允许“全开放”
        assert set(data["allowed_bindings"]).issubset(
            {
                "bound_datasources",
                "bound_apaas",
                "bound_apaas_menus",
                "bound_skills",
                "bound_knowledge",
                "bound_mcp",
                "bound_browser",
                "bound_openclaw",
            }
        )

    def test_update_agent_instance_publish_gate_failed(self, client):
        before = {
            "id": "inst1",
            "name": "x",
            "description": "",
            "responsibility": "",
            "agent_type": "db_agent",
            "config": {"bound_datasources": []},
            "created_by": "admin",
            "published": False,
            "enabled": True,
        }
        with patch("marsagent.routers.agents._get_current_username_and_admin", return_value=("admin", True)), \
             patch("marsagent.config.agent_instance_store.agent_instance_store") as mock_store, \
             patch("marsagent.routers.agents._run_publish_gate", return_value={"ok": False, "stage": "smoke", "message": "failed"}):
            mock_store.get.return_value = before
            resp = client.put("/api/v1/agent-instances/inst1", json={"published": True})
        assert resp.status_code == 400
        assert "发布门禁未通过" in resp.json().get("detail", "")

    def test_create_agent_instance_rejects_skill_conflicts(self, client):
        payload = {
            "name": "冲突技能实例",
            "agent_type": "apaas_agent",
            "config": {
                "skills": [
                    {"name": "查询项目收入", "description": "查询 项目 收入 报表"},
                    {"name": "查询项目收入", "description": "查询 项目 收入 统计"},
                ]
            },
        }
        with patch("marsagent.routers.agents._get_current_username_and_admin", return_value=("admin", True)):
            resp = client.post("/api/v1/agent-instances", json=payload)
        assert resp.status_code == 400
        detail = resp.json().get("detail", "")
        assert "技能冲突" in detail
        assert "SKILL_NAME_DUPLICATE" in detail

    def test_update_agent_instance_rejects_skill_conflicts(self, client):
        create_payload = {
            "name": "可更新实例",
            "agent_type": "apaas_agent",
            "config": {"skills": [{"name": "查询合同", "description": "查询 合同 数据"}]},
        }
        with patch("marsagent.routers.agents._get_current_username_and_admin", return_value=("admin", True)):
            create_resp = client.post("/api/v1/agent-instances", json=create_payload)
            assert create_resp.status_code == 200
            instance_id = create_resp.json()["id"]

            update_resp = client.put(
                f"/api/v1/agent-instances/{instance_id}",
                json={
                    "config": {
                        "skills": [
                            {"name": "查询项目收入", "description": "查询 项目 收入 报表"},
                            {"name": "更新项目收入", "description": "更新 项目 收入 数据"},
                        ]
                    }
                },
            )
        assert update_resp.status_code == 400
        detail = update_resp.json().get("detail", "")
        assert "技能冲突" in detail
        assert "SKILL_INTENT_CONFLICT" in detail


class TestDataSourceEndpoints:
    def test_list_datasources(self, client):
        resp = client.get("/api/v1/datasources")
        assert resp.status_code == 200
        data = resp.json()
        assert "datasources" in data

    def test_add_datasource(self, client):
        payload = {
            "id": "test_ds",
            "name": "Test DS",
            "type": "sqlite",
            "connection_url": "sqlite:///test.db",
        }
        resp = client.post("/api/v1/datasources", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == "test_ds"

    def test_test_datasource_connection(self, client):
        list_resp = client.get("/api/v1/datasources")
        assert list_resp.status_code == 200
        datasources = list_resp.json().get("datasources", [])
        if not datasources:
            pytest.skip("no datasource configured in environment")
        ds_id = datasources[0]["id"]
        resp = client.post(f"/api/v1/datasources/{ds_id}/test")
        assert resp.status_code == 200
        data = resp.json()
        assert "connected" in data

    def test_delete_datasource(self, client):
        resp = client.delete("/api/v1/datasources/test_ds")
        assert resp.status_code == 200


class TestMCPEndpoints:
    def test_list_mcp_services(self, client):
        resp = client.get("/api/v1/mcp-services")
        assert resp.status_code == 200
        data = resp.json()
        assert "services" in data

    def test_list_mcp_catalog(self, client):
        resp = client.get("/api/v1/mcp-catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert "catalog" in data
        assert "categories" in data

    def test_test_mcp_service(self, client):
        from marsagent.models.schemas import MCPServiceConfig

        mock_service = MCPServiceConfig(
            id="amap-maps",
            name="高德地图",
            url="https://mcp.amap.com/sse?key=test",
            transport="http",
            description="",
            auth_token="",
            enabled=True,
        )
        with patch("marsagent.routers.mcp_services.datasource_config.get_mcp_service", return_value=mock_service), \
             patch("marsagent.routers.mcp_services.mcp_client.register_service"), \
             patch("marsagent.routers.mcp_services.mcp_client.discover_tools", new=AsyncMock(return_value=[{"name": "maps_search"}])):
            resp = client.post("/api/v1/mcp-services/amap-maps/test")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["status"] == "success"
        assert data["stage"] in {"discover_tools", "invoke_smoke"}
        assert data["tools_count"] == 1
        assert data["error_code"] is None
        assert data["connectivity"]["ok"] is True
        assert data["authentication"]["ok"] is True
        assert data["tool_discovery"]["ok"] is True
        assert isinstance(data["trace_id"], str) and data["trace_id"]

    def test_test_mcp_service_google_api_disabled(self, client):
        from marsagent.models.schemas import MCPServiceConfig

        mock_service = MCPServiceConfig(
            id="google-cse",
            name="Google 可编程搜索",
            url="https://customsearch.googleapis.com/customsearch/v1?cx=test&key=test",
            transport="google_cse",
            description="",
            auth_token="",
            enabled=True,
        )
        with patch("marsagent.routers.mcp_services.datasource_config.get_mcp_service", return_value=mock_service), \
             patch("marsagent.routers.mcp_services.mcp_client.register_service"), \
             patch("marsagent.routers.mcp_services.mcp_client.discover_tools", new=AsyncMock(return_value=[{"name": "google_cse_search"}])), \
             patch(
                 "marsagent.routers.mcp_services.mcp_client.call_tool",
                 new=AsyncMock(
                     side_effect=Exception(
                         "Google CSE 请求失败: HTTP 403 Custom Search JSON API has not been used in project 123 before"
                     )
                 ),
             ):
            resp = client.post("/api/v1/mcp-services/google-cse/test")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert data["status"] == "failed"
        assert data["stage"] == "invoke_smoke"
        assert data["error_code"] == "GOOGLE_CSE_API_DISABLED"
        assert "未启用 Custom Search JSON API" in data["suggestion"]

    def test_test_mcp_service_dingtalk_taskgroup_root_error(self, client):
        from marsagent.models.schemas import MCPServiceConfig

        mock_service = MCPServiceConfig(
            id="dingtalk",
            name="钉钉",
            url="https://mcp.dingtalk.com/sse?client_id=x",
            transport="http",
            description="",
            auth_token="",
            enabled=True,
        )
        err_msg = "unhandled errors in a TaskGroup (1 sub-exception) | invalid client_id"
        with patch("marsagent.routers.mcp_services.datasource_config.get_mcp_service", return_value=mock_service), \
             patch("marsagent.routers.mcp_services.mcp_client.register_service"), \
             patch("marsagent.routers.mcp_services.mcp_client.discover_tools", new=AsyncMock(side_effect=Exception(err_msg))):
            resp = client.post("/api/v1/mcp-services/dingtalk/test")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert data["status"] == "failed"
        assert data["error_code"] == "AUTH_INVALID"
        assert "invalid client_id" in data["message"]
        assert data["raw"]["root_error"] == "invalid client_id"


class TestBrowserSystemEndpoints:
    def test_list_browser_systems(self, client):
        resp = client.get("/api/v1/browser-systems")
        assert resp.status_code == 200
        data = resp.json()
        assert "systems" in data


class TestAPaaSSystemEndpoints:
    def test_list_apaas_systems(self, client):
        from marsagent.models.schemas import APaaSSystemConfig

        mock_systems = [
            APaaSSystemConfig(
                id="apaas-test",
                name="aPaaS业务线",
                url="https://example.com/app",
                username="admin",
                password="",
                password_ref="",
                description="",
                enabled=True,
                allowed_menus=[{"id": "m1", "menuName": "项目收入管理", "menuType": "MODEL", "formId": "f1", "path": "基础数据/项目收入管理"}],
            )
        ]
        with patch("marsagent.routers.apaas.datasource_config.list_apaas_systems", return_value=mock_systems):
            resp = client.get("/api/v1/apaas-systems")
        assert resp.status_code == 200
        data = resp.json()
        assert "systems" in data
        assert "suggested_skills" in data["systems"][0]
        assert len(data["systems"][0]["suggested_skills"]) >= 1

    def test_preview_apaas_system_menus(self, client):
        mock_client = MagicMock()
        mock_client.get_menus.return_value = [
            {"id": "m1", "menuName": "商机管理", "menuType": "MODEL", "formId": "f1"}
        ]
        fake_module = types.SimpleNamespace(APaaSClient=MagicMock(return_value=mock_client))
        with patch.dict(sys.modules, {"query_apaas": fake_module}):
            resp = client.post(
                "/api/v1/apaas-systems/preview-menus",
                json={
                    "id": "apaas-test",
                    "name": "测试系统",
                    "url": "https://example.com/app",
                    "username": "admin",
                    "password": "pwd",
                    "description": "",
                    "enabled": True,
                    "allowed_menus": [],
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["menus"][0]["menuName"] == "商机管理"
        assert "suggested_skills" in data

    def test_preview_apaas_onboarding(self, client):
        with patch("marsagent.routers.apaas.create_apaas_onboarding_confirmation") as mock_create:
            mock_create.return_value = {
                "draft_id": "onb_xxx",
                "confirmation_token": "token_xxx",
                "expires_at": 1772000000,
                "draft": {},
                "options": {},
            }
            resp = client.post(
                "/api/v1/onboarding/apaas/preview",
                json={
                    "message": "接入 http://apaas-prod.definesys.cn:30679/app/ 账号 18661220521/Mars888521",
                    "system_name": "aPaaS业务线",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ready_to_apply"] is True
        assert data["draft"]["instance_draft"]["agent_type"] == "apaas_agent"
        assert data["requires_confirmation"] is True
        assert data["draft_id"] == "onb_xxx"
        assert data["confirmation_token"] == "token_xxx"

    def test_apply_apaas_onboarding_requires_confirmation(self, client):
        resp = client.post(
            "/api/v1/onboarding/apaas/apply",
            json={
                "url": "http://apaas-prod.definesys.cn:30679/app/",
                "username": "18661220521",
                "password": "Mars888521",
                "system_name": "aPaaS业务线",
                "create_instance": False,
                "create_rule": False,
                "fetch_menus": False,
                "confirm_apply": False,
            },
        )
        assert resp.status_code == 202
        data = resp.json()
        assert data["requires_confirmation"] is True

    def test_apply_apaas_onboarding_without_fetch(self, client):
        draft_payload = build_apaas_onboarding_draft(
            {
                "url": "http://apaas-prod.definesys.cn:30679/app/",
                "username": "18661220521",
                "password": "Mars888521",
                "system_name": "aPaaS业务线",
            }
        )
        fake_rec = {
            "draft_id": "onb_1",
            "draft": draft_payload,
            "options": {
                "create_instance": False,
                "publish_instance": False,
                "create_rule": False,
                "enable_rule": False,
                "fetch_menus": False,
                "run_smoke_checks": False,
                "rollback_on_smoke_fail": True,
            },
        }
        with patch("marsagent.routers.apaas.datasource_config.save_to_file") as mock_save:
            with patch("marsagent.routers.apaas.get_apaas_onboarding_confirmation", return_value=fake_rec), \
                 patch("marsagent.routers.apaas.mark_apaas_onboarding_confirmation_applied") as mock_mark:
                resp = client.post(
                    "/api/v1/onboarding/apaas/apply",
                    json={
                        "draft_id": "onb_1",
                        "confirmation_token": "token_1",
                        "confirm_apply": True,
                        "password": "Mars888521",
                    },
                )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["system_id"] != ""
        mock_save.assert_called()
        mock_mark.assert_called_once()


class TestOpenClawSystemEndpoints:
    def test_list_openclaw_systems(self, client):
        from marsagent.models.schemas import OpenClawSystemConfig

        mock_systems = [
            OpenClawSystemConfig(
                id="oc1",
                name="OpenClaw生产",
                base_url="https://openclaw.example.com",
                api_key="",
                api_key_ref="openclaw_system:oc1",
                default_workflow_id="wf_1",
                default_skill_name="",
                timeout_sec=30,
                description="",
                enabled=True,
            )
        ]
        with patch("marsagent.routers.openclaw.datasource_config.list_openclaw_systems", return_value=mock_systems):
            resp = client.get("/api/v1/openclaw-systems")
        assert resp.status_code == 200
        data = resp.json()
        assert data["systems"][0]["id"] == "oc1"
        assert data["systems"][0]["api_key"] == ""
        assert data["systems"][0]["has_api_key"] is True

    def test_list_openclaw_audit(self, client):
        with patch("marsagent.routers.openclaw.openclaw_audit_store.list", return_value=[{"event_type": "agent_call_success"}]):
            resp = client.get("/api/v1/openclaw/audit?limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1
        assert data["items"][0]["event_type"] == "agent_call_success"

    def test_list_openclaw_skills_from_cache(self, client):
        from marsagent.models.schemas import OpenClawSystemConfig

        cfg = OpenClawSystemConfig(
            id="oc1",
            name="OpenClaw生产",
            base_url="https://openclaw.example.com",
            skills_catalog=[{"name": "query_orders", "description": "查询订单"}],
        )
        with patch("marsagent.routers.openclaw.datasource_config.get_openclaw_system", return_value=cfg):
            resp = client.get("/api/v1/openclaw-systems/oc1/skills")
        assert resp.status_code == 200
        data = resp.json()
        assert data["system_id"] == "oc1"
        assert data["count"] == 1
        assert data["source"] == "cache"
        assert data["skills"][0]["name"] == "query_orders"

    def test_sync_openclaw_skills(self, client):
        from marsagent.models.schemas import OpenClawSystemConfig

        cfg = OpenClawSystemConfig(id="oc1", name="OpenClaw生产", base_url="https://openclaw.example.com")
        with patch("marsagent.routers.openclaw.datasource_config.get_openclaw_system", return_value=cfg), \
             patch("marsagent.routers.openclaw.datasource_config.add_openclaw_system") as mock_add, \
             patch("marsagent.routers.openclaw.datasource_config.save_to_file") as mock_save, \
             patch("marsagent.routers.openclaw.openclaw_client.list_remote_skills", new_callable=AsyncMock) as mock_pull:
            mock_pull.return_value = [{"name": "approve_flow", "description": "审批流程", "requires_confirmation": True}]
            resp = client.post("/api/v1/openclaw-systems/oc1/skills/sync")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1
        assert data["skills"][0]["name"] == "approve_flow"
        mock_add.assert_called()
        mock_save.assert_called()

    def test_list_openclaw_mappings(self, client):
        with patch("marsagent.routers.openclaw.openclaw_bridge_store.list_mappings", return_value=[{"external_thread_id": "th1", "session_id": "s1"}]):
            resp = client.get("/api/v1/openclaw/mappings?limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1
        assert data["items"][0]["session_id"] == "s1"

    def test_openclaw_health_check(self, client):
        with patch(
            "marsagent.routers.openclaw.run_openclaw_healthcheck",
            new=AsyncMock(
                return_value={
                    "system_id": "oc1",
                    "status": "ok",
                    "checked_at": "2026-02-20T00:00:00Z",
                    "checks": {
                        "model_connectivity": {"ok": True, "detail": "skills=3"},
                        "balance": {"ok": True, "detail": "ok"},
                        "message_echo": {"ok": True, "detail": "status=200"},
                    },
                    "error_code": None,
                    "suggestion": "配置健康，可正常使用。",
                }
            ),
        ):
            resp = client.post("/api/v1/openclaw-systems/oc1/health-check")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["checks"]["model_connectivity"]["ok"] is True

    def test_openclaw_health_check_not_found(self, client):
        with patch("marsagent.routers.openclaw.run_openclaw_healthcheck", new=AsyncMock(side_effect=ValueError("OpenClaw 系统不存在或已禁用"))):
            resp = client.post("/api/v1/openclaw-systems/oc_not_found/health-check")
        assert resp.status_code == 404


class TestOpenClawCallbackEndpoints:
    def test_openclaw_callback_runs_orchestrator(self, client):
        from types import SimpleNamespace

        with patch("marsagent.routers.openclaw.datasource_config.get_openclaw_system", return_value=SimpleNamespace(enabled=True, webhook_secret="", webhook_secret_ref="")), \
             patch("marsagent.routers.openclaw.openclaw_bridge_store.register_event_once", return_value=True), \
             patch("marsagent.routers.openclaw.openclaw_bridge_store.resolve_session", return_value={"session_id": "s_map"}), \
             patch("marsagent.routers.openclaw.openclaw_bridge_store.map_thread") as mock_map, \
             patch("marsagent.routers.openclaw.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {
                "response": "ok-from-orchestrator",
                "trace_id": "trace_ocb",
                "error_code": None,
            }
            resp = client.post(
                "/api/v1/openclaw/callback",
                json={
                    "system_id": "oc1",
                    "event_id": "evt_1",
                    "external_thread_id": "thread_1",
                    "message": "请帮我查本月收入",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["duplicate"] is False
        assert data["session_id"] == "s_map"
        assert data["mapping_hit"] is True
        mock_orch.assert_awaited_once()
        assert mock_map.call_count >= 1

    def test_openclaw_callback_deduplicates_event(self, client):
        from types import SimpleNamespace

        with patch("marsagent.routers.openclaw.datasource_config.get_openclaw_system", return_value=SimpleNamespace(enabled=True, webhook_secret="", webhook_secret_ref="")), \
             patch("marsagent.routers.openclaw.openclaw_bridge_store.register_event_once", return_value=False), \
             patch("marsagent.routers.openclaw.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            resp = client.post(
                "/api/v1/openclaw/callback",
                json={
                    "system_id": "oc1",
                    "event_id": "evt_1",
                    "message": "hello",
                },
            )
        assert resp.status_code == 200
        assert resp.json()["duplicate"] is True
        mock_orch.assert_not_awaited()

    def test_openclaw_callback_rejects_bad_signature(self, client):
        from types import SimpleNamespace

        with patch("marsagent.routers.openclaw.datasource_config.get_openclaw_system", return_value=SimpleNamespace(enabled=True, webhook_secret="sec", webhook_secret_ref="")), \
             patch("marsagent.routers.openclaw.openclaw_bridge_store.register_event_once", return_value=True):
            resp = client.post(
                "/api/v1/openclaw/callback",
                json={
                    "system_id": "oc1",
                    "event_id": "evt_sig",
                    "message": "hello",
                },
                headers={
                    "X-OpenClaw-Signature": "bad_signature",
                    "X-OpenClaw-Timestamp": "1730000000",
                },
            )
        assert resp.status_code == 401

class TestSessionEndpoints:
    def test_list_sessions(self, client):
        resp = client.get("/api/v1/chat/sessions")
        assert resp.status_code == 200
        data = resp.json()
        assert "sessions" in data

    def test_get_chat_history(self, client):
        resp = client.get("/api/v1/chat/test_session")
        assert resp.status_code == 200
        data = resp.json()
        assert data["session_id"] == "test_session"

    def test_delete_chat(self, client):
        resp = client.delete("/api/v1/chat/test_session")
        assert resp.status_code == 200


class TestChatEndpoint:
    def test_chat_success(self, client):
        with patch("marsagent.routers.chat.trace_store.save") as mock_trace_save, \
             patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {
                "response": "Hello! I'm MarsAgent.",
                "trace_id": "trace_test",
                "error_code": None,
                "replan_count": 0,
                "final_source": "none",
                "charts": [],
                "attachments": [],
                "intent": "greeting",
                "execution_steps": [],
                "agent_results": {},
            }
            resp = client.post("/api/v1/chat", json={
                "message": "hello",
                "session_id": "test_session",
            })
        assert resp.status_code == 200
        data = resp.json()
        assert data["response"] == "Hello! I'm MarsAgent."
        assert data["session_id"] == "test_session"
        assert data["trace_id"] == "trace_test"
        assert data["replan_count"] == 0
        mock_trace_save.assert_called()

    def test_chat_with_attachments(self, client):
        with patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {
                "response": "Analyzed image.",
                "trace_id": "trace_vision",
                "error_code": None,
                "replan_count": 0,
                "final_source": "none",
                "charts": [],
                "attachments": [],
                "intent": "vision",
                "execution_steps": [],
                "agent_results": {},
            }
            resp = client.post("/api/v1/chat", json={
                "message": "What's in this image?",
                "attachments": ["/uploads/test.png"],
            })
        assert resp.status_code == 200

    def test_chat_with_instance_records_execution(self, client):
        with patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch, \
             patch("marsagent.config.agent_instance_store.agent_instance_store") as mock_store:
            mock_store.get.return_value = {
                "id": "instance_1",
                "enabled": True,
                "agent_type": "apaas_agent",
                "config": {"bound_apaas": ["apaas-business-line"]},
            }
            mock_orch.return_value = {
                "response": "ok",
                "trace_id": "trace_http_inst",
                "error_code": None,
                "replan_count": 0,
                "final_source": "none",
                "charts": [],
                "attachments": [],
                "intent": "query",
                "execution_steps": [],
                "agent_results": {},
            }
            resp = client.post("/api/v1/chat", json={
                "message": "查询",
                "agent_instance_id": "instance_1",
            })
        assert resp.status_code == 200
        mock_store.record_execution.assert_called_once_with("instance_1")


class TestWebSocketChat:
    def test_ws_chat_forwards_attachments_and_instance(self, client):
        with patch("marsagent.routers.chat.trace_store.save") as mock_trace_save, \
             patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch, \
             patch("marsagent.config.agent_instance_store.agent_instance_store") as mock_store:
            mock_store.get.return_value = {
                "enabled": True,
                "agent_type": "apaas_agent",
                "config": {"bound_apaas": ["apaas-business-line"]},
            }
            mock_orch.return_value = {
                "response": "ok",
                "trace_id": "trace_ws",
                "error_code": None,
                "replan_count": 0,
                "final_source": "none",
                "charts": [],
                "execution_steps": [],
            }
            with client.websocket_connect("/ws/v1/chat/test_ws_session") as ws:
                ws.send_text(json.dumps({
                    "message": "查询本月项目收入",
                    "attachments": ["/uploads/query.png"],
                    "agent_instance_id": "instance_1",
                }))
                message = ws.receive_json()
                assert message["type"] == "final"

        assert mock_orch.await_count == 1
        args = mock_orch.await_args.kwargs
        assert args["attachments"] == ["/uploads/query.png"]
        assert args["instance_agent_type"] == "apaas_agent"
        assert args["instance_config"] == {"bound_apaas": ["apaas-business-line"]}
        mock_trace_save.assert_called()
        mock_store.record_execution.assert_called_once_with("instance_1")

    def test_ws_chat_sends_heartbeat_during_long_run(self, client):
        async def _slow_orchestrator(*_args, **_kwargs):
            await asyncio.sleep(0.03)
            return {
                "response": "done",
                "trace_id": "trace_hb",
                "error_code": None,
                "replan_count": 0,
                "final_source": "none",
                "charts": [],
                "execution_steps": [],
            }

        with patch("marsagent.routers.chat.run_orchestrator", side_effect=_slow_orchestrator), \
             patch("marsagent.routers.chat.WS_HEARTBEAT_SEC", 0.01):
            with client.websocket_connect("/ws/v1/chat/test_ws_hb") as ws:
                ws.send_text(json.dumps({"message": "慢任务测试"}))
                seen_heartbeat = False
                seen_final = False
                for _ in range(6):
                    message = ws.receive_json()
                    if message["type"] == "heartbeat":
                        seen_heartbeat = True
                    if message["type"] == "final":
                        seen_final = True
                        break

        assert seen_heartbeat is True
        assert seen_final is True


class TestKnowledgeEndpoints:
    def test_list_knowledge(self, client):
        with patch("marsagent.agents.rag_agent.vector_store") as mock_vs:
            mock_vs.list_collections.return_value = ["default"]
            resp = client.get("/api/v1/knowledge")
        assert resp.status_code == 200

    def test_upload_knowledge_unsupported_format(self, client):
        resp = client.post(
            "/api/v1/knowledge/upload?collection=default",
            files={"file": ("bad.exe", b"dummy", "application/octet-stream")},
        )
        assert resp.status_code == 400
        detail = resp.json().get("detail", {})
        assert detail.get("error_code") == "UNSUPPORTED_FORMAT"
        assert isinstance(detail.get("request_id"), str) and detail.get("request_id")

    def test_upload_knowledge_write_failed_returns_error_code(self, client):
        with patch("marsagent.agents.rag_agent.chunk_text", return_value=["chunk"]), \
             patch("marsagent.agents.rag_agent.vector_store") as mock_vs:
            mock_vs.list_collections.return_value = []
            mock_vs.add_documents.side_effect = RuntimeError("disk full")
            resp = client.post(
                "/api/v1/knowledge/upload?collection=default&text=hello%20world",
            )
        assert resp.status_code == 500
        detail = resp.json().get("detail", {})
        assert detail.get("error_code") == "KNOWLEDGE_WRITE_FAILED"
        assert isinstance(detail.get("request_id"), str) and detail.get("request_id")


class TestTraceEndpoints:
    def test_list_traces(self, client):
        with patch("marsagent.routers.system.trace_store.list", return_value=[{"trace_id": "t1"}, {"trace_id": "t2"}]):
            resp = client.get("/api/v1/traces?limit=2")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["traces"]) == 2

    def test_list_traces_filter_by_instance_id(self, client):
        mocked = [
            {"trace_id": "t1", "request": {"agent_instance_id": "inst-a"}},
            {"trace_id": "t2", "request": {"agent_instance_id": "inst-b"}},
        ]
        with patch("marsagent.routers.system.trace_store.list", return_value=mocked):
            resp = client.get("/api/v1/traces?limit=10&instance_id=inst-a")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["traces"]) == 1
        assert data["traces"][0]["trace_id"] == "t1"

    def test_replay_trace(self, client):
        mocked_trace = {
            "trace_id": "trace_1",
            "session_id": "s1",
            "request": {"message": "hello", "attachments": []},
            "result": {"response": "ok", "error_code": None, "intent": "greeting"},
        }
        with patch("marsagent.routers.system.trace_store.get", return_value=mocked_trace):
            resp = client.get("/api/v1/traces/trace_1/replay")
        assert resp.status_code == 200
        data = resp.json()
        assert data["trace"]["trace_id"] == "trace_1"

    def test_replay_trace_rerun(self, client):
        mocked_trace = {
            "trace_id": "trace_1",
            "session_id": "s1",
            "request": {"message": "hello", "attachments": []},
            "result": {"response": "old", "error_code": None, "intent": "greeting"},
        }
        with patch("marsagent.routers.system.trace_store.get", return_value=mocked_trace), \
             patch("marsagent.routers.system.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {"trace_id": "trace_new", "response": "new", "error_code": None, "intent": "greeting"}
            resp = client.get("/api/v1/traces/trace_1/replay?rerun=true")
        assert resp.status_code == 200
        data = resp.json()
        assert data["replay"]["trace_id"] == "trace_new"
        assert data["compare"]["same_intent"] is True
        assert "old_step_count" in data["compare"]


class TestSessionReplayEndpoints:
    """一键 Replay：按 session 列出/回放 trace。"""

    def test_list_session_replay(self, client):
        with patch("marsagent.routers.chat.trace_store.list", return_value=[
            {"trace_id": "tr1", "session_id": "s1", "request": {"message": "q1"}, "response_summary": {"step_count": 2}},
        ]):
            resp = client.get("/api/v1/chat/s1/replay?limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["session_id"] == "s1"
        assert len(data["traces"]) == 1
        assert data["traces"][0]["trace_id"] == "tr1"
        assert data["traces"][0]["replay_url"] == "/api/v1/traces/tr1/replay"

    def test_run_session_replay_no_trace_id_uses_latest(self, client):
        mocked_trace = {
            "trace_id": "trace_1",
            "session_id": "s1",
            "request": {"message": "hello", "attachments": []},
            "result": {"response": "ok", "error_code": None, "intent": "greeting", "execution_steps": []},
        }
        with patch("marsagent.routers.chat.trace_store.list", return_value=[mocked_trace]), \
             patch("marsagent.routers.chat.trace_store.get", return_value=mocked_trace), \
             patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {"trace_id": "trace_new", "response": "new", "error_code": None, "intent": "greeting", "execution_steps": []}
            resp = client.post("/api/v1/chat/s1/replay", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert data["replay"]["trace_id"] == "trace_new"
        assert "compare" in data

    def test_run_session_replay_with_trace_id(self, client):
        mocked_trace = {
            "trace_id": "trace_1",
            "session_id": "s1",
            "request": {"message": "hello", "attachments": []},
            "result": {"response": "ok", "error_code": None, "intent": "greeting", "execution_steps": []},
        }
        with patch("marsagent.routers.chat.trace_store.get", return_value=mocked_trace), \
             patch("marsagent.routers.chat.run_orchestrator", new_callable=AsyncMock) as mock_orch:
            mock_orch.return_value = {"trace_id": "trace_new", "response": "new", "error_code": None, "intent": "greeting", "execution_steps": []}
            resp = client.post("/api/v1/chat/s1/replay", json={"trace_id": "trace_1"})
        assert resp.status_code == 200
        assert resp.json()["replay"]["trace_id"] == "trace_new"

    def test_run_session_replay_session_without_traces_404(self, client):
        with patch("marsagent.routers.chat.trace_store.list", return_value=[]):
            resp = client.post("/api/v1/chat/s1/replay", json={})
        assert resp.status_code == 404
        assert "无 trace" in resp.json().get("detail", "")
