"""智能体实例存储：可配置、可发布、支持多实例（MySQL 或 JSON 回退）。"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

CONFIG_FILE = Path("config_data/agent_instances.json")
VALID_AGENT_TYPES = (
    "db_agent", "apaas_agent", "browser_agent", "mcp_agent", "rag_agent",
    "file_agent", "sandbox_agent", "api_agent", "data_clean_agent",
    "report_agent", "notification_agent", "lowcode_builder_agent", "openclaw_agent",
    "image_gen_agent", "video_gen_agent", "composite_agent",
)
AGENT_TYPE_ALIASES = {
    "video_agent": "video_gen_agent",
    "video_gen": "video_gen_agent",
    "image_agent": "image_gen_agent",
    "image_gen": "image_gen_agent",
}

# 每种 agent_type 允许绑定的能力项白名单（config 字段名）
AGENT_TYPE_ALLOWED_BINDINGS: dict[str, set[str]] = {
    "db_agent": {"bound_datasources"},
    "apaas_agent": {"bound_apaas", "bound_apaas_menus", "bound_skills"},
    "rag_agent": {"bound_knowledge"},
    "browser_agent": {"bound_browser"},
    "mcp_agent": {"bound_mcp"},
    "openclaw_agent": {"bound_openclaw"},
    "file_agent": set(),
    "sandbox_agent": set(),
    "report_agent": {"bound_datasources"},
    "data_clean_agent": {"bound_datasources"},
    "notification_agent": set(),
    "lowcode_builder_agent": {"bound_knowledge", "bound_apaas", "bound_apaas_menus", "bound_skills"},
    "image_gen_agent": set(),
    "video_gen_agent": set(),
    "api_agent": set(),
    "composite_agent": {
        "bound_datasources",
        "bound_apaas",
        "bound_apaas_menus",
        "bound_skills",
        "bound_knowledge",
        "bound_browser",
        "bound_mcp",
        "bound_openclaw",
    },
}

ALL_BINDING_FIELDS: set[str] = {
    "bound_datasources",
    "bound_apaas",
    "bound_apaas_menus",
    "bound_skills",
    "bound_mcp",
    "bound_browser",
    "bound_openclaw",
    "bound_knowledge",
}


def _validate_bindings(agent_type: str, config: dict[str, Any]) -> None:
    """校验 config 中绑定项是否在该 agent_type 的白名单内。"""
    allowed = AGENT_TYPE_ALLOWED_BINDINGS.get(agent_type, set())
    for field in ALL_BINDING_FIELDS:
        value = config.get(field)
        if value and field not in allowed:
            allow_text = ", ".join(sorted(allowed)) if allowed else "无"
            raise ValueError(
                f"智能体类型 {agent_type} 不支持绑定 {field}，允许的绑定项: {allow_text}"
            )


def _ensure_dir() -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)


def _default_config() -> dict[str, Any]:
    return {
        "system_prompt": "",
        "persona": "",
        "avatar": "",
        "llm_model_id": "",
        "llm_multimodal_enabled": False,
        "opening_message": "",
        "opening_questions": [],
        "skills": [],
        "datasource_notes": {},
        "bound_datasources": [],
        "bound_apaas": [],
        "bound_mcp": [],
        "bound_browser": [],
        "bound_openclaw": [],
        "bound_knowledge": [],
        "bound_apaas_menus": {},   # {system_id: ["菜单名1", "菜单名2"]} 实例级菜单白名单
        "bound_skills": [],        # 启用的 skill id 列表（空=全部）
        "embed_default": False,    # 会话悬浮窗是否默认打开本实例（全局仅一个为 True）
    }


def _normalize_agent_type(agent_type: str) -> str:
    raw = str(agent_type or "").strip()
    return AGENT_TYPE_ALIASES.get(raw, raw)


def _is_supported_agent_type(agent_type: str) -> bool:
    t = _normalize_agent_type(agent_type)
    if t in VALID_AGENT_TYPES:
        return True
    # 兜底：允许已注册的智能体类型，避免前后端枚举不同步导致阻断创建。
    try:
        from marsagent.core.registry import agent_registry

        return t in set(agent_registry.list_names() or [])
    except Exception:
        return False


class AgentInstanceStore:
    """智能体实例存储。有 MySQL 时用表，无则用 JSON 文件。"""

    def __init__(self) -> None:
        self._pool = None
        self._memory: dict[str, dict[str, Any]] = {}

    def init(self, pool: Any) -> None:
        self._pool = pool
        self._init_table()

    def _use_memory(self) -> bool:
        return self._pool is None

    def _init_table(self) -> None:
        if self._use_memory():
            return
        import pymysql
        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS agent_instances (
                        id VARCHAR(64) NOT NULL PRIMARY KEY,
                        name VARCHAR(128) NOT NULL,
                        description VARCHAR(512) DEFAULT '',
                        responsibility VARCHAR(512) DEFAULT '',
                        agent_type VARCHAR(64) NOT NULL,
                        config JSON NOT NULL,
                        created_by VARCHAR(64) NOT NULL DEFAULT '',
                        published TINYINT(1) NOT NULL DEFAULT 0,
                        enabled TINYINT(1) NOT NULL DEFAULT 1,
                        execution_count BIGINT NOT NULL DEFAULT 0,
                        last_executed_at DATETIME(3) NULL,
                        created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
                        updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
                        INDEX idx_created_by (created_by),
                        INDEX idx_agent_type (agent_type),
                        INDEX idx_published (published),
                        INDEX idx_enabled (enabled),
                        INDEX idx_execution_count (execution_count)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
                # 兼容已有老表结构
                with __import__("contextlib").suppress(Exception):
                    cur.execute("ALTER TABLE agent_instances ADD COLUMN execution_count BIGINT NOT NULL DEFAULT 0")
                with __import__("contextlib").suppress(Exception):
                    cur.execute("ALTER TABLE agent_instances ADD COLUMN last_executed_at DATETIME(3) NULL")
                with __import__("contextlib").suppress(Exception):
                    cur.execute("ALTER TABLE agent_instances ADD COLUMN responsibility VARCHAR(512) DEFAULT ''")
                with __import__("contextlib").suppress(Exception):
                    cur.execute("ALTER TABLE agent_instances ADD INDEX idx_execution_count (execution_count)")
            conn.commit()
        finally:
            conn.close()

    def list_instances(
        self,
        scope: str,
        current_username: str,
        is_admin: bool = False,
    ) -> list[dict[str, Any]]:
        """scope: my | published | all（all 仅管理员）"""
        if self._use_memory():
            items = list(self._memory.values())
            if scope == "my":
                items = [x for x in items if x.get("created_by") == current_username]
            elif scope == "published":
                items = [x for x in items if x.get("published") and x.get("enabled", True)]
            elif scope == "all" and is_admin:
                pass
            else:
                items = []
            out = []
            for x in items:
                r = dict(x)
                for k in ("created_at", "updated_at"):
                    if r.get(k) and hasattr(r[k], "isoformat"):
                        r[k] = r[k].isoformat()
                out.append(r)
            return sorted(out, key=lambda x: x.get("updated_at") or "", reverse=True)

        import pymysql
        conn = self._pool.connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                if scope == "my":
                    cur.execute(
                        "SELECT id, name, description, responsibility, agent_type, config, created_by, published, enabled, execution_count, last_executed_at, created_at, updated_at "
                        "FROM agent_instances WHERE created_by = %s ORDER BY updated_at DESC",
                        (current_username,),
                    )
                elif scope == "published":
                    cur.execute(
                        "SELECT id, name, description, responsibility, agent_type, config, created_by, published, enabled, execution_count, last_executed_at, created_at, updated_at "
                        "FROM agent_instances WHERE published = 1 AND enabled = 1 ORDER BY updated_at DESC",
                    )
                elif scope == "all" and is_admin:
                    cur.execute(
                        "SELECT id, name, description, responsibility, agent_type, config, created_by, published, enabled, execution_count, last_executed_at, created_at, updated_at "
                        "FROM agent_instances ORDER BY updated_at DESC",
                    )
                else:
                    return []
                rows = cur.fetchall()
            for r in rows:
                if isinstance(r.get("config"), str):
                    try:
                        r["config"] = json.loads(r["config"]) if r["config"] else {}
                    except Exception:
                        r["config"] = {}
                r["execution_count"] = int(r.get("execution_count") or 0)
                for k in ("created_at", "updated_at", "last_executed_at"):
                    if r.get(k) and hasattr(r[k], "isoformat"):
                        r[k] = r[k].isoformat()
            return rows
        finally:
            conn.close()

    def get(self, instance_id: str) -> dict[str, Any] | None:
        if self._use_memory():
            r = self._memory.get(instance_id)
            if r:
                r = dict(r)
                for k in ("created_at", "updated_at"):
                    if r.get(k) and hasattr(r[k], "isoformat"):
                        r[k] = r[k].isoformat()
            return r

        import pymysql
        conn = self._pool.connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(
                    "SELECT id, name, description, responsibility, agent_type, config, created_by, published, enabled, execution_count, last_executed_at, created_at, updated_at "
                    "FROM agent_instances WHERE id = %s",
                    (instance_id,),
                )
                r = cur.fetchone()
            if not r:
                return None
            if isinstance(r.get("config"), str):
                try:
                    r["config"] = json.loads(r["config"]) if r["config"] else {}
                except Exception:
                    r["config"] = {}
            r["execution_count"] = int(r.get("execution_count") or 0)
            for k in ("created_at", "updated_at", "last_executed_at"):
                if r.get(k) and hasattr(r[k], "isoformat"):
                    r[k] = r[k].isoformat()
            return r
        finally:
            conn.close()

    def create(
        self,
        name: str,
        agent_type: str,
        created_by: str,
        description: str = "",
        responsibility: str = "",
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        agent_type = _normalize_agent_type(agent_type)
        if not _is_supported_agent_type(agent_type):
            raise ValueError(f"不支持的 agent_type: {agent_type}")
        instance_id = uuid.uuid4().hex[:12]
        from marsagent.core.capability_contract import resolve_capability_contract
        from marsagent.core.skills_guard import validate_skill_conflicts

        contract = resolve_capability_contract(agent_type, config or {}, strict=True)
        cfg = contract.config
        if contract.dropped_bindings:
            logger.info(
                "agent_instance_create_dropped_unsupported_bindings",
                agent_type=agent_type,
                dropped_bindings=contract.dropped_bindings,
            )
        validate_skill_conflicts(cfg.get("skills"))

        if self._use_memory():
            now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
            rec = {
                "id": instance_id,
                "name": name,
                "description": description or "",
                "responsibility": responsibility or "",
                "agent_type": agent_type,
                "config": cfg,
                "created_by": created_by,
                "published": False,
                "enabled": True,
                "execution_count": 0,
                "last_executed_at": None,
                "created_at": now,
                "updated_at": now,
            }
            self._memory[instance_id] = rec
            _save_memory(self._memory)
            return dict(rec)

        import pymysql
        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO agent_instances (id, name, description, responsibility, agent_type, config, created_by, published, enabled, execution_count, last_executed_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 1, 0, NULL)",
                    (instance_id, name, description or "", responsibility or "", agent_type, json.dumps(cfg, ensure_ascii=False), created_by),
                )
            conn.commit()
            return self.get(instance_id) or {}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _clear_embed_default_except(self, instance_id: str) -> None:
        """将会话窗口默认打开标记从其他实例清除，保证全局仅一个为 True。"""
        if self._use_memory():
            for iid, r in list(self._memory.items()):
                if iid == instance_id:
                    continue
                cfg = r.get("config") or {}
                if isinstance(cfg, dict) and cfg.get("embed_default"):
                    cfg = dict(cfg)
                    cfg["embed_default"] = False
                    r["config"] = cfg
            _save_memory(self._memory)
            return
        import pymysql
        conn = self._pool.connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(
                    "SELECT id, config FROM agent_instances WHERE id != %s",
                    (instance_id,),
                )
                rows = cur.fetchall()
            for row in rows:
                cfg = row.get("config") or {}
                if isinstance(cfg, str):
                    try:
                        cfg = json.loads(cfg) if cfg else {}
                    except Exception:
                        cfg = {}
                if not cfg.get("embed_default"):
                    continue
                cfg = dict(cfg)
                cfg["embed_default"] = False
                with conn.cursor() as c:
                    c.execute(
                        "UPDATE agent_instances SET config = %s WHERE id = %s",
                        (json.dumps(cfg, ensure_ascii=False), row["id"]),
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_embed_default_instance_id(self) -> str | None:
        """返回 config.embed_default 为 True 的实例 id，若无则 None。"""
        if self._use_memory():
            for r in self._memory.values():
                cfg = r.get("config") or {}
                if isinstance(cfg, dict) and cfg.get("embed_default"):
                    return r.get("id")
            return None
        import pymysql
        conn = self._pool.connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT id, config FROM agent_instances")
                for row in cur.fetchall():
                    cfg = row.get("config") or {}
                    if isinstance(cfg, str):
                        try:
                            cfg = json.loads(cfg) if cfg else {}
                        except Exception:
                            cfg = {}
                    if cfg.get("embed_default"):
                        return row.get("id")
            return None
        finally:
            conn.close()

    def update(
        self,
        instance_id: str,
        current_username: str,
        is_admin: bool,
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        rec = self.get(instance_id)
        if not rec:
            return None
        if not is_admin and rec.get("created_by") != current_username:
            return None

        allowed = {"name", "description", "responsibility", "config", "published", "enabled"}
        updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
        if "config" in updates and isinstance(updates["config"], dict):
            from marsagent.core.capability_contract import resolve_capability_contract
            from marsagent.core.skills_guard import validate_skill_conflicts

            contract = resolve_capability_contract(str(rec.get("agent_type") or ""), updates["config"], strict=True)
            updates["config"] = contract.config
            if contract.dropped_bindings:
                logger.info(
                    "agent_instance_update_dropped_unsupported_bindings",
                    instance_id=instance_id,
                    agent_type=str(rec.get("agent_type") or ""),
                    dropped_bindings=contract.dropped_bindings,
                )
            validate_skill_conflicts(updates["config"].get("skills"))
            if updates["config"].get("embed_default"):
                self._clear_embed_default_except(instance_id)

        if self._use_memory():
            for k, v in updates.items():
                rec[k] = v
            from datetime import datetime, timezone
            rec["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._memory[instance_id] = rec
            _save_memory(self._memory)
            return rec

        import pymysql
        conn = self._pool.connection()
        try:
            set_parts = []
            values = []
            if "name" in updates:
                set_parts.append("name = %s"); values.append(updates["name"])
            if "description" in updates:
                set_parts.append("description = %s"); values.append(updates["description"])
            if "responsibility" in updates:
                set_parts.append("responsibility = %s"); values.append(updates["responsibility"])
            if "config" in updates:
                set_parts.append("config = %s"); values.append(json.dumps(updates["config"], ensure_ascii=False))
            if "published" in updates:
                set_parts.append("published = %s"); values.append(1 if updates["published"] else 0)
            if "enabled" in updates:
                set_parts.append("enabled = %s"); values.append(1 if updates["enabled"] else 0)
            if not set_parts:
                return self.get(instance_id)
            values.append(instance_id)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE agent_instances SET " + ", ".join(set_parts) + " WHERE id = %s",
                    values,
                )
            conn.commit()
            return self.get(instance_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def delete(self, instance_id: str, current_username: str, is_admin: bool) -> bool:
        rec = self.get(instance_id)
        if not rec:
            return False
        if not is_admin and rec.get("created_by") != current_username:
            return False

        if self._use_memory():
            self._memory.pop(instance_id, None)
            _save_memory(self._memory)
            return True

        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM agent_instances WHERE id = %s", (instance_id,))
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def record_execution(self, instance_id: str) -> bool:
        """记录实例执行次数。"""
        if self._use_memory():
            rec = self._memory.get(instance_id)
            if not rec:
                return False
            rec["execution_count"] = int(rec.get("execution_count") or 0) + 1
            rec["last_executed_at"] = __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ).isoformat()
            self._memory[instance_id] = rec
            _save_memory(self._memory)
            return True

        conn = self._pool.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE agent_instances "
                    "SET execution_count = execution_count + 1, last_executed_at = CURRENT_TIMESTAMP(3) "
                    "WHERE id = %s",
                    (instance_id,),
                )
                ok = cur.rowcount > 0
            conn.commit()
            return ok
        except Exception:
            conn.rollback()
            return False
        finally:
            conn.close()


# 无 MySQL 时从 JSON 加载
def _load_memory() -> dict[str, dict[str, Any]]:
    _ensure_dir()
    if not CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        for rec in data.values():
            if isinstance(rec, dict):
                rec.setdefault("execution_count", 0)
                rec.setdefault("last_executed_at", None)
                rec.setdefault("responsibility", "")
        return data
    except Exception:
        return {}


def _save_memory(data: dict[str, dict[str, Any]]) -> None:
    _ensure_dir()
    CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


agent_instance_store = AgentInstanceStore()


def _migrate_json_to_mysql_if_empty(pool: Any) -> None:
    """当 MySQL 表为空且存在 JSON 文件时，将 JSON 中的实例导入 MySQL，避免「智能体用不了」。"""
    import pymysql
    conn = pool.connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM agent_instances")
            row = cur.fetchone()
            if row and int(row.get("n", 0) or 0) > 0:
                return
        data = _load_memory()
        if not data:
            return
        for instance_id, rec in data.items():
            if not isinstance(rec, dict) or not rec.get("id"):
                continue
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM agent_instances WHERE id = %s",
                    (instance_id,),
                )
                if cur.fetchone():
                    continue
            cfg = rec.get("config") or {}
            if isinstance(cfg, str):
                try:
                    cfg = json.loads(cfg) if cfg else {}
                except Exception:
                    cfg = {}
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO agent_instances (id, name, description, responsibility, agent_type, config, created_by, published, enabled, execution_count, last_executed_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL)",
                    (
                        rec.get("id", instance_id),
                        rec.get("name", ""),
                        rec.get("description", ""),
                        rec.get("responsibility", ""),
                        rec.get("agent_type", ""),
                        json.dumps(cfg, ensure_ascii=False),
                        rec.get("created_by", "admin"),
                        1 if rec.get("published") else 0,
                        1 if rec.get("enabled", True) else 0,
                        int(rec.get("execution_count", 0) or 0),
                    ),
                )
            conn.commit()
            logger.info("agent_instance_migrated_from_json", instance_id=instance_id, name=rec.get("name"))
    except Exception as e:
        logger.warning("agent_instance_migrate_json_to_mysql_failed", error=str(e))
    finally:
        conn.close()


def init_agent_instance_store(pool: Any | None) -> None:
    """应用启动时调用。有 pool 用 MySQL，无则用内存 + JSON 持久化。"""
    if pool is not None:
        agent_instance_store.init(pool)
        _migrate_json_to_mysql_if_empty(pool)
        logger.info("agent_instance_store_mysql_initialized")
    else:
        agent_instance_store._pool = None
        agent_instance_store._memory = _load_memory()
        logger.info("agent_instance_store_using_json", path=str(CONFIG_FILE))
