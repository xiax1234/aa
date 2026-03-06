"""MCP 调用智能体：连接和调用多个 MCP 服务获取数据。"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.mcp_client import mcp_client
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

MCP_ROUTING_PROMPT = """你是 MCP 工具路由助手。根据用户请求，选择最合适的 MCP 工具来完成任务。

## 可用的 MCP 服务和工具

{tools_summary}

## 用户请求

{user_request}

## 输出格式

返回 JSON（不要 markdown 标记）：

{{
    "calls": [
        {{
            "service_id": "服务ID",
            "tool_name": "工具名称",
            "arguments": {{}}
        }}
    ],
    "reasoning": "选择理由"
}}

如果没有合适的工具，返回空 calls 列表。"""


@agent_registry.register
class MCPAgent(BaseAgent):
    """MCP 调用智能体。

    能力：
    - 自动发现 MCP 服务的可用工具
    - 根据用户需求选择合适的 MCP 工具
    - 执行单个或多个 MCP 工具调用
    - 整合多工具结果
    """

    name = "mcp_agent"
    description = "MCP 调用智能体：连接多个 MCP 服务，自动选择和调用合适的工具获取数据"

    def get_capabilities(self) -> list[AgentCapability]:
        """动态生成能力列表，包含已注册的 MCP 服务信息。"""
        services = mcp_client.list_services()

        # 基础能力
        base_keywords = ["MCP", "工具", "服务", "接口", "外部"]

        if not services:
            return [
                AgentCapability(
                    name="MCP 工具调用",
                    description="通过 MCP 协议调用外部服务的工具（当前无已注册服务）",
                    input_types=["text"],
                    output_types=["data", "text"],
                    keywords=base_keywords,
                    priority=7,
                ),
            ]

        # 为每个已注册的 MCP 服务生成独立的能力描述
        capabilities = []
        all_keywords = list(base_keywords)

        for svc in services:
            # 从服务名称和描述中提取关键词
            svc_keywords = [svc.name]
            if svc.description:
                svc_keywords.extend([w for w in svc.description.replace("，", " ").replace("、", " ").split() if len(w) >= 2])

            # 如果已探测过工具，把工具名称和描述也加进来（自动学习）
            cached_tools = mcp_client._capabilities_cache.get(svc.id, [])
            tool_descs = []
            for tool in cached_tools:
                tool_name = tool.get("name", "")
                tool_desc = tool.get("description", "")
                if tool_name:
                    svc_keywords.append(tool_name)
                if tool_desc:
                    # 提取工具描述中的关键词
                    svc_keywords.extend([w for w in tool_desc.replace("，", " ").replace("、", " ").replace("。", " ").split() if 2 <= len(w) <= 10])
                    tool_descs.append(f"{tool_name}: {tool_desc[:60]}")

            all_keywords.extend(svc_keywords)

            desc = f"通过 MCP 服务「{svc.name}」获取数据。{svc.description or ''}"
            if tool_descs:
                desc += f"\n可用工具: {'; '.join(tool_descs[:8])}"

            capabilities.append(
                AgentCapability(
                    name=f"MCP:{svc.name}",
                    description=desc,
                    input_types=["text"],
                    output_types=["data", "text"],
                    keywords=list(set(svc_keywords + ["MCP"])),
                    priority=9,
                ),
            )

        # 加一个汇总能力
        svc_names = "、".join([s.name for s in services])
        capabilities.insert(0, AgentCapability(
            name="MCP 工具调用",
            description=f"通过 MCP 协议调用外部服务。已注册服务：{svc_names}",
            input_types=["text"],
            output_types=["data", "text"],
            keywords=list(set(all_keywords)),
            priority=9,
        ))

        return capabilities

    @staticmethod
    def _resolve_image_params(params: dict[str, Any]) -> dict[str, Any]:
        """将本地图片路径转为纯 base64 编码，供云端 MCP 服务使用。"""
        import base64
        import pathlib

        resolved = dict(params)
        image_keys = ["image_url", "image", "url", "file_path", "image_path", "img", "img_url"]

        for key in image_keys:
            val = resolved.get(key, "")
            if isinstance(val, str) and val.startswith("/uploads/"):
                local_path = pathlib.Path("uploads") / val.split("/uploads/")[-1]
                if local_path.exists():
                    b64 = base64.b64encode(local_path.read_bytes()).decode()
                    # 纯 base64，不加 data:xxx;base64, 前缀（百度等 API 要求纯 base64）
                    resolved[key] = b64
                    logger.info("image_converted_to_base64", key=key, file=str(local_path), size_kb=round(len(b64)/1024))

        return resolved

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行 MCP 工具调用任务。若 task.parameters 含 instance_config.bound_mcp，则仅使用该实例接入的 MCP 服务。"""
        instruction = task.instruction
        params = task.parameters
        trace_id = str(params.get("_trace_id") or "").strip()

        # 将本地图片路径转为 base64
        params = self._resolve_image_params(params)

        instance_config = params.get("instance_config") or {}
        bound_mcp = instance_config.get("bound_mcp")
        if bound_mcp is not None and len(bound_mcp) == 0:
            return AgentResult(
                success=False,
                error="该智能体未接入任何 MCP 服务，请在配置中至少选择一个 MCP 服务",
            )
        bound_mcp = list(bound_mcp or [])

        # 检查是否有注册的 MCP 服务
        services = mcp_client.list_services()
        if not services:
            return AgentResult(
                success=False,
                error="没有注册任何 MCP 服务，请先配置 MCP 服务连接",
            )

        # 实例配置了 bound_mcp 时，只使用接入的 MCP
        if bound_mcp:
            services = [s for s in services if s.id in bound_mcp]
            if not services:
                return AgentResult(
                    success=False,
                    error="该智能体实例未接入可用的 MCP 服务，或所选 MCP 服务未就绪",
                )

        # 如果直接指定了服务和工具，直接调用（实例模式下需在 bound_mcp 内）
        if params.get("service_id") and params.get("tool_name"):
            sid = params["service_id"]
            if bound_mcp and sid not in bound_mcp:
                return AgentResult(success=False, error=f"该智能体实例未接入 MCP 服务 {sid}")
            return await self._direct_call(
                sid,
                params["tool_name"],
                params.get("arguments", {}),
                trace_id=trace_id,
            )

        # 自动发现工具（仅对当前允许的服务）
        for service in services:
            try:
                await mcp_client.discover_tools(service.id)
            except Exception as e:
                logger.warning("mcp_discover_failed", service_id=service.id, error=str(e))

        allowed_ids = [s.id for s in services] if bound_mcp else None
        tools_summary = mcp_client.get_tools_summary(service_ids=allowed_ids)
        if not tools_summary.strip():
            return AgentResult(success=False, error="MCP 服务已连接但未发现可用工具")

        # 用 LLM 路由到合适的工具（把参数信息也传过去，如 image_url）
        extra_context = ""
        if params:
            import json as _json
            extra_context = f"\n\n用户提供的额外参数: {_json.dumps(params, ensure_ascii=False)}"
        calls = await self._route_to_tools(instruction + extra_context, tools_summary)

        if not calls:
            return AgentResult(
                success=False,
                error="没有找到合适的 MCP 工具来处理此请求",
                summary=f"可用工具:\n{tools_summary}",
            )

        # 转换调用参数中的本地图片路径为 base64
        for call in calls:
            if call.get("arguments"):
                call["arguments"] = self._resolve_image_params(call["arguments"])

        # 执行调用
        results = await mcp_client.call_tools_parallel(calls, trace_id=trace_id)

        # 整合结果
        all_data = []
        errors = []
        for i, r in enumerate(results):
            if isinstance(r, dict) and "error" in r:
                errors.append(f"调用 {calls[i]['tool_name']} 失败: {r['error']}")
            else:
                all_data.append({"tool": calls[i]["tool_name"], "result": r})

        summary = await self._summarize_results(instruction, all_data, errors)

        return AgentResult(
            success=len(all_data) > 0,
            data=all_data if all_data else None,
            summary=summary,
            error="; ".join(errors) if errors and not all_data else None,
            metadata={"calls_made": len(calls), "successes": len(all_data), "failures": len(errors)},
        )

    async def _direct_call(
        self, service_id: str, tool_name: str, arguments: dict, trace_id: str = ""
    ) -> AgentResult:
        """直接调用指定的 MCP 工具。"""
        try:
            result = await mcp_client.call_tool(service_id, tool_name, arguments, trace_id=trace_id)
            return AgentResult(
                success=True,
                data=result,
                summary=f"成功调用 MCP 工具 {tool_name}",
                metadata={"service_id": service_id, "tool_name": tool_name},
            )
        except Exception as e:
            return AgentResult(success=False, error=f"MCP 工具调用失败: {e}")

    async def _route_to_tools(
        self, instruction: str, tools_summary: str
    ) -> list[dict[str, Any]]:
        """用 LLM 决定调用哪些 MCP 工具。"""
        llm = get_llm(temperature=0.0)
        prompt = MCP_ROUTING_PROMPT.format(
            tools_summary=tools_summary,
            user_request=instruction,
        )

        response = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = response.content.strip()

        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1])

        try:
            data = json.loads(raw)
            return data.get("calls", [])
        except json.JSONDecodeError:
            logger.warning("mcp_routing_parse_failed", raw=raw[:200])
            return []

    async def _summarize_results(
        self, instruction: str, data: list, errors: list
    ) -> str:
        """总结 MCP 调用结果。"""
        if not data and errors:
            return f"所有 MCP 调用均失败: {'; '.join(errors)}"

        data_preview = json.dumps(data, ensure_ascii=False, default=str)[:3000]
        llm = get_llm()
        prompt = f"用户请求: {instruction}\nMCP 工具返回数据:\n{data_preview}\n\n请简要总结数据内容。"
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        return response.content

    async def health_check(self) -> bool:
        return len(mcp_client.list_services()) > 0
