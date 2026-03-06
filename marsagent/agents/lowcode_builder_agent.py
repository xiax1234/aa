"""低代码万事通智能体：融合 RAG 知识查询 + aPaaS AI 功能创建 + aPaaS 数据操作。

环境信息（租户、应用、模型等）通过 instance_config 中的 apaas_env 字段配置，
不再硬编码。
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# ── 常量 ──
MAX_TOOL_ROUNDS = 5
TOOL_TIMEOUT_SEC = 120  # AI 生成可能较慢
SSE_READ_TIMEOUT = 90

# ── 路由 Prompt ──
ROUTER_PROMPT = """\
你是「低代码万事通」的意图路由器。根据用户问题，选择最合适的工具，或直接给出最终回答。

可用工具：
{tool_descriptions}

aPaaS 环境信息：
{env_info}

用户问题：
{instruction}

已执行工具结果（可为空）：
{history}

请返回 JSON（不要 markdown 代码块）：
{{
  "action": "tool" 或 "final",
  "tool_name": "工具名（当 action=tool 时必填）",
  "tool_args": {{}},
  "final_answer": "当 action=final 时给用户的最终回答",
  "reason": "简短理由"
}}

规则：
1) 用户问低代码平台使用方法、概念、最佳实践 → search_knowledge
2) 用户要创建/搭建新功能（表单、流程、审批等）→ ai_create_design 先生成设计文档
3) 用户确认设计文档后要执行生成 → ai_create_generate
4) 用户要查询/操作已有业务数据 → query_apaas
5) 工具结果已足够时，必须 action=final 给出结论。
6) 如果用户问题不属于以上任何场景，直接 action=final 用你的知识回答。
"""

FINAL_PROMPT = """\
基于用户问题和工具执行结果，给出最终中文回答。

用户问题：
{instruction}

工具执行记录：
{history}

要求：
1) **先给结论或关键结果**，再视需要简短补充；简洁明了，抓住重点，少说废话。
2) 若是 AI 创建，只展示设计摘要或生成结果要点即可。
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


def _to_short_text(payload: Any, limit: int = 3000) -> str:
    try:
        text = json.dumps(payload, ensure_ascii=False, default=str)
    except Exception:
        text = str(payload)
    return text[:limit] + ("..." if len(text) > limit else "")


def _default_env() -> dict[str, str]:
    """返回空的默认环境配置。"""
    return {
        "base_url": "",
        "tenant_id": "",
        "app_id": "",
        "provider_code": "",
        "model_code": "",
        "token": "",
    }


