"""数据清洗智能体：确定性清洗逻辑 + LLM 策略选择。"""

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
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

FIELD_MAPPING_PROMPT = """你是一个数据清洗专家。请分析以下两个数据源的字段，生成字段映射关系。

数据源 A 的列: {columns_a}
数据源 A 样例数据: {sample_a}

数据源 B 的列: {columns_b}
数据源 B 样例数据: {sample_b}

请返回 JSON 格式的字段映射（不要 markdown 标记）：
{{
    "mappings": [
        {{"source_a": "列名A", "source_b": "列名B", "target": "统一列名", "transform": "转换说明"}}
    ],
    "key_columns": ["用于关联的列名"],
    "notes": "其他注意事项"
}}"""

STRATEGY_PROMPT = """你是一个数据清洗专家。用户需要清洗以下数据，请分析并选择合适的清洗策略。

用户指令: {instruction}
列名: {columns}
样例数据（前 5 行）:
{sample_data}
数据统计:
- 总行数: {row_count}
- 空值统计: {null_stats}
- 重复行数: {duplicate_count}

可选的清洗操作（选择需要的）:
1. deduplicate - 去重
2. fill_nulls - 缺失值填充（可选策略：mean/median/mode/forward/backward/drop/constant）
3. normalize_dates - 日期格式统一
4. normalize_numbers - 数值格式标准化（去千分位、去货币符号等）
5. trim_strings - 去除字符串首尾空白
6. normalize_phone - 电话号码标准化
7. standardize_columns - 列名标准化（去空格、统一大小写）
8. type_cast - 数据类型转换
9. remove_outliers - 异常值处理
10. custom - 需要 LLM 生成代码的自定义操作

请返回 JSON 格式的清洗计划（不要 markdown 标记）：
{{
    "operations": [
        {{"op": "操作名称", "params": {{}}}}
    ],
    "notes": "清洗说明"
}}

对于 fill_nulls，params 示例: {{"columns": ["col1"], "strategy": "mean"}}
对于 normalize_dates，params 示例: {{"columns": ["date_col"], "format": "%Y-%m-%d"}}
对于 type_cast，params 示例: {{"columns": {{"col1": "int", "col2": "float"}}}}
"""


# ============================================================
# 确定性清洗管线（Pandas-based）
# ============================================================


def _to_dataframe(data: dict[str, Any]) -> Any:
    """将数据字典转为 pandas DataFrame。"""
    import pandas as pd

    rows = data.get("rows", [])
    columns = data.get("columns", [])
    if not rows:
        return pd.DataFrame(columns=columns)
    if isinstance(rows[0], dict):
        df = pd.DataFrame(rows)
        if columns:
            # 确保列顺序
            existing = [c for c in columns if c in df.columns]
            extra = [c for c in df.columns if c not in columns]
            df = df[existing + extra]
        return df
    return pd.DataFrame(rows, columns=columns)


def _from_dataframe(df: Any, original_columns: list[str] | None = None) -> dict[str, Any]:
    """将 DataFrame 转回数据字典。"""
    return {
        "columns": df.columns.tolist(),
        "rows": df.to_dict(orient="records"),
        "row_count": len(df),
    }


def op_deduplicate(df: Any, params: dict) -> Any:
    """去重。"""
    subset = params.get("columns")
    before = len(df)
    df = df.drop_duplicates(subset=subset, keep="first").reset_index(drop=True)
    logger.info("clean_deduplicate", before=before, after=len(df))
    return df


def op_fill_nulls(df: Any, params: dict) -> Any:
    """缺失值填充。"""
    import pandas as pd
    import numpy as np

    columns = params.get("columns") or df.columns.tolist()
    strategy = params.get("strategy", "drop")
    fill_value = params.get("value")

    for col in columns:
        if col not in df.columns:
            continue
        if strategy == "mean":
            df[col] = pd.to_numeric(df[col], errors="coerce")
            df[col] = df[col].fillna(df[col].mean())
        elif strategy == "median":
            df[col] = pd.to_numeric(df[col], errors="coerce")
            df[col] = df[col].fillna(df[col].median())
        elif strategy == "mode":
            mode_val = df[col].mode()
            if len(mode_val) > 0:
                df[col] = df[col].fillna(mode_val.iloc[0])
        elif strategy == "forward":
            df[col] = df[col].ffill()
        elif strategy == "backward":
            df[col] = df[col].bfill()
        elif strategy == "constant":
            df[col] = df[col].fillna(fill_value if fill_value is not None else "")
        elif strategy == "drop":
            df = df.dropna(subset=[col]).reset_index(drop=True)

    # 也将空字符串和 "null" 字符串视为缺失值
    df = df.replace({"": None, "null": None, "NULL": None, "None": None})

    return df


