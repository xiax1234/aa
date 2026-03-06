"""代码沙箱智能体：在安全环境中执行 Python 数据分析代码。"""

from __future__ import annotations

import ast
import asyncio
import base64
import io
import json
import os
import sys
import traceback
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.schemas import ChartData
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger

SANDBOX_CHART_PATH = "/tmp/chart.png"

# 沙箱资源与安全限制（执行环境硬化）
SANDBOX_TIMEOUT_SECONDS = 60
SANDBOX_ALLOWED_DIR_PREFIX = "/tmp"  # 文件访问白名单：仅允许此目录
SANDBOX_DENIED_ATTRIBUTES = frozenset({"system", "popen", "exec", "eval", "compile", "run", "call"})

logger = get_logger(__name__)

_ALLOWED_MODULES = frozenset(
    {
        "pandas",
        "numpy",
        "matplotlib",
        "json",
        "datetime",
        "math",
        "statistics",
        "collections",
        "re",
        "itertools",
        "functools",
        "decimal",
        "fractions",
        "operator",
        "typing",
        "dataclasses",
        "time",
    }
)


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
    root = str(name or "").split(".")[0]
    if root not in _ALLOWED_MODULES:
        raise ImportError(f"禁止导入模块: {name}")
    return __import__(name, globals, locals, fromlist, level)


_SAFE_BUILTINS = {
    "print": print,
    "len": len,
    "range": range,
    "enumerate": enumerate,
    "zip": zip,
    "map": map,
    "filter": filter,
    "sorted": sorted,
    "reversed": reversed,
    "min": min,
    "max": max,
    "sum": sum,
    "abs": abs,
    "round": round,
    "pow": pow,
    "divmod": divmod,
    "int": int,
    "float": float,
    "str": str,
    "bool": bool,
    "list": list,
    "dict": dict,
    "set": set,
    "tuple": tuple,
    "frozenset": frozenset,
    "bytes": bytes,
    "bytearray": bytearray,
    "type": type,
    "isinstance": isinstance,
    "issubclass": issubclass,
    "hasattr": hasattr,
    "getattr": getattr,
    "setattr": setattr,
    "callable": callable,
    "repr": repr,
    "format": format,
    "id": id,
    "hash": hash,
    "iter": iter,
    "next": next,
    "slice": slice,
    "property": property,
    "staticmethod": staticmethod,
    "classmethod": classmethod,
    "super": super,
    "Exception": Exception,
    "ValueError": ValueError,
    "TypeError": TypeError,
    "KeyError": KeyError,
    "IndexError": IndexError,
    "AttributeError": AttributeError,
    "StopIteration": StopIteration,
    "RuntimeError": RuntimeError,
    "ZeroDivisionError": ZeroDivisionError,
    "__import__": _safe_import,
}


def _safe_open(path: str, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
    """只允许访问白名单目录，禁止读写系统路径。"""
    abs_path = os.path.abspath(str(path))
    if not abs_path.startswith(SANDBOX_ALLOWED_DIR_PREFIX):
        raise PermissionError(f"只允许访问 {SANDBOX_ALLOWED_DIR_PREFIX} 目录，拒绝: {path}")
    return open(path, mode, *args, **kwargs)  # noqa: PTH123


def _check_code_safety(code: str) -> str | None:
    """AST 检查代码安全性：仅允许白名单模块导入，禁止危险系统调用与内置函数。"""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in _ALLOWED_MODULES:
                    return f"禁止导入模块: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root = node.module.split(".")[0]
                if root not in _ALLOWED_MODULES:
                    return f"禁止导入模块: {node.module}"
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in {"__import__", "eval", "exec", "compile"}:
                return f"禁止调用危险函数: {func.id}"
            if isinstance(func, ast.Attribute) and func.attr in SANDBOX_DENIED_ATTRIBUTES:
                return f"禁止调用危险函数: {func.attr}"
    return None


def _extract_data_schema(context: dict[str, Any]) -> str:
    rows = context.get("previous_query_rows") or []
    if (not isinstance(rows, list) or not rows) and isinstance(context.get("previous_query_data"), dict):
        for _, val in context["previous_query_data"].items():
            if not isinstance(val, dict):
                continue
            data = val.get("data")
            if isinstance(data, dict) and isinstance(data.get("rows"), list) and data["rows"]:
                rows = data["rows"]
                break
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        return ""
    sample = rows[:3]
    keys = list(sample[0].keys())[:30]
    lines = [
        "## 数据 Schema",
        f"数据行数: {len(rows)}",
        f"字段数: {len(sample[0])}",
        "",
        "| 字段名 | 类型 | 样本值 |",
        "| --- | --- | --- |",
    ]
    for key in keys:
        values = [row.get(key) for row in sample if isinstance(row, dict) and key in row]
        non_none = [v for v in values if v is not None]
        if not non_none:
            dtype = "null"
            sample_val = "None"
        else:
            v = non_none[0]
            if isinstance(v, bool):
                dtype = "bool"
            elif isinstance(v, int):
                dtype = "int"
            elif isinstance(v, float):
                dtype = "float"
            elif isinstance(v, str):
                text = str(v)
                if any(c in text for c in ("-", "/")) and 8 <= len(text) <= 25:
                    dtype = "str (可能是日期)"
                else:
                    dtype = "str"
            elif isinstance(v, list):
                dtype = "list"
            elif isinstance(v, dict):
                dtype = "dict"
            else:
                dtype = type(v).__name__
            sample_val = str(v)[:60]
        lines.append(f"| {key} | {dtype} | {sample_val} |")
    if len(sample[0]) > 30:
        lines.append(f"| ... | ... | （共 {len(sample[0])} 个字段，仅展示前 30 个） |")
    return "\n".join(lines)


def _load_sandbox_chart(chart_path: str | None = None) -> list[ChartData]:
    """若沙箱生成了图表文件，则读取为 base64 并返回 image 类型图表，供前端展示。"""
    path = (chart_path and chart_path.strip()) or SANDBOX_CHART_PATH
    # 只允许白名单目录，避免读任意文件
    if not os.path.abspath(path).startswith(SANDBOX_ALLOWED_DIR_PREFIX):
        path = SANDBOX_CHART_PATH
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "rb") as f:
            raw = f.read()
        b64 = base64.b64encode(raw).decode("ascii")
        logger.info("sandbox_chart_loaded", path=path, size_bytes=len(raw))
        return [
            ChartData(
                chart_type="image",
                title="分析图表",
                data={"image_base64": f"data:image/png;base64,{b64}"},
            )
        ]
    except OSError as e:
        logger.warning("sandbox_chart_read_failed", path=path, error=str(e))
        return []