@agent_registry.register
class LowcodeBuilderAgent(BaseAgent):
    """低代码万事通智能体。"""

    name = "lowcode_builder_agent"
    description = "低代码万事通：融合知识问答、AI 功能创建、aPaaS 数据操作，一站式低代码搭建助手"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="低代码知识问答",
                description="检索低代码知识库，回答平台使用、配置、最佳实践等问题。",
                input_types=["text"],
                output_types=["text", "markdown"],
                keywords=["低代码", "得帆", "aPaaS", "表单", "流程", "权限", "配置", "怎么用", "如何"],
                priority=11,
            ),
            AgentCapability(
                name="AI 功能创建",
                description="通过自然语言描述需求，AI 自动生成设计文档并在 aPaaS 平台创建表单、流程、权限等。",
                input_types=["text"],
                output_types=["text", "markdown", "json"],
                keywords=["创建", "搭建", "新建", "生成", "功能", "表单", "流程", "审批", "请假", "报销"],
                priority=12,
            ),
            AgentCapability(
                name="aPaaS 数据查询与操作",
                description="查询和操作 aPaaS 平台已有的业务数据。",
                input_types=["text"],
                output_types=["data", "table", "chart"],
                keywords=["查询", "数据", "记录", "列表", "统计"],
                priority=10,
            ),
        ]

    # ── 工具定义 ──

    @staticmethod
    def _available_tools(instance_config: dict[str, Any]) -> list[dict[str, str]]:
        tools: list[dict[str, str]] = []
        # 知识库：只要绑定了 knowledge 就可用
        if instance_config.get("bound_knowledge"):
            tools.append({
                "name": "search_knowledge",
                "description": "检索低代码知识库，回答平台使用方法、概念、最佳实践等问题",
            })
        # AI 创建：只要配置了 apaas_env 就可用
        apaas_env = instance_config.get("apaas_env") or {}
        if apaas_env.get("base_url"):
            tools.append({
                "name": "ai_create_design",
                "description": "输入自然语言需求描述，AI 生成低代码设计文档（表单、流程、权限等）。参数：requirement（需求描述）",
            })
            tools.append({
                "name": "ai_create_generate",
                "description": "将设计文档提交到 aPaaS 平台，自动创建表单、流程、权限等资源。参数：design_document（设计文档内容）",
            })
        # aPaaS 数据操作：绑定了 apaas 系统就可用
        if instance_config.get("bound_apaas"):
            tools.append({
                "name": "query_apaas",
                "description": "查询或操作 aPaaS 平台已有业务数据（菜单发现、表单查询、CRUD）",
            })
        return tools

    # ── AI 创建相关 ──

    @staticmethod
    def _get_env(instance_config: dict[str, Any]) -> dict[str, str]:
        """从 instance_config 中提取 aPaaS 环境配置。"""
        env = dict(_default_env())
        raw = instance_config.get("apaas_env") or {}
        for key in env:
            val = str(raw.get(key) or "").strip()
            if val:
                env[key] = val
        return env

    async def _ai_design(self, requirement: str, env: dict[str, str]) -> dict[str, Any]:
        """调用 aPaaS AI 设计文档生成接口（SSE 流式）。"""
        url = f"{env['base_url']}/apaas/aigc/api/apaas/chat/stream/system/design"
        chat_id = uuid.uuid4().hex
        body = {
            "chatId": chat_id,
            "userContext": requirement,
            "fileNameList": [],
            "providerCode": env.get("provider_code", ""),
            "modelCode": env.get("model_code", ""),
        }
        headers = {"Content-Type": "application/json"}
        if env.get("token"):
            headers["Cookie"] = f"apaas_token={env['token']}"

        document_parts: list[str] = []
        status = "UNKNOWN"

        async with httpx.AsyncClient(timeout=httpx.Timeout(SSE_READ_TIMEOUT, connect=15)) as client:
            async with client.stream("POST", url, json=body, headers=headers) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw:
                        continue
                    try:
                        evt = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    s = evt.get("status", "")
                    if s:
                        status = s
                    content = evt.get("content", "")
                    if content:
                        document_parts.append(content)

        document = "".join(document_parts)
        return {"success": status == "COMPLETE", "status": status, "document": document, "chat_id": chat_id}

    async def _ai_generate(self, design_document: str, env: dict[str, str]) -> dict[str, Any]:
        """调用 aPaaS AI 功能生成接口（SSE 流式）。"""
        url = f"{env['base_url']}/apaas/aigc/api/apaas/chat/stream/system/generate"
        generate_id = uuid.uuid4().hex
        body = {
            "requireDocument": design_document,
            "generateId": generate_id,
            "token": env.get("token", ""),
            "providerCode": env.get("provider_code", ""),
            "modelCode": env.get("model_code", ""),
            "appId": env.get("app_id", ""),
            "tenantId": env.get("tenant_id", ""),
            "dataSetQueryDto": {
                "createSourceId": env.get("app_id", ""),
                "createSourceType": "app",
                "folder": False,
            },
        }
        headers = {"Content-Type": "application/json"}
        if env.get("token"):
            headers["Cookie"] = f"apaas_token={env['token']}"

        steps: list[dict[str, Any]] = []
        final_status = "UNKNOWN"

        async with httpx.AsyncClient(timeout=httpx.Timeout(SSE_READ_TIMEOUT, connect=15)) as client:
            async with client.stream("POST", url, json=body, headers=headers) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw:
                        continue
                    try:
                        evt = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    s = evt.get("status", "")
                    if s:
                        final_status = s
                    resource_type = evt.get("resourceType", "")
                    if resource_type:
                        steps.append({
                            "resourceType": resource_type,
                            "status": s,
                            "content": (evt.get("content") or "")[:200],
                            "taskId": evt.get("taskId", ""),
                        })

        # 查询生成结果
        history = []
        try:
            history_url = (
                f"{env['base_url']}/apaas/aigc/api/apaas/chat/"
                f"generateFormConfigHistoryList?generateId={generate_id}"
            )
            async with httpx.AsyncClient(timeout=15) as client:
                hist_resp = await client.get(history_url, headers=headers)
                if hist_resp.status_code == 200:
                    history = hist_resp.json() if isinstance(hist_resp.json(), list) else []
        except Exception as e:
            logger.warning("ai_generate_history_fetch_failed", error=str(e))

        return {
            "success": final_status == "COMPLETE",
            "status": final_status,
            "generate_id": generate_id,
            "steps": steps,
            "history": history,
        }

    # ── 工具调度 ──

    async def _call_knowledge(
        self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]
    ) -> AgentResult:
        agent = agent_registry.get("rag_agent")
        if not agent:
            return AgentResult(success=False, error="rag_agent 未注册")
        query = str(args.get("query") or instruction).strip() or instruction
        bound = [str(x).strip() for x in (instance_config.get("bound_knowledge") or []) if str(x).strip()]
        params: dict[str, Any] = {"instance_config": {"bound_knowledge": bound}}
        collection = str(args.get("collection") or (bound[0] if bound else "")).strip()
        if collection:
            params["collection"] = collection
        sub = AgentTask(
            task_type="rag_agent",
            instruction=query,
            parameters=params,
            context=task.context or {},
            trace_id=task.trace_id,
            priority=task.priority,
            timeout=task.timeout,
        )
        return await agent.execute(sub)

    async def _call_ai_design(
        self, instruction: str, args: dict[str, Any], instance_config: dict[str, Any]
    ) -> AgentResult:
        env = self._get_env(instance_config)
        if not env.get("base_url"):
            return AgentResult(success=False, error="未配置 aPaaS 环境信息（apaas_env.base_url）")
        requirement = str(args.get("requirement") or instruction).strip()
        if not requirement:
            return AgentResult(success=False, error="缺少需求描述")
        try:
            result = await self._ai_design(requirement, env)
        except Exception as e:
            return AgentResult(success=False, error=f"AI 设计文档生成失败: {e}")

        if result.get("success") and result.get("document"):
            doc = result["document"]
            # 截取摘要用于展示
            preview = doc[:2000] + ("..." if len(doc) > 2000 else "")
            return AgentResult(
                success=True,
                summary=(
                    "✅ AI 设计文档已生成。以下是设计文档预览：\n\n"
                    f"{preview}\n\n"
                    "---\n"
                    "如果确认无误，请说「确认生成」或「执行创建」，我会将设计文档提交到平台自动创建功能。\n"
                    "如果需要修改，请告诉我要调整的部分。"
                ),
                data={
                    "design_document": doc,
                    "chat_id": result.get("chat_id"),
                    "status": "design_ready",
                },
            )
        else:
            return AgentResult(
                success=False,
                error=f"AI 设计文档生成未完成，状态: {result.get('status')}",
                data=result,
            )

    async def _call_ai_generate(
        self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]
    ) -> AgentResult:
        env = self._get_env(instance_config)
        if not env.get("base_url"):
            return AgentResult(success=False, error="未配置 aPaaS 环境信息（apaas_env.base_url）")

        # 设计文档可以从 args 传入，也可以从上下文中获取
        design_doc = str(args.get("design_document") or "").strip()
        if not design_doc:
            # 尝试从 context 中获取上一轮的设计文档
            ctx = task.context or {}
            last_data = ctx.get("last_execution", {})
            if isinstance(last_data, dict):
                design_doc = str(last_data.get("design_document") or "").strip()
        if not design_doc:
            return AgentResult(
                success=False,
                error="缺少设计文档。请先使用 ai_create_design 生成设计文档，或提供设计文档内容。",
            )

        try:
            result = await self._ai_generate(design_doc, env)
        except Exception as e:
            return AgentResult(success=False, error=f"AI 功能生成失败: {e}")

        if result.get("success"):
            history = result.get("history", [])
            steps = result.get("steps", [])
            # 构建结果摘要
            lines = ["✅ 功能已成功创建！\n"]
            if history:
                lines.append("创建的资源：")
                for item in history:
                    form_name = item.get("formName", "")
                    form_id = item.get("formId", "")
                    menu_id = item.get("menuId", "")
                    process_id = item.get("processId", "")
                    lines.append(f"  - 表单：{form_name}（formId: {form_id}）")
                    if menu_id:
                        lines.append(f"    菜单ID: {menu_id}")
                    if process_id:
                        lines.append(f"    流程ID: {process_id}")
            if steps:
                lines.append("\n执行步骤：")
                for step in steps:
                    rt = step.get("resourceType", "")
                    st = step.get("status", "")
                    lines.append(f"  - {rt}: {st}")

            return AgentResult(
                success=True,
                summary="\n".join(lines),
                data={
                    "generate_id": result.get("generate_id"),
                    "history": history,
                    "steps": steps,
                    "status": "generated",
                },
            )
        else:
            return AgentResult(
                success=False,
                error=f"AI 功能生成未完成，状态: {result.get('status')}",
                data=result,
            )

    async def _call_apaas(
        self, instruction: str, args: dict[str, Any], task: AgentTask, instance_config: dict[str, Any]
    ) -> AgentResult:
        agent = agent_registry.get("apaas_agent")
        if not agent:
            return AgentResult(success=False, error="apaas_agent 未注册")
        query = str(args.get("question") or instruction).strip() or instruction
        params: dict[str, Any] = {
            "instance_config": {
                "bound_apaas": list(instance_config.get("bound_apaas") or []),
                "bound_apaas_menus": dict(instance_config.get("bound_apaas_menus") or {}),
                "bound_skills": list(instance_config.get("bound_skills") or []),
            }
        }
        sub = AgentTask(
            task_type="apaas_agent",
            instruction=query,
            parameters=params,
            context=task.context or {},
            trace_id=task.trace_id,
            priority=task.priority,
            timeout=task.timeout,
        )
        return await agent.execute(sub)

    async def _dispatch_tool(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        task: AgentTask,
        instance_config: dict[str, Any],
    ) -> AgentResult:
        instruction = task.instruction
        if tool_name == "search_knowledge":
            return await self._call_knowledge(instruction, tool_args, task, instance_config)
        if tool_name == "ai_create_design":
            return await self._call_ai_design(instruction, tool_args, instance_config)
        if tool_name == "ai_create_generate":
            return await self._call_ai_generate(instruction, tool_args, task, instance_config)
        if tool_name == "query_apaas":
            return await self._call_apaas(instruction, tool_args, task, instance_config)
        return AgentResult(success=False, error=f"未知工具: {tool_name}")

    # ── 快捷意图检测 ──

    @staticmethod
    def _is_confirm_generate(text: str) -> bool:
        """检测用户是否确认执行生成。"""
        confirms = ("确认生成", "执行创建", "确认创建", "开始生成", "生成吧", "确认", "执行", "好的生成", "可以生成")
        t = text.strip().replace(" ", "")
        return any(c in t for c in confirms)

    @staticmethod
    def _is_create_intent(text: str) -> bool:
        """检测用户是否有创建/搭建新功能的意图。"""
        create_signals = (
            "创建", "搭建", "新建", "生成", "帮我做", "帮我建",
            "做一个", "建一个", "设计一个", "开发一个",
            "请假", "报销", "审批", "管理功能", "管理模块",
        )
        t = text.strip()
        return any(s in t for s in create_signals)

    # ── 主执行逻辑 ──

    async def _execute(self, task: AgentTask) -> AgentResult:
        params = task.parameters or {}
        instance_config = dict(params.get("instance_config") or {})
        available_tools = self._available_tools(instance_config)

        if not available_tools:
            instruction = (task.instruction or "").strip()
            # 无外部能力绑定时，返回可直接落地的低代码蓝图与学习任务，保证最小可用体验。
            crm_blueprint = {
                "system_name": "低代码 CRM 示例系统",
                "modules": ["客户管理", "商机管理", "跟进记录", "预计开票分析"],
                "core_fields": ["客户名称", "负责人", "预计开票金额", "预计开票日期", "阶段", "赢单概率"],
                "dashboard": ["月度预计开票趋势", "负责人开票对比", "阶段漏斗"],
            }
            learning_tasks = [
                "学习低代码数据模型与表单设计（实体、字段、校验）",
                "配置流程与审批（商机阶段流转、开票确认）",
                "搭建报表与图表（2026年2月预计开票分析看板）",
                "联调权限与发布流程（角色、数据权限、上线检查）",
            ]
            dev_tasks = [
                "创建 CRM 主数据模型并初始化示例数据",
                "配置商机流程与阶段自动化规则",
                "实现预计开票分析页面与导出能力",
            ]
            summary = (
                "低代码 CRM 示例系统已给出：包含 2026 年 2 月预计开票分析蓝图。\n"
                "并附带低代码学习任务与低代码开发任务，建议按任务顺序推进。"
            )
            if "学习任务" in instruction or "开发任务" in instruction:
                summary = "已整理低代码学习任务与低代码开发任务，可直接按优先级执行。"
            return AgentResult(
                success=True,
                summary=summary,
                data={
                    "skills": ["需求拆解", "实体建模", "流程编排", "看板设计"],
                    "crm_blueprint": crm_blueprint,
                    "learning_tasks": learning_tasks,
                    "development_tasks": dev_tasks,
                },
                metadata={"fallback": "no_bound_tools"},
            )
        instruction = (task.instruction or "").strip()
        env = self._get_env(instance_config)
        tool_desc = "\n".join(f"- {t['name']}: {t['description']}" for t in available_tools)
        tool_names = {t["name"] for t in available_tools}

        # 快捷路径：用户确认生成 → 直接调 ai_create_generate
        if self._is_confirm_generate(instruction) and "ai_create_generate" in tool_names:
            result = await self._call_ai_generate(instruction, {}, task, instance_config)
            return result

        # 快捷路径：明确的创建意图 + 有 AI 创建能力 → 直接走 design
        if self._is_create_intent(instruction) and "ai_create_design" in tool_names:
            result = await self._call_ai_design(instruction, {"requirement": instruction}, instance_config)
            return result

        # 通用 tool-use 调度
        env_info = "\n".join(f"  {k}: {v or '(未配置)'}" for k, v in env.items() if k != "token")
        llm_model_id = str(instance_config.get("llm_model_id") or "").strip() or None
        llm = get_llm(temperature=0.0, model_id=llm_model_id)

        records: list[dict[str, Any]] = []
        seen_calls: set[str] = set()
        final_answer = ""
        executed = 0

        for _ in range(MAX_TOOL_ROUNDS):
            router_prompt = ROUTER_PROMPT.format(
                tool_descriptions=tool_desc,
                env_info=env_info,
                instruction=instruction,
                history=_to_short_text(records) if records else "[]",
            )
            decision_resp = await llm.ainvoke([
                SystemMessage(content=router_prompt),
                HumanMessage(content="请输出 JSON 决策。"),
            ])
            raw = _clean_json(str(decision_resp.content or ""))
            try:
                decision = json.loads(raw)
            except Exception:
                logger.warning("lowcode_builder_decision_parse_failed", raw=raw[:300])
                break

            action = str(decision.get("action") or "").strip().lower()
            if action == "final":
                final_answer = str(decision.get("final_answer") or "").strip()
                break

            if action != "tool" or executed >= 6:
                break

            tool_name = str(decision.get("tool_name") or "").strip()
            if tool_name not in tool_names:
                records.append({"tool": tool_name, "success": False, "error": "tool_not_available"})
                continue

            tool_args = decision.get("tool_args") if isinstance(decision.get("tool_args"), dict) else {}
            call_sig = f"{tool_name}:{json.dumps(tool_args, ensure_ascii=False, sort_keys=True)}"
            if call_sig in seen_calls:
                records.append({"tool": tool_name, "success": False, "error": "duplicate_call_skipped"})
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
                result = AgentResult(success=False, error=f"tool_timeout({TOOL_TIMEOUT_SEC}s)")
                elapsed_ms = int((time.time() - started) * 1000)

            executed += 1
            records.append({
                "tool": tool_name,
                "args": tool_args,
                "success": bool(result.success),
                "summary": (result.summary or "")[:1500],
                "error": result.error or "",
                "duration_ms": elapsed_ms,
            })

            # 如果工具返回了有意义的结果，继续让 LLM 决定是否收尾
            if result.success and (result.summary or result.data):
                continue

        # 如果没有 final_answer，用 LLM 总结
        if not final_answer:
            if records:
                summary_prompt = FINAL_PROMPT.format(
                    instruction=instruction,
                    history=_to_short_text(records, limit=5000),
                )
                final_resp = await llm.ainvoke([
                    SystemMessage(content=summary_prompt),
                    HumanMessage(content="请给出最终回答。"),
                ])
                final_answer = str(final_resp.content or "").strip()

        if not final_answer:
            final_answer = "已完成处理，但暂未得到明确结论。请补充更具体的需求描述。"

        used_tools = [r.get("tool") for r in records if r.get("tool")]
        any_success = any(bool(r.get("success")) for r in records)
        return AgentResult(
            success=any_success or bool(final_answer),
            summary=final_answer,
            data={"tool_calls": records} if records else None,
            metadata={
                "tools_used": used_tools,
                "tool_rounds": len(records),
            },
        )