def op_normalize_dates(df: Any, params: dict) -> Any:
    """日期格式标准化。"""
    import pandas as pd

    columns = params.get("columns", [])
    target_format = params.get("format", "%Y-%m-%d")

    for col in columns:
        if col not in df.columns:
            continue
        try:
            df[col] = pd.to_datetime(df[col], errors="coerce").dt.strftime(target_format)
        except Exception as e:
            logger.warning("date_normalize_failed", column=col, error=str(e))

    return df


def op_normalize_numbers(df: Any, params: dict) -> Any:
    """数值格式标准化：去除千分位、货币符号。"""
    import pandas as pd

    columns = params.get("columns") or []

    for col in columns:
        if col not in df.columns:
            continue
        if df[col].dtype == object:
            # 去除货币符号和千分位
            df[col] = df[col].astype(str).str.replace(r"[¥$€£,，]", "", regex=True)
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


def op_trim_strings(df: Any, params: dict) -> Any:
    """去除字符串首尾空白。"""
    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].str.strip()
    return df


def op_normalize_phone(df: Any, params: dict) -> Any:
    """电话号码标准化。"""
    columns = params.get("columns", [])
    for col in columns:
        if col not in df.columns:
            continue
        if df[col].dtype == object:
            # 去除空格、横线、括号、国家码前缀
            df[col] = (
                df[col]
                .astype(str)
                .str.replace(r"[\s\-\(\)\+]", "", regex=True)
                .str.replace(r"^86", "", regex=True)
            )
    return df


def op_standardize_columns(df: Any, params: dict) -> Any:
    """列名标准化。"""
    new_columns = {}
    for col in df.columns:
        new_name = col.strip().lower().replace(" ", "_").replace("-", "_")
        new_columns[col] = new_name
    return df.rename(columns=new_columns)


def op_type_cast(df: Any, params: dict) -> Any:
    """数据类型转换。"""
    import pandas as pd

    type_map = params.get("columns", {})
    for col, target_type in type_map.items():
        if col not in df.columns:
            continue
        try:
            if target_type in ("int", "integer"):
                df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
            elif target_type in ("float", "number"):
                df[col] = pd.to_numeric(df[col], errors="coerce")
            elif target_type in ("str", "string"):
                df[col] = df[col].astype(str)
            elif target_type in ("date", "datetime"):
                df[col] = pd.to_datetime(df[col], errors="coerce")
            elif target_type == "bool":
                df[col] = df[col].astype(bool)
        except Exception as e:
            logger.warning("type_cast_failed", column=col, target=target_type, error=str(e))

    return df


def op_remove_outliers(df: Any, params: dict) -> Any:
    """异常值处理（IQR 方法）。"""
    import pandas as pd

    columns = params.get("columns", [])
    method = params.get("method", "iqr")  # iqr | zscore
    threshold = params.get("threshold", 1.5)

    for col in columns:
        if col not in df.columns:
            continue
        numeric_col = pd.to_numeric(df[col], errors="coerce")
        if numeric_col.isna().all():
            continue

        if method == "iqr":
            q1 = numeric_col.quantile(0.25)
            q3 = numeric_col.quantile(0.75)
            iqr = q3 - q1
            lower = q1 - threshold * iqr
            upper = q3 + threshold * iqr
            mask = (numeric_col >= lower) & (numeric_col <= upper)
        else:  # zscore
            mean = numeric_col.mean()
            std = numeric_col.std()
            if std == 0:
                continue
            z_scores = ((numeric_col - mean) / std).abs()
            mask = z_scores <= threshold

        df = df[mask | numeric_col.isna()].reset_index(drop=True)

    return df