CODE_GEN_PROMPT = """你是一个 Python 数据分析专家。请根据用户的需求生成可直接执行的 Python 代码。

## 可用的库
- pandas, numpy, matplotlib, json, datetime, math, statistics, collections, re

## 上下文数据
{context_data}
{session_data_hint}

## 规则
1. 代码必须是完整可执行的；列表/字典字面量务必括号配对，不要出现未闭合的 [ 或 {{ 。
2. 将分析结果存入变量 `result`（字典格式）
3. 若生成图表：必须先设置 `chart_path = '/tmp/chart.png'` 并用 `plt.savefig(chart_path)` 保存，这样对话中才能展示图表。
4. 打印关键结果（print）
5. 不要使用网络请求或文件系统操作（/tmp 除外）
6. 只返回纯 Python 代码，不要 markdown 标记
7. 重要：使用 pandas 3.0 语法，频率别名必须用新版：'ME'(月末) 'MS'(月初) 'QE'(季末) 'YE'(年末)，不要用已废弃的 'M' 'Q' 'Y'
8. pd.Grouper(freq='ME') 代替 pd.Grouper(freq='M')，resample('ME') 代替 resample('M')

## 输出格式
result 变量应该是一个字典，包含:
- "summary": 文字总结
- "data": 关键数据（可选）"""


