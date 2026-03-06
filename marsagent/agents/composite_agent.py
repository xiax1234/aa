"""综合型智能体：在单实例内部做多能力 tool-use 调度。"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

MAX_TOOL_ROUNDS = 4
MAX_TOOL_CALLS = 6
TOOL_TIMEOUT_SEC = 45

ROUTER_PROMPT = """你是综合型智能体的工具调度器。你必须从可用工具中选择一个最合适的工具，或直接给出最终回答。

可用工具：
{tool_descriptions}

当前用户问题：
{instruction}

已执行工具结果（可为空）：
{history}

请返回 JSON（不要 markdown）：
{{
  "action": "tool" 或 "final",
  "tool_name": "工具名（当 action=tool 时必填）",
  "tool_args": {{}},
  "final_answer": "当 action=final 时给用户的最终回答",
  "reason": "简短理由"
}}

规则：
1) 如果用户问数据统计/明细，优先 query_database 或 query_apaas。
2) 如果用户问制度文档/说明，优先 search_knowledge。
3) 若外部检索需要互联网信息，可用 call_mcp_tool 或 browse_web。
4) 工具结果已足够时，必须 action=final 给出结论。
"""

FINAL_PROMPT = """基于用户问题和工具执行结果，给出最终中文回答。

用户问题：
{instruction}

工具执行记录：
{history}

