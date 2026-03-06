"""数据库智能体：多数据源查询、Text-to-SQL、数据分析与可视化。"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.chart_tools import auto_chart_from_data
from marsagent.tools.db_tools import db_manager
from marsagent.config.semantic_guard_store import get_semantic_guard_config
from marsagent.core.semantic_guard import check_execution_consistency, SEMANTIC_GUARD_PARAM
from marsagent.utils.helpers import is_dangerous_sql
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

TEXT_TO_SQL_PROMPT = """你是一个专业的 SQL 生成器。根据用户的自然语言描述，生成准确的 SQL 查询语句。

## 数据库 Schema

{schema}

## 规则

1. 只生成 SELECT 查询，禁止 INSERT/UPDATE/DELETE/DROP 等写操作
2. 生成的 SQL 必须兼容目标数据库方言
3. 如需查询表列表或元数据（如 INFORMATION_SCHEMA），必须使用上文「当前数据库名」且仅限「仅允许访问的表」中的表（WHERE 中加 TABLE_NAME IN (...)）
4. 若用户问「有哪些数据」「接入的表的数据」，应优先生成查询业务表样本的 SQL（如 SELECT * FROM 某张表 LIMIT 5），只能查上文列出的表
5. 如果需要聚合，默认使用合理的分组
6. 限制结果集大小（默认 LIMIT 1000）
7. 使用中文别名让结果易读
8. 只能生成一条 SELECT 语句。禁止用分号拼接多条 SQL（如禁止「SELECT a; SELECT b」），否则执行会报错。
9. **状态过滤（谨慎）**：若表中**明确**存在表示状态的列（如 status、state、enabled、is_active），且 schema 或注释能看出「有效」取值（如 ACTIVE、1、enabled=1），用户问「有多少」「列出」「可用」「活跃」时可加 WHERE 使统计与列表一致。**若无法从 schema 确定状态列名或取值，不要臆测**，否则易导致查询结果为 0；此时不加状态条件，直接查全部（如 SELECT COUNT(*) FROM 表 或 SELECT * FROM 表 LIMIT N），在总结中说明「共 X 条」即可。

## 输出

只返回一条纯 SQL 语句，不要包含任何解释、markdown 标记或第二条 SQL。"""

ANALYSIS_PROMPT = """请对以下查询结果进行分析，生成**简洁、抓住重点**的中文总结。

查询: {query}
列: {columns}
数据（前20行）:
{sample_data}
总行数: {row_count}