@agent_registry.register
class SandboxAgent(BaseAgent):
    """代码沙箱智能体。

    能力：
    - 根据需求自动生成 Python 分析代码
    - 在安全沙箱中执行代码
    - 捕获执行结果和图表
    - 失败时自动修正代码重试
    """

    name = "sandbox_agent"
    description = "代码沙箱智能体：生成并执行 Python 数据分析代码，支持 pandas/numpy/matplotlib 等库"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="Python 代码执行",
                description="生成和执行 Python 代码进行数据分析、统计计算、回归分析等",
                input_types=["text", "data"],
                output_types=["data", "chart", "summary"],
                keywords=["Python", "代码", "计算", "回归", "统计", "分析", "编程", "脚本"],
                priority=5,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证 Python 执行环境和关键库可用。"""
        try:
            import pandas  # noqa: F401
            import numpy  # noqa: F401
            return True
        except ImportError:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行代码沙箱任务。"""
        instruction = task.instruction
        context = task.context
        params = task.parameters

        # 如果直接提供了代码
        code = params.get("code", "")
        if not code:
            code = await self._generate_code(instruction, context)

        if not code:
            return AgentResult(success=False, error="无法生成分析代码")

        logger.info("sandbox_executing_code", code_length=len(code))

        # 执行代码（最多重试 2 次）
        for attempt in range(3):
            result = await self._execute_code(code, context)

            if result["success"]:
                charts = _load_sandbox_chart(result.get("chart_path"))
                return AgentResult(
                    success=True,
                    data=result.get("result"),
                    summary=result.get("summary", result.get("stdout", "")),
                    charts=charts,
                    metadata={"code": code, "attempt": attempt + 1},
                )
            elif attempt < 2:
                # 自动修正代码
                code = await self._fix_code(code, result["error"], instruction)
                if not code:
                    break

        return AgentResult(
            success=False,
            error=f"代码执行失败: {result.get('error', '未知错误')}",
            metadata={"code": code},
        )

    async def _generate_code(self, instruction: str, context: dict) -> str:
        """生成 Python 代码。"""
        context_data = ""
        session_data_hint = ""
        if context:
            schema_text = _extract_data_schema(context)
            context_data = schema_text or json.dumps(context, ensure_ascii=False, default=str)[:3000]
            if context.get("previous_query_rows") or context.get("previous_query_data"):
                row_count = len(context.get("previous_query_rows") or [])
                session_data_hint = (
                    "\n## 会话内数据（执行时已注入，可直接使用）\n"
                    f"变量 `previous_query_rows`（list[dict]，共 {row_count} 行）、`previous_query_data`（dict）已注入。\n"
                    "请优先用 `previous_query_rows` 转 DataFrame 分析：`df = pd.DataFrame(previous_query_rows)`。\n"
                    "字段名必须严格使用上方 Schema 中列出的名称，不要自行猜测或变更大小写。"
                )

        llm = get_llm(temperature=0.0)
        prompt = CODE_GEN_PROMPT.format(
            context_data=context_data or "无额外数据",
            session_data_hint=session_data_hint,
        )
        response = await llm.ainvoke([
            SystemMessage(content=prompt),
            HumanMessage(content=instruction),
        ])

        code = response.content.strip()
        if code.startswith("```"):
            lines = code.split("\n")
            code = "\n".join(lines[1:-1])
        return code.strip()

    async def _execute_code(self, code: str, context: dict | None = None) -> dict[str, Any]:
        """在受限环境中执行 Python 代码。"""
        safety_error = _check_code_safety(code)
        if safety_error:
            return {"success": False, "error": f"代码安全检查未通过: {safety_error}"}

        stdout_capture = io.StringIO()
        local_vars: dict[str, Any] = {}

        # 注入上下文数据；会话内分析时编排会传入 previous_query_rows / previous_query_data，以同名变量注入便于生成代码直接使用
        if context:
            local_vars["context_data"] = context
            local_vars["previous_query_rows"] = context.get("previous_query_rows", [])
            local_vars["previous_query_data"] = context.get("previous_query_data", {})

        try:
            # 在线程中执行避免阻塞
            loop = asyncio.get_event_loop()

            def _run():
                old_stdout = sys.stdout
                sys.stdout = stdout_capture
                try:
                    import pandas as pd
                    import numpy as np
                    import matplotlib
                    matplotlib.use("Agg")
                    import matplotlib.pyplot as plt
                    import json as _json
                    import datetime as _datetime
                    import math as _math
                    import statistics as _statistics
                    import collections as _collections
                    import re as _re

                    local_vars["pd"] = pd
                    local_vars["pandas"] = pd
                    local_vars["np"] = np
                    local_vars["numpy"] = np
                    local_vars["matplotlib"] = matplotlib
                    local_vars["plt"] = plt
                    local_vars["json"] = _json
                    local_vars["datetime"] = _datetime
                    local_vars["math"] = _math
                    local_vars["statistics"] = _statistics
                    local_vars["collections"] = _collections
                    local_vars["re"] = _re

                    safe_builtins = dict(_SAFE_BUILTINS)
                    safe_builtins["open"] = _safe_open
                    exec(code, {"__builtins__": safe_builtins}, local_vars)
                finally:
                    sys.stdout = old_stdout

            await asyncio.wait_for(
                loop.run_in_executor(None, _run),
                timeout=SANDBOX_TIMEOUT_SECONDS,
            )

            stdout_text = stdout_capture.getvalue()
            result_data = local_vars.get("result", {})
            summary = ""
            chart_path = local_vars.get("chart_path")
            if isinstance(chart_path, str) and chart_path.strip():
                chart_path = chart_path.strip()
            else:
                chart_path = None

            if isinstance(result_data, dict):
                summary = result_data.get("summary", stdout_text)
            elif stdout_text:
                summary = stdout_text

            return {
                "success": True,
                "result": result_data if isinstance(result_data, (dict, list)) else {"output": str(result_data)},
                "stdout": stdout_text,
                "summary": summary,
                "chart_path": chart_path,
            }

        except asyncio.TimeoutError:
            return {"success": False, "error": f"代码执行超时（{SANDBOX_TIMEOUT_SECONDS}秒）"}
        except Exception as e:
            return {"success": False, "error": f"{type(e).__name__}: {e}\n{traceback.format_exc()[-500:]}"}

    async def _fix_code(self, code: str, error: str, instruction: str) -> str:
        """根据错误信息修复代码。"""
        llm = get_llm(temperature=0.0)
        extra_hint = ""
        if "SyntaxError" in error and ("was never closed" in error or "unexpected EOF" in error):
            extra_hint = "\n请重点检查：列表/字典字面量是否括号配对，是否有未闭合的 [ 或 { 。"
        prompt = f"""以下 Python 代码执行出错，请修复并返回完整的修正后代码（不要 markdown 标记）。

原始代码:
{code}

错误信息:
{error}
{extra_hint}

原始需求: {instruction}

请直接返回修正后的完整 Python 代码。"""

        response = await llm.ainvoke([HumanMessage(content=prompt)])
        fixed = response.content.strip()
        if fixed.startswith("```"):
            lines = fixed.split("\n")
            fixed = "\n".join(lines[1:-1])
        return fixed.strip()
