"""数据库工具：多数据源连接管理、SQL 执行、Schema 发现。"""

from __future__ import annotations

import re
import time
from typing import Any

import sqlalchemy
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from marsagent.models.schemas import DataSourceConfig
from marsagent.utils.exceptions import DataSourceNotFoundError, QueryExecutionError
from marsagent.utils.helpers import is_dangerous_sql
from marsagent.utils.pool_monitor import pool_monitor
from marsagent.utils.telemetry import record_db_call
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class DatabaseManager:
    """数据库连接管理器：管理多个数据源的连接池。"""

    def __init__(self) -> None:
        self._engines: dict[str, Engine] = {}
        self._configs: dict[str, DataSourceConfig] = {}

    def add_datasource(self, config: DataSourceConfig) -> None:
        """注册数据源。"""
        engine = create_engine(
            config.connection_url,
            pool_size=config.max_connections,
            pool_recycle=3600,
            echo=False,
        )
        self._engines[config.id] = engine
        self._configs[config.id] = config
        pool_monitor.attach_engine(config.id, engine)
        logger.info("datasource_added", ds_id=config.id, name=config.name, type=config.type)

    def remove_datasource(self, ds_id: str) -> None:
        """移除数据源。"""
        if ds_id in self._engines:
            self._engines[ds_id].dispose()
            del self._engines[ds_id]
            del self._configs[ds_id]

    def get_engine(self, ds_id: str) -> Engine:
        """获取指定数据源的引擎。"""
        if ds_id not in self._engines:
            raise DataSourceNotFoundError(f"数据源 {ds_id} 未注册")
        return self._engines[ds_id]

    def list_datasources(self) -> list[DataSourceConfig]:
        """列出所有数据源配置。"""
        return list(self._configs.values())

    def pool_metrics(self) -> dict[str, dict[str, Any]]:
        """获取全部数据源连接池指标。"""
        return pool_monitor.snapshot_all()

    def test_connection(self, ds_id: str) -> bool:
        """测试数据源连接。"""
        try:
            engine = self.get_engine(ds_id)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as e:
            logger.error("datasource_test_failed", ds_id=ds_id, error=str(e))
            return False

    def get_database_name(self, ds_id: str) -> str | None:
        """获取当前连接的实际数据库/ schema 名（供 INFORMATION_SCHEMA 等查询使用）。"""
        try:
            engine = self.get_engine(ds_id)
            db = getattr(engine.url, "database", None)
            if db:
                return db
            # URL 中未指定时，MySQL 可用 SELECT DATABASE()
            config = self._configs.get(ds_id)
            if config and config.type.value == "mysql":
                with engine.connect() as conn:
                    row = conn.execute(text("SELECT DATABASE()")).fetchone()
                    return row[0] if row and row[0] else None
            return None
        except Exception as e:
            logger.warning("get_database_name_failed", ds_id=ds_id, error=str(e))
            return None

    def get_schema(self, ds_id: str, respect_filter: bool = True) -> dict[str, Any]:
        """获取数据库 Schema（表、列、类型、注释）。

        Args:
            ds_id: 数据源 ID
            respect_filter: 是否只返回 included_tables 中的表（默认 True）
        """
        engine = self.get_engine(ds_id)
        config = self._configs.get(ds_id)

        # 获取接入的表过滤列表
        included_tables: list[str] = []
        if respect_filter and config and config.included_tables:
            included_tables = [t.lower() for t in config.included_tables]

        # MySQL: 使用批量 INFORMATION_SCHEMA 查询（避免 N+1 往返）
        if config and config.type.value == "mysql":
            return self._get_schema_mysql_batch(engine, ds_id, included_tables)

        # SQLite 等本地数据库: 使用 Inspector（无网络延迟问题）
        return self._get_schema_inspector(engine, included_tables)

    def _get_schema_mysql_batch(
        self, engine: Engine, ds_id: str, included_tables: list[str]
    ) -> dict[str, Any]:
        """MySQL 批量 Schema 查询：3 条 SQL 替代 180+ 次 Inspector 调用。"""
        db_name = self.get_database_name(ds_id)
        if not db_name:
            # fallback to inspector
            return self._get_schema_inspector(engine, included_tables)

        schema_info: dict[str, Any] = {"tables": []}
        with engine.connect() as conn:
            # 1) 批量获取所有表名 + 注释
            table_rows = conn.execute(text(
                "SELECT TABLE_NAME, TABLE_COMMENT "
                "FROM INFORMATION_SCHEMA.TABLES "
                "WHERE TABLE_SCHEMA = :db AND TABLE_TYPE = 'BASE TABLE' "
                "ORDER BY TABLE_NAME"
            ), {"db": db_name}).fetchall()

            # 2) 批量获取所有列信息
            col_rows = conn.execute(text(
                "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, "
                "COLUMN_COMMENT, COLUMN_KEY "
                "FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA = :db "
                "ORDER BY TABLE_NAME, ORDINAL_POSITION"
            ), {"db": db_name}).fetchall()

        # 索引列信息
        col_map: dict[str, list[dict]] = {}
        pk_map: dict[str, list[str]] = {}
        for row in col_rows:
            tname = row[0]
            col_map.setdefault(tname, []).append({
                "name": row[1],
                "type": row[2],
                "nullable": row[3] == "YES",
                "comment": row[4] or "",
            })
            if row[5] == "PRI":
                pk_map.setdefault(tname, []).append(row[1])

        # 组装结果
        for row in table_rows:
            tname = row[0]
            if included_tables and tname.lower() not in included_tables:
                continue
            schema_info["tables"].append({
                "name": tname,
                "comment": row[1] or "",
                "columns": col_map.get(tname, []),
                "primary_keys": pk_map.get(tname, []),
            })

        return schema_info

    def _get_schema_inspector(
        self, engine: Engine, included_tables: list[str]
    ) -> dict[str, Any]:
        """通用 Inspector Schema 查询（适用于 SQLite 等本地数据库）。"""
        inspector = inspect(engine)
        schema_info: dict[str, Any] = {"tables": []}

        all_tables = inspector.get_table_names()
        for table_name in all_tables:
            if included_tables and table_name.lower() not in included_tables:
                continue
            columns = []
            for col in inspector.get_columns(table_name):
                columns.append({
                    "name": col["name"],
                    "type": str(col["type"]),
                    "nullable": col.get("nullable", True),
                    "comment": col.get("comment", ""),
                })

            try:
                pk = inspector.get_pk_constraint(table_name)
                pk_cols = pk.get("constrained_columns", []) if pk else []
            except Exception:
                pk_cols = []

            try:
                table_comment = inspector.get_table_comment(table_name).get("text", "")
            except Exception:
                table_comment = ""

            schema_info["tables"].append({
                "name": table_name,
                "comment": table_comment,
                "columns": columns,
                "primary_keys": pk_cols,
            })

        return schema_info

    def get_schema_text(self, ds_id: str) -> str:
        """获取数据库 Schema 的可读文本（供 LLM 使用）。"""
        schema = self.get_schema(ds_id)
        lines = []
        db_name = self.get_database_name(ds_id)
        if db_name:
            lines.append(f"当前数据库名（查询 INFORMATION_SCHEMA 时 TABLE_SCHEMA 必须使用此值，不要猜测）: {db_name}")
            lines.append("")
        allowed = [t["name"] for t in schema["tables"]]
        if allowed:
            lines.append(f"仅允许访问的表（共{len(allowed)}张）: {', '.join(allowed)}。查询 INFORMATION_SCHEMA 时必须在 WHERE 中加 TABLE_NAME IN ({', '.join(repr(t) for t in allowed)})。")
            lines.append("")
        for table in schema["tables"]:
            comment = f" -- {table['comment']}" if table.get("comment") else ""
            lines.append(f"表: {table['name']}{comment}")
            for col in table["columns"]:
                col_comment = f" -- {col['comment']}" if col.get("comment") else ""
                nullable = "NULL" if col["nullable"] else "NOT NULL"
                pk_mark = " [PK]" if col["name"] in table.get("primary_keys", []) else ""
                lines.append(f"  {col['name']} {col['type']} {nullable}{pk_mark}{col_comment}")
            lines.append("")
        return "\n".join(lines)

    def execute_query(
        self,
        ds_id: str,
        sql: str,
        params: dict[str, Any] | None = None,
        max_rows: int = 10000,
        trace_id: str = "",
    ) -> dict[str, Any]:
        """执行 SQL 查询并返回结果。

        Args:
            ds_id: 数据源 ID。
            sql: SQL 查询语句。
            params: 查询参数。
            max_rows: 最大返回行数。

        Returns:
            包含 columns, rows, row_count 的字典。

        Raises:
            QueryExecutionError: SQL 执行失败。
        """
        # 安全检查：禁止 DDL/DCL/写操作/多语句，防止 SQL 注入与误操作（参数化查询由调用方通过 params 传入）
        if is_dangerous_sql(sql):
            raise QueryExecutionError(f"禁止执行危险 SQL 操作: {sql[:100]}...")
        config = self._configs.get(ds_id)

        # 部分表接入：对 INFORMATION_SCHEMA 查询强制只返回已接入表
        if config and config.included_tables and "INFORMATION_SCHEMA" in sql.upper():
            if "TABLE_NAME IN" not in sql.upper():
                quoted = ", ".join(f"'{t}'" for t in config.included_tables)
                sql = re.sub(
                    r"(\bWHERE\s+TABLE_SCHEMA\s*=\s*'[^']*')",
                    r"\1 AND TABLE_NAME IN (" + quoted + ")",
                    sql,
                    count=1,
                    flags=re.IGNORECASE,
                )
                logger.debug("db_query_information_schema_filtered", included_tables=config.included_tables)

        engine = self.get_engine(ds_id)

        started = time.perf_counter()
        try:
            with engine.connect() as conn:
                result = conn.execute(text(sql), params or {})
                payload: dict[str, Any]
                if result.returns_rows:
                    columns = list(result.keys())
                    rows = [dict(row._mapping) for row in result.fetchmany(max_rows)]
                    payload = {
                        "columns": columns,
                        "rows": rows,
                        "row_count": len(rows),
                        "truncated": len(rows) >= max_rows,
                    }
                else:
                    payload = {
                        "columns": [],
                        "rows": [],
                        "row_count": result.rowcount,
                        "truncated": False,
                    }
                record_db_call(
                    datasource_id=ds_id,
                    success=True,
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                    trace_id=trace_id,
                    sql_preview=sql,
                )
                return payload

        except Exception as e:
            record_db_call(
                datasource_id=ds_id,
                success=False,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
                error_code="QUERY_EXECUTION_ERROR",
                trace_id=trace_id,
                sql_preview=sql,
            )
            raise QueryExecutionError(f"SQL 执行失败: {e}") from e

    def close_all(self) -> None:
        """关闭所有数据源连接。"""
        for ds_id, engine in self._engines.items():
            engine.dispose()
            logger.info("datasource_closed", ds_id=ds_id)
        self._engines.clear()
        self._configs.clear()


# 全局单例
db_manager = DatabaseManager()