# 操作注册表
CLEAN_OPS = {
    "deduplicate": op_deduplicate,
    "fill_nulls": op_fill_nulls,
    "normalize_dates": op_normalize_dates,
    "normalize_numbers": op_normalize_numbers,
    "trim_strings": op_trim_strings,
    "normalize_phone": op_normalize_phone,
    "standardize_columns": op_standardize_columns,
    "type_cast": op_type_cast,
    "remove_outliers": op_remove_outliers,
}


@agent_registry.register
class DataCleanAgent(BaseAgent):
    """数据清洗智能体。

    混合架构：
    - LLM 负责理解用户意图，选择清洗策略
    - 实际清洗用预定义的 pandas 确定性管线执行
    - 只有真正需要自定义逻辑时才让 LLM 生成代码
    """

    name = "data_clean_agent"
    description = "数据清洗智能体：多源数据对齐、字段映射、去重、缺失值处理、格式标准化"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="数据清洗对齐",
                description="将多个数据源的数据进行清洗、字段对齐、格式标准化",
                input_types=["data", "table"],
                output_types=["data", "table"],
                keywords=["清洗", "对齐", "合并", "去重", "标准化", "映射", "关联"],
                priority=5,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证 pandas 数据处理库可用。"""
        try:
            import pandas  # noqa: F401
            return True
        except ImportError:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行数据清洗任务。"""
        instruction = task.instruction
        context = task.context
        params = task.parameters

        # 从上下文中获取多源数据
        datasets: dict[str, Any] = {}
        for key, value in context.items():
            if isinstance(value, dict) and ("rows" in value or "columns" in value):
                datasets[key] = value
            elif isinstance(value, list):
                datasets[key] = {"rows": value}

        if not datasets:
            return AgentResult(success=False, error="没有收到需要清洗的数据")

        try:
            import pandas as pd
        except ImportError:
            # pandas 不可用，走纯字典模式的基础清洗
            if len(datasets) == 1:
                key = list(datasets.keys())[0]
                cleaned = self._basic_clean_dict(datasets[key])
                return AgentResult(
                    success=True,
                    data=cleaned,
                    summary=f"数据清洗完成：{cleaned.get('row_count', 0)} 行",
                )
            return AgentResult(success=False, error="pandas 未安装，无法进行复杂清洗")

        # 单数据源清洗
        if len(datasets) == 1:
            key = list(datasets.keys())[0]
            return await self._clean_single(instruction, datasets[key])

        # 多源数据合并
        return await self._merge_and_clean(instruction, datasets)

    async def _clean_single(self, instruction: str, data: dict[str, Any]) -> AgentResult:
        """单数据源清洗：LLM 选择策略 + 确定性管线执行。"""
        import pandas as pd

        df = _to_dataframe(data)
        original_count = len(df)

        # 数据统计（供 LLM 分析）
        null_stats = {col: int(df[col].isna().sum()) for col in df.columns if df[col].isna().any()}
        dup_count = int(df.duplicated().sum())
        sample = df.head(5).to_dict(orient="records")

        # LLM 选择清洗策略
        plan = await self._get_cleaning_plan(
            instruction=instruction,
            columns=df.columns.tolist(),
            sample_data=json.dumps(sample, ensure_ascii=False, default=str)[:2000],
            row_count=len(df),
            null_stats=null_stats,
            duplicate_count=dup_count,
        )

        # 执行确定性清洗管线
        ops_log = []
        for op_spec in plan.get("operations", []):
            op_name = op_spec.get("op", "")
            op_params = op_spec.get("params", {})

            if op_name in CLEAN_OPS:
                before = len(df)
                df = CLEAN_OPS[op_name](df, op_params)
                ops_log.append(f"{op_name}: {before} → {len(df)} 行")
                logger.info("clean_op_executed", op=op_name, before=before, after=len(df))
            elif op_name == "custom":
                logger.info("clean_op_skipped_custom", op=op_name)
                ops_log.append(f"{op_name}: 跳过（安全考虑）")

        result_data = _from_dataframe(df)
        result_data["cleaning_report"] = {
            "original_rows": original_count,
            "cleaned_rows": len(df),
            "operations": ops_log,
            "plan_notes": plan.get("notes", ""),
        }

        return AgentResult(
            success=True,
            data=result_data,
            summary=f"数据清洗完成：{original_count} → {len(df)} 行，执行 {len(ops_log)} 个操作",
            metadata={"operations": ops_log},
        )

    async def _merge_and_clean(self, instruction: str, datasets: dict[str, Any]) -> AgentResult:
        """多源数据合并清洗。"""
        import pandas as pd

        # 获取字段映射
        keys = list(datasets.keys())
        if len(keys) == 2:
            ds_a = _to_dataframe(datasets[keys[0]])
            ds_b = _to_dataframe(datasets[keys[1]])
            mapping = await self._infer_mapping(
                ds_a.columns.tolist(),
                ds_a.head(3).to_dict(orient="records"),
                ds_b.columns.tolist(),
                ds_b.head(3).to_dict(orient="records"),
            )
        else:
            mapping = None

        # 各自基础清洗再合并
        dfs = []
        for key, data in datasets.items():
            df = _to_dataframe(data)
            df = op_trim_strings(df, {})
            df = op_deduplicate(df, {})
            df["_source"] = key
            dfs.append(df)

        merged = pd.concat(dfs, ignore_index=True)

        result_data = _from_dataframe(merged)
        result_data["field_mapping"] = mapping

        return AgentResult(
            success=True,
            data=result_data,
            summary=f"多源数据合并完成：{len(merged)} 行，来自 {len(datasets)} 个数据源",
            metadata={"source_count": len(datasets)},
        )

    async def _get_cleaning_plan(
        self,
        instruction: str,
        columns: list[str],
        sample_data: str,
        row_count: int,
        null_stats: dict,
        duplicate_count: int,
    ) -> dict[str, Any]:
        """用 LLM 分析数据并选择清洗策略。"""
        try:
            llm = get_llm(temperature=0.0)
            prompt = STRATEGY_PROMPT.format(
                instruction=instruction,
                columns=columns,
                sample_data=sample_data,
                row_count=row_count,
                null_stats=json.dumps(null_stats, ensure_ascii=False),
                duplicate_count=duplicate_count,
            )
            response = await llm.ainvoke([HumanMessage(content=prompt)])
            raw = response.content.strip()
            if raw.startswith("```"):
                lines = raw.split("\n")
                raw = "\n".join(lines[1:-1])
            return json.loads(raw)
        except Exception as e:
            logger.warning("cleaning_plan_inference_failed", error=str(e))
            # 回退到默认策略
            ops = [{"op": "trim_strings", "params": {}}]
            if duplicate_count > 0:
                ops.append({"op": "deduplicate", "params": {}})
            if null_stats:
                ops.append({"op": "fill_nulls", "params": {"strategy": "drop"}})
            return {"operations": ops, "notes": "使用默认清洗策略（LLM 不可用）"}

    async def _infer_mapping(
        self,
        columns_a: list,
        sample_a: list,
        columns_b: list,
        sample_b: list,
    ) -> dict[str, Any] | None:
        """使用 LLM 推断字段映射。"""
        try:
            llm = get_llm(temperature=0.0)
            prompt = FIELD_MAPPING_PROMPT.format(
                columns_a=columns_a,
                sample_a=json.dumps(sample_a, ensure_ascii=False, default=str)[:1000],
                columns_b=columns_b,
                sample_b=json.dumps(sample_b, ensure_ascii=False, default=str)[:1000],
            )
            response = await llm.ainvoke([HumanMessage(content=prompt)])
            raw = response.content.strip()
            if raw.startswith("```"):
                lines = raw.split("\n")
                raw = "\n".join(lines[1:-1])
            return json.loads(raw)
        except Exception as e:
            logger.warning("field_mapping_inference_failed", error=str(e))
            return None

    def _basic_clean_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        """基础数据清洗（纯字典模式，不依赖 pandas）。"""
        rows = data.get("rows", [])
        columns = data.get("columns", [])

        if not rows:
            return data

        if not columns and rows and isinstance(rows[0], dict):
            columns = list(rows[0].keys())

        # 去重
        seen = set()
        unique_rows = []
        for row in rows:
            key = json.dumps(row, sort_keys=True, default=str)
            if key not in seen:
                seen.add(key)
                unique_rows.append(row)

        return {
            "columns": columns,
            "rows": unique_rows,
            "row_count": len(unique_rows),
            "cleaning_report": {
                "original_rows": len(rows),
                "duplicates_removed": len(rows) - len(unique_rows),
            },
        }