要求：
1. **先给关键数字和结论**（如「共 X 条」、主要结论），再简短展开；避免冗长铺垫，少说废话。
2. **数量必须与总行数一致**：回复里提到的条数必须等于上述「总行数」。若结果有 status/状态 列，写出各取值条数即可。
3. 关键发现（趋势、异常、排名等）用一两句概括。
4. 若用户问「列出来」，概括主要字段或前几条并注明「共 X 条」即可。"""


@agent_registry.register
class DBAgent(BaseAgent):
    """数据库智能体，负责多数据源的查询和分析。

    能力：
    - 根据自然语言生成 SQL（Text-to-SQL）
    - 执行 SQL 查询并返回结构化数据
    - 自动生成可视化图表
    - 数据分析与文字总结
    """

    name = "db_agent"
    description = "数据库智能体：连接多种数据库，根据自然语言生成SQL查询，执行分析并生成图表"

    def get_capabilities(self) -> list[AgentCapability]:
        """动态生成能力，包含已接入的数据源信息。"""
        datasources = db_manager.list_datasources()
        base_keywords = ["数据库", "查询", "SQL", "表", "数据", "统计", "汇总", "报表"]

        caps = []
        all_keywords = list(base_keywords)

        if datasources:
            for ds in datasources:
                ds_keywords = [ds.name, ds.id, ds.type.value if hasattr(ds.type, 'value') else str(ds.type)]
                if ds.description:
                    ds_keywords.extend([w for w in ds.description.replace("，", " ").replace("、", " ").split() if len(w) >= 2])
                all_keywords.extend(ds_keywords)

                caps.append(AgentCapability(
                    name=f"数据库:{ds.name}",
                    description=f"查询「{ds.name}」({ds.type}) 数据库。{ds.description or ''}（数据源ID: {ds.id}）",
                    input_types=["text", "sql"],
                    output_types=["table", "chart", "summary"],
                    keywords=ds_keywords + ["数据库", "查询"],
                    priority=10,
                ))

            ds_names = "、".join([ds.name for ds in datasources])
            caps.insert(0, AgentCapability(
                name="数据库查询",
                description=f"通过 SQL 查询已接入的数据库。已接入: {ds_names}。调用时请在 parameters 中传 datasource_id 指定数据源。",
                input_types=["text", "sql"],
                output_types=["table", "chart", "summary"],
                keywords=list(set(all_keywords)),
                priority=10,
            ))
        else:
            caps.append(AgentCapability(
                name="数据库查询",
                description="通过 SQL 查询数据库（当前未接入任何数据源）",
                input_types=["text", "sql"],
                output_types=["table", "chart", "summary"],
                keywords=base_keywords,
                priority=10,
            ))

        caps.append(AgentCapability(
            name="数据分析",
            description="对查询结果进行统计分析，生成图表和文字总结",
            input_types=["table"],
            output_types=["chart", "summary"],
            keywords=["分析", "趋势", "对比", "同比", "环比", "排名", "top"],
        ))
        return caps

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行数据库查询任务。若 task.parameters 含 instance_config.bound_datasources，则仅使用该实例接入的数据源。"""
        instruction = task.instruction
        params = task.parameters
        trace_id = str(params.get("_trace_id") or "").strip()
        ds_id = params.get("datasource_id", "")

        instance_config = params.get("instance_config") or {}
        bound_datasources = instance_config.get("bound_datasources")
        if bound_datasources is not None and len(bound_datasources) == 0:
            return AgentResult(
                success=False,
                error="该智能体未接入任何数据源，请在配置中至少选择一个数据源",
            )
        bound_datasources = list(bound_datasources or [])

        datasources = db_manager.list_datasources()
        if bound_datasources:
            datasources = [ds for ds in datasources if ds.id in bound_datasources]
            if not datasources:
                return AgentResult(
                    success=False,
                    error="该智能体实例未接入可用的数据源，或所选数据源未就绪",
                )

        if not ds_id and datasources:
            # 检查指令中是否提到了某个数据源的 ID 或名称
            instruction_lower = instruction.lower()
            for ds in datasources:
                if ds.id.lower() in instruction_lower or ds.name.lower() in instruction_lower:
                    ds_id = ds.id
                    break
            if not ds_id:
                ds_id = datasources[0].id

        if bound_datasources and ds_id and ds_id not in bound_datasources:
            return AgentResult(
                success=False,
                error=f"该智能体实例未接入数据源 {ds_id}，仅可使用已接入的数据源",
            )

        if not ds_id:
            return AgentResult(
                success=False,
                error="没有可用的数据源，请先配置数据库连接",
            )

        # 0. 配置优先：用户询问「有哪些表/接入了哪些数据」时，直接返回接入表清单，不现查数据库
        original_user_message = str(params.get("_user_message") or "")
        catalog_intent_text = original_user_message or instruction
        ds_config = next((c for c in db_manager.list_datasources() if c.id == ds_id), None)
        if self._wants_table_catalog_only(catalog_intent_text):
            catalog_result = self._build_config_table_catalog_result(ds_id, ds_config)
            if catalog_result is not None:
                return catalog_result

        # 1. 获取 Schema（含仅接入表）
        try:
            schema = db_manager.get_schema(ds_id)
            schema_text = db_manager.get_schema_text(ds_id)
        except Exception as e:
            return AgentResult(success=False, error=f"获取数据库结构失败: {e}")

        # 1.5 专路：用户问「接入的表有哪些数据」时，对每张接入表取样本并合并返回
        want_sample_data = (
            "有哪些数据" in instruction or "接入的表" in instruction or "部分表" in instruction
        ) and schema.get("tables") and len(schema["tables"]) <= 15
        if want_sample_data and not params.get("sql"):
            result = await self._fetch_included_tables_sample(ds_id, instruction, schema)
            if result is not None:
                return result

        # 2. 生成 SQL（如果指令不是直接的 SQL）
        # 仅根据用户原始问句决定是否“只返回原始结果”，避免被规划文案（如“不聚合”）误伤。
        raw_intent_text = original_user_message or instruction
        want_raw_only = self._wants_raw_result_only(raw_intent_text)
        sql = params.get("sql", "")
        if not sql:
            # 2.1 若用户说「列出来/能列出来清单吗」且上一轮刚查过某表，直接复用上轮表做 SELECT * 列出
            sql, _ = self._try_list_previous_table(
                instruction, ds_id, schema.get("tables", []), task.context or {}
            )
            if not sql:
                table_hint = self._detect_table_hint(instruction, schema.get("tables", []))
                last_execution = (task.context or {}).get("last_execution")
                sql = await self._text_to_sql(
                    instruction,
                    schema_text,
                    table_hint=table_hint,
                    raw_result_only=want_raw_only,
                    last_execution=last_execution,
                )

        if not sql:
            return AgentResult(success=False, error="无法生成 SQL 查询")

        # 3. 安全检查与审计：禁止 DDL/DCL/写操作/多语句，敏感操作记录审计日志
        if is_dangerous_sql(sql):
            logger.warning(
                "db_agent_dangerous_sql_blocked",
                datasource_id=ds_id,
                trace_id=trace_id,
                sql_preview=sql[:200],
                reason="dangerous_sql",
            )
            return AgentResult(
                success=False,
                error=f"检测到危险 SQL 操作，已阻止执行: {sql[:200]}",
            )

        # 3.5 口径守卫：规划/用户意图与 SQL 在关键口径上一致，不一致时告警或拒绝
        plan_terms = params.get(SEMANTIC_GUARD_PARAM) or []
        if plan_terms:
            guard_cfg = get_semantic_guard_config()
            if guard_cfg.get("enabled", True):
                ok, drift_msgs = check_execution_consistency(plan_terms, sql, execution_type="sql")
                if not ok:
                    reject = guard_cfg.get("reject_on_drift", False)
                    if reject:
                        return AgentResult(
                            success=False,
                            error="；".join(drift_msgs[:3]) if drift_msgs else "查询语义偏移：执行与规划口径不一致，已拒绝执行。",
                        )
                    # 仅告警，继续执行
                    logger.warning("db_agent_semantic_guard_drift", drift_messages=drift_msgs, sql_preview=sql[:200])

        logger.info("db_agent_executing_sql", ds_id=ds_id, sql=sql[:200], trace_id=trace_id)

        # 4. 执行查询（带自修复重试）
        max_sql_retries = 2
        last_error = ""
        sql_attempt = 0
        query_result: dict[str, Any] | None = None
        for sql_attempt in range(max_sql_retries + 1):
            try:
                query_result = db_manager.execute_query(ds_id, sql, trace_id=trace_id)
                last_error = ""
                break
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    "db_agent_sql_execution_failed",
                    attempt=sql_attempt + 1,
                    sql=sql[:200],
                    error=last_error[:200],
                )
                if sql_attempt < max_sql_retries:
                    fixed_sql = await self._reflect_and_fix_sql(sql, last_error, schema_text, instruction)
                    if fixed_sql and not is_dangerous_sql(fixed_sql):
                        logger.info(
                            "db_agent_sql_auto_fixed",
                            attempt=sql_attempt + 1,
                            original_sql=sql[:100],
                            fixed_sql=fixed_sql[:100],
                        )
                        sql = fixed_sql
                        continue
                break
        if last_error or not isinstance(query_result, dict):
            return AgentResult(
                success=False,
                error=f"SQL 执行失败（已尝试 {sql_attempt + 1} 次）: {last_error or 'unknown error'}",
                metadata={"datasource_id": ds_id, "sql": sql, "retries": sql_attempt + 1},
            )

        columns = query_result["columns"]
        rows = query_result["rows"]

        # 5. 生成图表（用户明确「不要聚合/完整结果集」时不自动出图，避免误读成「做分析」）
        want_raw_only = self._wants_raw_result_only(raw_intent_text)
        charts = [] if want_raw_only else auto_chart_from_data(
            title=instruction[:50],
            columns=columns,
            rows=rows,
        )

        # 6. 生成总结（要完整结果集时用简短「共 N 条」式，不写统计分析）
        if want_raw_only:
            summary = self._format_raw_result_summary(columns, rows, query_result["row_count"])
        else:
            summary = await self._generate_analysis(instruction, columns, rows, query_result["row_count"])

        return AgentResult(
            success=True,
            data={"columns": columns, "rows": rows[:100], "sql": sql, "row_count": query_result["row_count"]},
            summary=summary,
            charts=charts,
            metadata={"datasource_id": ds_id, "sql": sql},
        )

    def _wants_raw_result_only(self, instruction: str) -> bool:
        """用户是否明确要求「完整结果集、不要聚合/分析」。"""
        if not instruction:
            return False
        t = instruction.strip().replace(" ", "").replace("？", "?").lower()
        keywords = (
            "不要聚合", "完整结果集", "全部数据", "不要分析", "不要统计",
            "返回完整", "所有字段", "全部记录", "列出全部", "不要分类",
        )
        return any(k in t for k in keywords)

    def _wants_table_catalog_only(self, instruction: str) -> bool:
        """是否是「只要表清单/接入表目录」类请求。"""
        if not instruction:
            return False
        t = instruction.strip().replace(" ", "").replace("？", "?").lower()
        positive_keywords = (
            "有哪些表", "哪些表", "表清单", "表目录", "列出表", "接入的表",
            "数据源里有什么表", "数据库里有什么表", "有哪些数据表", "已接入表",
            "多少张表", "有多少张表", "表数量",
        )
        data_catalog_hints = (
            "数据库中有哪些数据",
            "数据库里有哪些数据",
            "接入了哪些数据",
            "系统里有哪些数据",
        )
        detail_keywords = (
            "字段", "列名", "样本", "示例", "前5行", "前10行", "行数",
            "分析", "top", "排序", "groupby", "聚合",
        )
        if any(k in t for k in detail_keywords):
            return False
        if any(k in t for k in positive_keywords):
            return True
        # 对「有哪些数据」做保守判定：同时出现“数据库/数据源”与“有哪些数据”
        if ("数据库" in t or "数据源" in t) and any(k in t for k in data_catalog_hints):
            return True
        return False

    def _build_config_table_catalog_result(
        self, ds_id: str, ds_config: Any | None
    ) -> AgentResult | None:
        """基于数据源配置返回接入表清单（不访问数据库）。"""
        if not ds_config:
            return None

        included = list(getattr(ds_config, "included_tables", []) or [])
        source = "config"
        if not included:
            # included_tables 为空表示“全表接入”，优先使用快照目录。
            included = list(getattr(ds_config, "catalog_tables", []) or [])
            source = "catalog_snapshot"
        if not included:
            # 若快照尚未生成，做一次回填并持久化，后续请求即可走配置直出。
            try:
                schema = db_manager.get_schema(ds_id, respect_filter=False)
                included = [t.get("name", "") for t in schema.get("tables", []) if t.get("name")]
                if included:
                    ds_config.catalog_tables = included
                    from marsagent.config.datasource_config import datasource_config
                    datasource_config.add_datasource(ds_config)
                    datasource_config.save_to_file()
                    source = "catalog_snapshot_refreshed"
            except Exception:
                return None
        if not included:
            return None

        # 去重并保持稳定顺序
        included_codes = [str(t).strip() for t in included if str(t).strip()]
        included_codes = list(dict.fromkeys(included_codes))
        if not included_codes:
            return None

        detail_raw = list(getattr(ds_config, "catalog_table_details", []) or [])
        detail_map: dict[str, dict[str, str]] = {}
        for d in detail_raw:
            if not isinstance(d, dict):
                continue
            code = str(d.get("table_code") or d.get("table_name_code") or d.get("code") or "").strip()
            if not code:
                continue
            detail_map[code] = {
                "table_name": str(d.get("table_name") or d.get("name") or "").strip(),
                "table_comment": str(d.get("table_comment") or d.get("comment") or "").strip(),
            }

        rows: list[dict[str, str]] = []
        for code in included_codes:
            meta = detail_map.get(code, {})
            comment = self._normalize_table_comment(meta.get("table_comment", ""))
            table_name = (meta.get("table_name") or "").strip() or self._derive_table_name(code, comment)
            rows.append({
                "table_name": table_name,
                "table_code": code,
                "table_comment": comment,
                "source": source,
            })

        # 兼容老配置：若缺失目录明细则回写，后续无需重复推导。
        need_persist_details = not detail_raw or len(detail_map) < len(rows)
        if need_persist_details:
            try:
                ds_config.catalog_table_details = [
                    {
                        "table_name": r["table_name"],
                        "table_code": r["table_code"],
                        "table_comment": r["table_comment"],
                    }
                    for r in rows
                ]
                from marsagent.config.datasource_config import datasource_config
                datasource_config.add_datasource(ds_config)
                datasource_config.save_to_file()
            except Exception:
                pass

        summary_lines = [
            f"数据源「{ds_config.name}」当前接入 {len(rows)} 张表。",
            "以下按「表名称 / 表编码 / 表说明」展示：",
            "",
            "| 表名称 | 表编码 | 表说明 |",
            "| --- | --- | --- |",
        ]
        for r in rows:
            summary_lines.append(
                "| "
                + " | ".join(
                    [
                        self._escape_markdown_cell(r["table_name"] or "未命名"),
                        self._escape_markdown_cell(r["table_code"] or "-"),
                        self._escape_markdown_cell(r["table_comment"] or "暂无说明"),
                    ]
                )
                + " |"
            )
        summary = "\n".join(summary_lines)

        return AgentResult(
            success=True,
            data={
                "columns": ["table_name", "table_code", "table_comment", "source"],
                "rows": rows,
                "row_count": len(rows),
                "sql": "(config_table_catalog)",
            },
            summary=summary,
            charts=[],
            metadata={"datasource_id": ds_id, "mode": "config_table_catalog", "catalog_source": source},
        )

    def _normalize_table_comment(self, comment: str) -> str:
        """统一表说明文本，避免空白注释影响展示。"""
        return str(comment or "").replace("\n", " ").strip()

    def _derive_table_name(self, table_code: str, table_comment: str) -> str:
        """根据表编码+注释生成业务可读名称。"""
        comment = self._normalize_table_comment(table_comment)
        if comment:
            for sep in ("，", ",", "（", "("):
                if sep in comment:
                    head = comment.split(sep, 1)[0].strip()
                    if head:
                        return head
            return comment
        code = str(table_code or "").strip()
        if not code:
            return ""
        parts = [p for p in code.replace("-", "_").split("_") if p]
        if not parts:
            return code
        return " ".join(p.upper() if len(p) <= 3 else p.capitalize() for p in parts)

    def _escape_markdown_cell(self, value: str) -> str:
        """转义 Markdown 表格单元格中的保留字符。"""
        text = str(value or "").replace("\n", " ").strip()
        return text.replace("|", "\\|")

    def _format_raw_result_summary(
        self, columns: list[str], rows: list[dict], row_count: int
    ) -> str:
        """仅要完整结果集时的简短总结：共 N 条、列名，不写统计分析。"""
        col_str = "、".join(columns[:15])
        if len(columns) > 15:
            col_str += " 等"
        if not rows:
            return "查询结果为空。"
        return f"共 {row_count} 条记录，字段：{col_str}。以上为完整结果集（未聚合）。"

    def _is_list_follow_up(self, instruction: str) -> bool:
        """用户是否在要求「把上一步的结果列出来」类追问。"""
        if not instruction or len(instruction) > 80:
            return False
        t = instruction.strip().replace(" ", "").replace("？", "?").lower()
        keywords = (
            "列出来", "列出", "能列出来清单", "列成清单", "列成表",
            "能列出来吗", "列出来吗", "清单", "把这", "几条列", "列一下", "列一下清单",
        )
        return any(k in t for k in keywords)

    def _parse_table_from_sql(self, sql: str) -> str | None:
        """从简单 SELECT SQL 中解析主表名（FROM 后第一个表）。"""
        if not sql or "SELECT" not in sql.upper():
            return None
        # 匹配 FROM `table` 或 FROM table
        m = re.search(r"\bFROM\s+[`\"]?(\w+)[`\"]?", sql, re.IGNORECASE)
        return m.group(1) if m else None

    def _try_list_previous_table(
        self,
        instruction: str,
        ds_id: str,
        tables: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> tuple[str | None, bool]:
        """若用户说「列出来」且上一轮有同数据源的查询结果，则直接生成 SELECT * FROM 上轮表 LIMIT N。"""
        if not self._is_list_follow_up(instruction):
            return None, False
        prev = context.get("previous_query_data")
        if not prev or not isinstance(prev, dict):
            return None, False
        table_names = {t.get("name", "").lower() for t in tables if t.get("name")}
        for key, val in prev.items():
            if not isinstance(val, dict):
                continue
            data = val.get("data") or {}
            prev_sql = data.get("sql") or ""
            row_count = data.get("row_count", 0)
            if not prev_sql or "SELECT" not in prev_sql.upper():
                continue
            meta = val.get("metadata") or {}
            prev_ds = meta.get("datasource_id", "")
            if prev_ds and prev_ds != ds_id:
                continue
            table = self._parse_table_from_sql(prev_sql)
            if not table or table.lower() not in table_names:
                continue
            limit = min(int(row_count) + 10, 500) if row_count else 100
            config = next((c for c in db_manager.list_datasources() if c.id == ds_id), None)
            dialect = config.type.value if config else "mysql"
            if dialect == "sqlite":
                list_sql = f'SELECT * FROM "{table}" LIMIT {limit}'
            elif dialect == "postgresql":
                list_sql = f'SELECT * FROM "{table}" LIMIT {limit}'
            else:
                list_sql = f"SELECT * FROM `{table}` LIMIT {limit}"
            logger.info("db_agent_list_previous_table", table=table, limit=limit, from_cache=key)
            return list_sql, True
        return None, False

    def _detect_table_hint(self, instruction: str, tables: list[dict[str, Any]]) -> str | None:
        """若用户明确提到某张表名（与 schema 中表名一致），返回该表名，供生成 SQL 时优先使用。"""
        if not instruction or not tables:
            return None
        instr_lower = instruction.lower().replace(" ", "").replace("_", "")  # 忽略空格、下划线差异
        for t in tables:
            name = t.get("name") or ""
            if not name:
                continue
            # 用户提到表名：含 "表 ai_providers" / "ai_providers 表" / "ai_providers有没有" 等
            name_clean = name.lower().replace("_", "")
            if name_clean in instr_lower or name.lower() in instruction.lower():
                return name
        return None

    async def _text_to_sql(
        self,
        instruction: str,
        schema_text: str,
        *,
        table_hint: str | None = None,
        raw_result_only: bool = False,
        last_execution: dict[str, Any] | None = None,
    ) -> str:
        """将自然语言转为 SQL。若提供 table_hint，则提示 LLM 必须使用该表。"""
        llm = get_llm(temperature=0.0)
        schema_block = schema_text
        if table_hint:
            schema_block += (
                f"\n\n【重要】用户明确提到了表 `{table_hint}`，生成的 SQL 必须使用该表，"
                "不要使用其他表或臆造表名；若只是问「有没有数据」「多少条」，用 SELECT COUNT(*) 或 SELECT * FROM 该表 LIMIT N 即可。"
            )
        if raw_result_only:
            schema_block += (
                "\n\n【重要】用户要求返回完整结果集、不要聚合。只生成 SELECT * FROM 表名 [LIMIT N]，"
                "禁止使用 GROUP BY、聚合函数（COUNT/SUM/AVG 等）、分类统计。"
            )
        prompt = TEXT_TO_SQL_PROMPT.format(schema=schema_block)

        messages = [SystemMessage(content=prompt)]
        if (
            isinstance(last_execution, dict)
            and str(last_execution.get("agent_name") or "").strip() == "db_agent"
        ):
            prev_sql = str(last_execution.get("sql") or "").strip()
            prev_schema = last_execution.get("data_schema") if isinstance(last_execution.get("data_schema"), dict) else {}
            prev_columns = prev_schema.get("columns") if isinstance(prev_schema.get("columns"), list) else []
            prev_row_count = prev_schema.get("row_count")
            prev_summary = str(last_execution.get("summary_excerpt") or "").strip()
            context_parts = ["[上一轮查询上下文]"]
            if prev_sql:
                context_parts.append(f"SQL: {prev_sql[:500]}")
            if prev_columns:
                context_parts.append(f"返回字段: {', '.join([str(c) for c in prev_columns[:20]])}")
            if prev_row_count is not None:
                context_parts.append(f"返回行数: {prev_row_count}")
            if prev_summary:
                context_parts.append(f"结果摘要: {prev_summary[:300]}")
            context_parts.append(
                "如果用户当前请求是续问（换维度、补充条件、看详情），"
                "请在上一轮 SQL 基础上改写，不要从零生成无关查询。"
            )
            messages.append(HumanMessage(content="\n".join(context_parts)))
        messages.append(HumanMessage(content=instruction))
        response = await llm.ainvoke(messages)

        sql = response.content.strip()
        # 清理可能的 markdown 标记
        if sql.startswith("```"):
            lines = sql.split("\n")
            sql = "\n".join(lines[1:-1])
        sql = sql.strip()
        # 若 LLM 返回了多条用分号分隔的 SQL，只执行第一条，避免 MySQL 语法错误
        parts = [p.strip() for p in sql.split(";") if p.strip()]
        if len(parts) > 1 and any("SELECT" in p.upper() for p in parts[1:]):
            first = parts[0]
            logger.warning("db_agent_multiple_sql_stripped", first_sql_preview=first[:80])
            return first
        return sql

    async def _reflect_and_fix_sql(
        self,
        original_sql: str,
        error_message: str,
        schema_text: str,
        instruction: str,
    ) -> str | None:
        """Use LLM to repair failed SQL once execution throws a SQL error."""
        llm = get_llm(temperature=0.0)
        prompt = (
            "你是一个 SQL 修复专家。以下 SQL 执行时报错，请根据错误与 Schema 修正。\n\n"
            f"## 原始 SQL\n{original_sql}\n\n"
            f"## 错误信息\n{error_message[:500]}\n\n"
            f"## 数据库 Schema\n{schema_text[:3000]}\n\n"
            f"## 用户需求\n{instruction[:300]}\n\n"
            "规则：\n"
            "1) 只返回一条修正后的 SELECT SQL，不要解释\n"
            "2) 列名不存在时，按 Schema 选最接近字段\n"
            "3) 无法修复时返回空字符串\n"
            "4) 不要输出 markdown\n"
        )
        try:
            response = await llm.ainvoke(
                [SystemMessage(content=prompt), HumanMessage(content="请输出修正后的 SQL：")]
            )
        except Exception as e:
            logger.warning("db_agent_reflect_fix_failed", error=str(e))
            return None

        fixed = str(response.content or "").strip()
        if fixed.startswith("```"):
            lines = fixed.split("\n")
            fixed = "\n".join(lines[1:-1]).strip()
        if not fixed or "SELECT" not in fixed.upper():
            return None
        if fixed.strip().lower() == original_sql.strip().lower():
            return None
        return fixed

    def _sample_table_sql(self, ds_id: str, table_name: str) -> str:
        """按数据源方言生成 SELECT * FROM 表 LIMIT 5。"""
        config = next((c for c in db_manager.list_datasources() if c.id == ds_id), None)
        dialect = config.type.value if config else "mysql"
        if dialect == "sqlite":
            return f'SELECT * FROM "{table_name}" LIMIT 5'
        if dialect == "postgresql":
            return f'SELECT * FROM "{table_name}" LIMIT 5'
        return f"SELECT * FROM `{table_name}` LIMIT 5"

    async def _fetch_included_tables_sample(
        self, ds_id: str, instruction: str, schema: dict[str, Any]
    ) -> AgentResult | None:
        """对「仅接入的表」每张取前 5 行样本，合并为一份结果。"""
        tables = schema.get("tables", [])
        if not tables:
            return None
        config = next((c for c in db_manager.list_datasources() if c.id == ds_id), None)
        table_samples = []
        all_columns = []
        all_rows = []
        for t in tables:
            name = t["name"]
            try:
                sql = self._sample_table_sql(ds_id, name)
                r = db_manager.execute_query(ds_id, sql, max_rows=5)
            except Exception as e:
                logger.warning("db_agent_sample_table_failed", table=name, error=str(e))
                table_samples.append({
                    "table_name": name,
                    "columns": [],
                    "rows": [],
                    "row_count": 0,
                    "error": str(e),
                })
                continue
            cols = r["columns"]
            rows = r["rows"]
            table_samples.append({
                "table_name": name,
                "columns": cols,
                "rows": rows,
                "row_count": r["row_count"],
            })
            if cols and rows:
                for row in rows:
                    all_rows.append({"__表名": name, **row})

        if all_rows:
            all_columns = ["__表名"] + sorted(set(k for row in all_rows for k in row.keys() if k != "__表名"))
        else:
            all_columns = ["__表名"] + (table_samples[0].get("columns", []) if table_samples else [])

        summary_parts = [f"当前接入共 {len(tables)} 张表，每张表取前 5 行样本如下。"]
        for s in table_samples:
            name = s["table_name"]
            n = s["row_count"]
            if s.get("error"):
                summary_parts.append(f"- **{name}**：查询失败（{s['error']}）")
            else:
                summary_parts.append(f"- **{name}**：{n} 行样本" + (f"，列：{', '.join(s['columns'][:8])}{'…' if len(s['columns']) > 8 else ''}" if s["columns"] else ""))

        summary = "\n".join(summary_parts)
        charts = auto_chart_from_data(
            title=instruction[:50],
            columns=all_columns or ["__表名"],
            rows=all_rows[:50],
        ) if all_rows else []
        return AgentResult(
            success=True,
            data={
                "columns": all_columns,
                "rows": all_rows[:100],
                "table_samples": table_samples,
                "sql": "(接入表样本汇总)",
                "row_count": len(all_rows),
            },
            summary=summary,
            charts=charts,
            metadata={"datasource_id": ds_id, "mode": "included_tables_sample"},
        )

    async def _generate_analysis(
        self, query: str, columns: list[str], rows: list[dict], row_count: int
    ) -> str:
        """生成数据分析总结。"""
        if not rows:
            return "查询结果为空。"

        # 取前 20 行做分析
        sample = json.dumps(rows[:20], ensure_ascii=False, default=str)
        prompt = ANALYSIS_PROMPT.format(
            query=query,
            columns=", ".join(columns),
            sample_data=sample[:3000],
            row_count=row_count,
        )

        llm = get_llm()
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        return response.content

    async def health_check(self) -> bool:
        """检查是否有可用的数据源。"""
        return len(db_manager.list_datasources()) > 0
