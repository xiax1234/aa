"""DataSourceConfigManager persistence tests (MySQL-first with JSON fallback)."""

from __future__ import annotations

import json
from pathlib import Path

import marsagent.config.datasource_config as ds_module
from marsagent.config.datasource_config import DataSourceConfigManager
from marsagent.models.schemas import DataSourceConfig, DataSourceType


def _sample_state() -> dict:
    return {
        "datasources": {
            "mysql_aiagent": {
                "id": "mysql_aiagent",
                "name": "数字员工数据库",
                "type": "mysql",
                "connection_url": "mysql+pymysql://u:p@localhost:3306/aiagent",
                "description": "",
                "max_connections": 5,
                "query_timeout": 60,
                "read_only": True,
                "included_tables": ["users"],
                "catalog_tables": ["users"],
                "catalog_table_details": [
                    {"table_name": "用户表", "table_code": "users", "table_comment": "用户表"}
                ],
            }
        },
        "mcp_services": {},
        "browser_systems": {},
        "apaas_systems": {},
    }


def _patch_config_paths(monkeypatch, tmp_path: Path) -> Path:
    cfg_dir = tmp_path / "config_data"
    cfg_file = cfg_dir / "datasources.json"
    monkeypatch.setattr(ds_module, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(ds_module, "CONFIG_FILE", cfg_file)
    return cfg_file


def test_datasource_config_json_roundtrip_without_mysql(monkeypatch, tmp_path):
    cfg_file = _patch_config_paths(monkeypatch, tmp_path)
    mgr = DataSourceConfigManager()
    mgr.add_datasource(DataSourceConfig(
        id="mysql_aiagent",
        name="数字员工数据库",
        type=DataSourceType.MYSQL,
        connection_url="mysql+pymysql://u:p@localhost:3306/aiagent",
    ))
    mgr.save_to_file()

    assert cfg_file.exists()
    raw = json.loads(cfg_file.read_text())
    assert "mysql_aiagent" in raw["datasources"]

    mgr2 = DataSourceConfigManager()
    mgr2.load_from_file()
    loaded = mgr2.get_datasource("mysql_aiagent")
    assert loaded is not None
    assert loaded.name == "数字员工数据库"


def test_datasource_config_migrates_json_to_mysql_when_db_empty(monkeypatch, tmp_path):
    cfg_file = _patch_config_paths(monkeypatch, tmp_path)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(_sample_state(), ensure_ascii=False, indent=2))

    mgr = DataSourceConfigManager()
    # 标记为“有 MySQL 后端”
    mgr._pool = object()

    saved: dict = {}
    monkeypatch.setattr(mgr, "_load_from_db", lambda: None)
    monkeypatch.setattr(mgr, "_save_to_db", lambda data: saved.setdefault("payload", data))

    mgr.load_from_file()

    assert mgr.get_datasource("mysql_aiagent") is not None
    assert "payload" in saved
    assert "mysql_aiagent" in saved["payload"]["datasources"]


def test_datasource_config_prefers_mysql_over_json(monkeypatch, tmp_path):
    cfg_file = _patch_config_paths(monkeypatch, tmp_path)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(_sample_state(), ensure_ascii=False, indent=2))

    mysql_state = _sample_state()
    mysql_state["datasources"]["mysql_aiagent"]["name"] = "来自MySQL"

    mgr = DataSourceConfigManager()
    mgr._pool = object()
    monkeypatch.setattr(mgr, "_load_from_db", lambda: mysql_state)
    monkeypatch.setattr(mgr, "_save_to_db", lambda data: None)

    mgr.load_from_file()
    loaded = mgr.get_datasource("mysql_aiagent")
    assert loaded is not None
    assert loaded.name == "来自MySQL"
