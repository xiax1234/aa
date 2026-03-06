"""数据源配置管理。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from marsagent.config.vault import get_config_data_dir
from marsagent.models.schemas import (
    APaaSSystemConfig,
    BrowserSystemConfig,
    DataSourceConfig,
    MCPServiceConfig,
    OpenClawSystemConfig,
)
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 与 Vault 使用同一配置数据根目录，不依赖进程 cwd
CONFIG_DIR = get_config_data_dir()
CONFIG_FILE = CONFIG_DIR / "datasources.json"
CONFIG_DB_TABLE = "marsagent_config_store"
CONFIG_DB_KEY = "datasource_config_v1"


class DataSourceConfigManager:
    """数据源配置管理器。"""

    def __init__(self) -> None:
        self._datasources: dict[str, DataSourceConfig] = {}
        self._mcp_services: dict[str, MCPServiceConfig] = {}
        self._browser_systems: dict[str, BrowserSystemConfig] = {}
        self._apaas_systems: dict[str, APaaSSystemConfig] = {}
        self._openclaw_systems: dict[str, OpenClawSystemConfig] = {}
        self._pool: Any | None = None

    def init(self, pool: Any | None) -> None:
        """初始化持久化后端。pool 有值时优先使用 MySQL。"""
        self._pool = pool
        if self._pool is not None:
            self._init_table()

    def _use_db(self) -> bool:
        return self._pool is not None

    def _init_table(self) -> None:
        if not self._use_db():
            return
        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(f"""
                    CREATE TABLE IF NOT EXISTS {CONFIG_DB_TABLE} (
                        config_key VARCHAR(64) NOT NULL PRIMARY KEY,
                        config_json LONGTEXT NOT NULL,
                        updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
                            ON UPDATE CURRENT_TIMESTAMP(3)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
            conn.commit()
        finally:
            conn.close()

    def add_datasource(self, config: DataSourceConfig) -> None:
        self._datasources[config.id] = config

    def get_datasource(self, ds_id: str) -> DataSourceConfig | None:
        return self._datasources.get(ds_id)

    def list_datasources(self) -> list[DataSourceConfig]:
        return list(self._datasources.values())

    def remove_datasource(self, ds_id: str) -> None:
        self._datasources.pop(ds_id, None)

    def add_mcp_service(self, config: MCPServiceConfig) -> None:
        self._mcp_services[config.id] = config

    def get_mcp_service(self, service_id: str) -> MCPServiceConfig | None:
        return self._mcp_services.get(service_id)

    def list_mcp_services(self) -> list[MCPServiceConfig]:
        return list(self._mcp_services.values())

    def remove_mcp_service(self, service_id: str) -> None:
        self._mcp_services.pop(service_id, None)

    def add_browser_system(self, config: BrowserSystemConfig) -> None:
        self._browser_systems[config.id] = config

    def get_browser_system(self, system_id: str) -> BrowserSystemConfig | None:
        return self._browser_systems.get(system_id)

    def list_browser_systems(self) -> list[BrowserSystemConfig]:
        return list(self._browser_systems.values())

    def add_apaas_system(self, config: APaaSSystemConfig) -> None:
        self._apaas_systems[config.id] = config

    def get_apaas_system(self, system_id: str) -> APaaSSystemConfig | None:
        return self._apaas_systems.get(system_id)

    def list_apaas_systems(self) -> list[APaaSSystemConfig]:
        return list(self._apaas_systems.values())

    def remove_apaas_system(self, system_id: str) -> None:
        self._apaas_systems.pop(system_id, None)

    def add_openclaw_system(self, config: OpenClawSystemConfig) -> None:
        self._openclaw_systems[config.id] = config

    def get_openclaw_system(self, system_id: str) -> OpenClawSystemConfig | None:
        return self._openclaw_systems.get(system_id)

    def list_openclaw_systems(self) -> list[OpenClawSystemConfig]:
        return list(self._openclaw_systems.values())

    def remove_openclaw_system(self, system_id: str) -> None:
        self._openclaw_systems.pop(system_id, None)

    def _dump_state(self) -> dict[str, Any]:
        return {
            "datasources": {k: v.model_dump() for k, v in self._datasources.items()},
            "mcp_services": {k: v.model_dump() for k, v in self._mcp_services.items()},
            "browser_systems": {k: v.model_dump() for k, v in self._browser_systems.items()},
            "apaas_systems": {k: v.model_dump() for k, v in self._apaas_systems.items()},
            "openclaw_systems": {k: v.model_dump() for k, v in self._openclaw_systems.items()},
        }

    def _clear_state(self) -> None:
        self._datasources.clear()
        self._mcp_services.clear()
        self._browser_systems.clear()
        self._apaas_systems.clear()
        self._openclaw_systems.clear()

    def _apply_state(self, data: dict[str, Any]) -> None:
        self._clear_state()

        for k, v in data.get("datasources", {}).items():
            try:
                self._datasources[k] = DataSourceConfig(**v)
            except Exception as e:
                logger.warning("datasource_config_item_invalid", section="datasources", key=k, error=str(e))
        for k, v in data.get("mcp_services", {}).items():
            try:
                self._mcp_services[k] = MCPServiceConfig(**v)
            except Exception as e:
                logger.warning("datasource_config_item_invalid", section="mcp_services", key=k, error=str(e))
        for k, v in data.get("browser_systems", {}).items():
            try:
                self._browser_systems[k] = BrowserSystemConfig(**v)
            except Exception as e:
                logger.warning("datasource_config_item_invalid", section="browser_systems", key=k, error=str(e))
        for k, v in data.get("apaas_systems", {}).items():
            try:
                self._apaas_systems[k] = APaaSSystemConfig(**v)
            except Exception as e:
                logger.warning("datasource_config_item_invalid", section="apaas_systems", key=k, error=str(e))
        for k, v in data.get("openclaw_systems", {}).items():
            try:
                self._openclaw_systems[k] = OpenClawSystemConfig(**v)
            except Exception as e:
                logger.warning("datasource_config_item_invalid", section="openclaw_systems", key=k, error=str(e))

    def _save_backup_file(self, data: dict[str, Any]) -> None:
        CONFIG_DIR.mkdir(exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str))

    def _load_from_json_file(self) -> dict[str, Any] | None:
        if not CONFIG_FILE.exists():
            return None

        data = json.loads(CONFIG_FILE.read_text())

        # 自动迁移明文密码到加密存储
        try:
            from marsagent.config.vault import vault
            data = vault.migrate_plaintext_passwords(data)
            # 回写已清除明文密码的配置
            CONFIG_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2, default=str)
            )
        except Exception as e:
            logger.warning("vault_migration_skipped", error=str(e))

        # 自动迁移: 将 browser_systems 中的 aPaaS 条目移到 apaas_systems
        apaas_data = data.setdefault("apaas_systems", {})
        for sys_id in list(data.get("browser_systems", {}).keys()):
            sys_data = data["browser_systems"][sys_id]
            url = sys_data.get("login_url", "")
            if "apaas" in url.lower() or "definesys" in url.lower():
                old_ref = sys_data.get("password_ref", "")
                new_ref = old_ref.replace("browser_system:", "apaas_system:") if old_ref else ""
                apaas_data[sys_id] = {
                    "id": sys_data["id"],
                    "name": sys_data.get("name", ""),
                    "url": url,
                    "username": sys_data.get("username", ""),
                    "password": sys_data.get("password", ""),
                    "password_ref": new_ref,
                    "description": sys_data.get("description", ""),
                    "enabled": True,
                }
                del data["browser_systems"][sys_id]
                # 迁移 vault key
                if old_ref and old_ref != new_ref:
                    try:
                        from marsagent.config.vault import vault as _vault
                        if _vault.has_credential(old_ref):
                            pwd = _vault.get_credential(old_ref)
                            _vault.store_credential(new_ref, pwd)
                            _vault.delete_credential(old_ref)
                    except Exception:
                        pass
                logger.info("apaas_system_migrated_from_browser_systems", system_id=sys_id)
        return data

    def _save_to_db(self, data: dict[str, Any]) -> None:
        if not self._use_db():
            return
        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO {CONFIG_DB_TABLE} (config_key, config_json) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE config_json = VALUES(config_json)",
                    (CONFIG_DB_KEY, json.dumps(data, ensure_ascii=False, default=str)),
                )
            conn.commit()
        finally:
            conn.close()

    def _load_from_db(self) -> dict[str, Any] | None:
        if not self._use_db():
            return None
        import pymysql

        conn = self._pool.connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(
                    f"SELECT config_json FROM {CONFIG_DB_TABLE} WHERE config_key = %s",
                    (CONFIG_DB_KEY,),
                )
                row = cur.fetchone()
            if not row:
                return None
            payload = row.get("config_json")
            if not payload:
                return None
            if isinstance(payload, (bytes, bytearray)):
                payload = payload.decode("utf-8")
            return json.loads(payload)
        finally:
            conn.close()

    def save_to_file(self) -> None:
        """持久化配置。MySQL 可用时写 MySQL，并镜像备份到文件。"""
        data = self._dump_state()

        if self._use_db():
            try:
                self._save_to_db(data)
                logger.info("datasource_config_saved_mysql", table=CONFIG_DB_TABLE)
            except Exception as e:
                logger.warning("datasource_config_save_mysql_failed_fallback_file", error=str(e))

        self._save_backup_file(data)
        logger.info("datasource_config_saved", path=str(CONFIG_FILE))

    def load_from_file(self) -> None:
        """加载配置。MySQL 可用时优先 MySQL，并自动从 JSON 迁移。"""
        data: dict[str, Any] | None = None

        if self._use_db():
            try:
                data = self._load_from_db()
            except Exception as e:
                logger.warning("datasource_config_load_mysql_failed", error=str(e))
                data = None

            if data is not None:
                self._apply_state(data)
                # 维持文件备份，便于离线恢复。
                self._save_backup_file(self._dump_state())
                logger.info(
                    "datasource_config_loaded_mysql",
                    datasources=len(self._datasources),
                    mcp=len(self._mcp_services),
                    browser=len(self._browser_systems),
                    apaas=len(self._apaas_systems),
                    openclaw=len(self._openclaw_systems),
                )
                return

        data = self._load_from_json_file()
        if data is None:
            logger.info("datasource_config_empty")
            return

        self._apply_state(data)
        logger.info(
            "datasource_config_loaded",
            datasources=len(self._datasources),
            mcp=len(self._mcp_services),
            browser=len(self._browser_systems),
            apaas=len(self._apaas_systems),
            openclaw=len(self._openclaw_systems),
        )

        # 有 MySQL 但尚无配置时，自动迁移 JSON -> MySQL。
        if self._use_db():
            try:
                self._save_to_db(self._dump_state())
                logger.info("datasource_config_migrated_to_mysql", table=CONFIG_DB_TABLE, key=CONFIG_DB_KEY)
            except Exception as e:
                logger.warning("datasource_config_migrate_to_mysql_failed", error=str(e))


# 全局单例
datasource_config = DataSourceConfigManager()