要求：
1) **先给结论或关键结果**，再视需要简短说明；输出精简，抓住重点，少说废话。
2) 简要说明用了哪些能力即可，不要展开啰嗦。
3) 若结果不足，用一两句说明缺失信息与下一步建议。
4) 不要编造数据。
"""


def _clean_json(text: str) -> str:
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if len(lines) >= 3:
            raw = "\n".join(lines[1:-1]).strip()
    return raw


def _pick_first(seq: list[str]) -> str:
    return seq[0] if seq else ""


def _to_short_text(payload: Any, limit: int = 2500) -> str:
    try:
        text = json.dumps(payload, ensure_ascii=False, default=str)
    except Exception:
        text = str(payload)
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


@agent_registry.register
class CompositeAgent(BaseAgent):
    """综合型智能体：动态在多种能力间做单实例调度。"""

    name = "composite_agent"
    description = "综合型智能体：可在数据源、aPaaS、知识库、浏览器、MCP间按需调度"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="综合能力调度",
                description="根据问题智能选择已绑定能力并串行执行，自动给出最终结论",
                input_types=["text"],
                output_types=["text", "table", "json"],
                keywords=["综合", "调度", "知识库", "数据库", "aPaaS", "MCP", "浏览器"],
                priority=10,
            ),
        ]

    @staticmethod
    def _available_tools(instance_config: dict[str, Any]) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        if instance_config.get("bound_knowledge"):
            out.append({"name": "search_knowledge", "description": "检索已绑定知识库，返回相关文档摘要"})
        if instance_config.get("bound_datasources"):
            out.append({"name": "query_database", "description": "查询已绑定数据库数据源，支持统计/明细"})
        if instance_config.get("bound_apaas"):
            out.append({"name": "query_apaas", "description": "查询已绑定 aPaaS 系统业务数据"})
        if instance_config.get("bound_browser"):
            out.append({"name": "browse_web", "description": "操作已绑定浏览器系统抓取页面数据"})
        if instance_config.get("bound_mcp"):
            out.append({"name": "call_mcp_tool", "description": "调用已绑定 MCP 服务工具"})
        return out

    async def _call_db(self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]) -> AgentResult:
        agent = agent_registry.get("db_agent")
        if not agent:
            return AgentResult(success=False, error="db_agent 未注册")
        q = str(args.get("question") or instruction).strip() or instruction
        params: dict[str, Any] = {"instance_config": {"bound_datasources": list(instance_config.get("bound_datasources") or [])}}
        ds_id = str(args.get("datasource_id") or "").strip()
        if ds_id:
            params["datasource_id"] = ds_id
        sub = AgentTask(task_type="db_agent", instruction=q, parameters=params, context=task.context or {}, trace_id=task.trace_id, priority=task.priority, timeout=task.timeout)
        return await agent.execute(sub)

    async def _call_rag(self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]) -> AgentResult:
        agent = agent_registry.get("rag_agent")
        if not agent:
            return AgentResult(success=False, error="rag_agent 未注册")
        q = str(args.get("query") or instruction).strip() or instruction
        bound = [str(x).strip() for x in (instance_config.get("bound_knowledge") or []) if str(x).strip()]
        params: dict[str, Any] = {"instance_config": {"bound_knowledge": bound}}
        collection = str(args.get("collection") or _pick_first(bound)).strip()
        if collection:
            params["collection"] = collection
        sub = AgentTask(task_type="rag_agent", instruction=q, parameters=params, context=task.context or {}, trace_id=task.trace_id, priority=task.priority, timeout=task.timeout)
        return await agent.execute(sub)

    async def _call_apaas(self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]) -> AgentResult:
        agent = agent_registry.get("apaas_agent")
        if not agent:
            return AgentResult(success=False, error="apaas_agent 未注册")
        q = str(args.get("question") or instruction).strip() or instruction
        params: dict[str, Any] = {
            "instance_config": {
                "bound_apaas": list(instance_config.get("bound_apaas") or []),
                "bound_apaas_menus": dict(instance_config.get("bound_apaas_menus") or {}),
                "bound_skills": list(instance_config.get("bound_skills") or []),
            }
        }
        system_id = str(args.get("system_id") or "").strip()
        if system_id:
            params["system_id"] = system_id
        sub = AgentTask(task_type="apaas_agent", instruction=q, parameters=params, context=task.context or {}, trace_id=task.trace_id, priority=task.priority, timeout=task.timeout)
        return await agent.execute(sub)

    async def _call_browser(self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]) -> AgentResult:
        agent = agent_registry.get("browser_agent")
        if not agent:
            return AgentResult(success=False, error="browser_agent 未注册")
        q = str(args.get("instruction") or instruction).strip() or instruction
        params: dict[str, Any] = {"instance_config": {"bound_browser": list(instance_config.get("bound_browser") or [])}}
        for k in ("system_id", "navigate_to", "target_url", "apaas_system_id"):
            v = args.get(k)
            if v is not None and str(v).strip():
                params[k] = v
        sub = AgentTask(task_type="browser_agent", instruction=q, parameters=params, context=task.context or {}, trace_id=task.trace_id, priority=task.priority, timeout=task.timeout)
        return await agent.execute(sub)

    async def _call_mcp(self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]) -> AgentResult:
        agent = agent_registry.get("mcp_agent")
        if not agent:
            return AgentResult(success=False, error="mcp_agent 未注册")
        q = str(args.get("instruction") or instruction).strip() or instruction
        params: dict[str, Any] = {"instance_config": {"bound_mcp": list(instance_config.get("bound_mcp") or [])}}
        for k in ("service_id", "tool_name"):
            v = args.get(k)
            if v is not None and str(v).strip():
                params[k] = str(v).strip()
        if isinstance(args.get("arguments"), dict):
            params["arguments"] = args["arguments"]
        sub = AgentTask(task_type="mcp_agent", instruction=q, parameters=params, context=task.context or {}, trace_id=task.trace_id, priority=task.priority, timeout=task.timeout)
        return await agent.execute(sub)

    async def _dispatch_tool(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        task: AgentTask,
        instance_config: dict[str, Any],
    ) -> AgentResult:
        instruction = task.instruction
        if tool_name == "query_database":
            return await self._call_db(instruction, tool_args, task, instance_config)
        if tool_name == "search_knowledge":
            return await self._call_rag(instruction, tool_args, task, instance_config)
        if tool_name == "query_apaas":
            return await self._call_apaas(instruction, tool_args, task, instance_config)
        if tool_name == "browse_web":
            return await self._call_browser(instruction, tool_args, task, instance_config)
        if tool_name == "call_mcp_tool":
            return await self._call_mcp(instruction, tool_args, task, instance_config)
        return AgentResult(success=False, error=f"未知工具: {tool_name}")

    async def _execute(self, task: AgentTask) -> AgentResult:
        params = task.parameters or {}
        instance_config = dict(params.get("instance_config") or {})
        available_tools = self._available_tools(instance_config)
        if not available_tools:
            return AgentResult(
                success=False,
                error="该综合型智能体未绑定任何能力，请在配置中至少绑定一项（数据源/aPaaS/知识库/浏览器/MCP）",
            )

        tool_desc = "\n".join(f"- {x['name']}: {x['description']}" for x in available_tools)
        llm_model_id = str(instance_config.get("llm_model_id") or "").strip() or None
        llm = get_llm(temperature=0.0, model_id=llm_model_id)

        records: list[dict[str, Any]] = []
        seen_calls: set[str] = set()
        tool_names = {x["name"] for x in available_tools}
        final_answer = ""
        executed = 0

        for _ in range(MAX_TOOL_ROUNDS):
            router_prompt = ROUTER_PROMPT.format(
                tool_descriptions=tool_desc,
                instruction=task.instruction,
                history=_to_short_text(records, limit=3000) if records else "[]",
            )
            decision_resp = await llm.ainvoke([SystemMessage(content=router_prompt), HumanMessage(content="请输出 JSON 决策。")])
            raw = _clean_json(str(decision_resp.content or ""))
            try:
                decision = json.loads(raw)
            except Exception:
                logger.warning("composite_agent_decision_parse_failed", raw=raw[:300])
                break

            action = str(decision.get("action") or "").strip().lower()
            if action == "final":
                final_answer = str(decision.get("final_answer") or "").strip()
                break

            if action != "tool":
                break
            if executed >= MAX_TOOL_CALLS:
                break

            tool_name = str(decision.get("tool_name") or "").strip()
            if tool_name not in tool_names:
                records.append({"tool": tool_name, "success": False, "error": "tool_not_allowed"})
                continue
            tool_args = decision.get("tool_args") if isinstance(decision.get("tool_args"), dict) else {}
            call_sig = f"{tool_name}:{json.dumps(tool_args, ensure_ascii=False, sort_keys=True)}"
            if call_sig in seen_calls:
                records.append({"tool": tool_name, "args": tool_args, "success": False, "error": "duplicate_call_skipped"})
                continue
            seen_calls.add(call_sig)
            started = time.time()
            try:
                result = await asyncio.wait_for(
                    self._dispatch_tool(tool_name, tool_args, task, instance_config),
                    timeout=TOOL_TIMEOUT_SEC,
                )
                elapsed_ms = int((time.time() - started) * 1000)
            except asyncio.TimeoutError:
                result = AgentResult(success=False, error=f"tool_timeout({TOOL_TIMEOUT_SEC}s)", error_code="UPSTREAM_TIMEOUT")
                elapsed_ms = int((time.time() - started) * 1000)
            executed += 1
            records.append(
                {
                    "tool": tool_name,
                    "args": tool_args,
                    "success": bool(result.success),
                    "summary": result.summary or "",
                    "error": result.error or "",
                    "error_code": result.error_code,
                    "duration_ms": elapsed_ms,
                    "data": result.data,
                }
            )
            # 失败回退：aPaaS 失败时尝试数据库；浏览器失败时尝试 MCP。
            if (not result.success) and executed < MAX_TOOL_CALLS:
                fallback = ""
                if tool_name == "query_apaas" and "query_database" in tool_names:
                    fallback = "query_database"
                elif tool_name == "browse_web" and "call_mcp_tool" in tool_names:
                    fallback = "call_mcp_tool"
                if fallback:
                    fb_args = {"instruction": task.instruction}
                    fb_started = time.time()
                    try:
                        fb_res = await asyncio.wait_for(
                            self._dispatch_tool(fallback, fb_args, task, instance_config),
                            timeout=TOOL_TIMEOUT_SEC,
                        )
                        fb_ms = int((time.time() - fb_started) * 1000)
                    except asyncio.TimeoutError:
                        fb_res = AgentResult(success=False, error=f"tool_timeout({TOOL_TIMEOUT_SEC}s)", error_code="UPSTREAM_TIMEOUT")
                        fb_ms = int((time.time() - fb_started) * 1000)
                    executed += 1
                    records.append(
                        {
                            "tool": fallback,
                            "args": fb_args,
                            "success": bool(fb_res.success),
                            "summary": fb_res.summary or "",
                            "error": fb_res.error or "",
                            "error_code": fb_res.error_code,
                            "duration_ms": fb_ms,
                            "data": fb_res.data,
                            "fallback_from": tool_name,
                        }
                    )

            # 有明确成功结果时，给模型机会收尾，避免过度调用
            if result.success and (result.summary or result.data):
                continue

        if not final_answer:
            summary_prompt = FINAL_PROMPT.format(
                instruction=task.instruction,
                history=_to_short_text(records, limit=5000),
            )
            final_resp = await llm.ainvoke([SystemMessage(content=summary_prompt), HumanMessage(content="请给出最终回答。")])
            final_answer = str(final_resp.content or "").strip()

        if not final_answer:
            final_answer = "已完成综合能力调度，但暂未得到明确结论，请补充更具体的约束条件。"

        used_tools = [r.get("tool") for r in records if r.get("tool")]
        any_success = any(bool(r.get("success")) for r in records)
        return AgentResult(
            success=any_success or bool(final_answer),
            summary=final_answer,
            data={"tool_calls": records} if records else None,
            metadata={
                "tools_used": used_tools,
                "tool_rounds": len(records),
                "tool_trace": records,
                "tool_call_limit": MAX_TOOL_CALLS,
                "tool_timeout_sec": TOOL_TIMEOUT_SEC,
            },
        )
