"""API 调用智能体：调用 REST/GraphQL 接口获取数据。"""

from __future__ import annotations

import json
from typing import Any

import httpx
from langchain_core.messages import HumanMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# API 配置存储
_api_configs: dict[str, dict[str, Any]] = {}


def register_api(config: dict[str, Any]) -> None:
    """注册 API 配置。"""
    _api_configs[config["id"]] = config


@agent_registry.register
class APIAgent(BaseAgent):
    """API 调用智能体。

    能力：
    - 调用 REST API 获取数据
    - 支持多种认证方式
    - 响应解析和数据提取
    - 链式 API 调用
    """

    name = "api_agent"
    description = "API 调用智能体：调用 REST/GraphQL 接口获取数据，支持多种认证方式"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="API 调用",
                description="调用 REST 或 GraphQL API 获取数据",
                input_types=["url", "config"],
                output_types=["data", "json"],
                keywords=["API", "接口", "REST", "HTTP", "请求", "调用"],
                priority=6,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证 HTTP 客户端可用。"""
        try:
            import httpx  # noqa: F401
            return True
        except ImportError:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行 API 调用任务。"""
        params = task.parameters

        # 从配置或参数获取 API 信息
        api_id = params.get("api_id", "")
        config = _api_configs.get(api_id, {})

        url = params.get("url") or config.get("url", "")
        method = (params.get("method") or config.get("method", "GET")).upper()
        headers = params.get("headers") or config.get("headers", {})
        body = params.get("body") or config.get("body")
        query_params = params.get("query_params") or config.get("query_params", {})

        # 认证处理
        auth_type = params.get("auth_type") or config.get("auth_type", "")
        auth_token = params.get("auth_token") or config.get("auth_token", "")

        if auth_type == "bearer" and auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        elif auth_type == "api_key":
            key_name = config.get("api_key_name", "X-API-Key")
            headers[key_name] = auth_token

        if not url:
            return AgentResult(success=False, error="缺少 API URL")

        logger.info("api_agent_calling", method=method, url=url)

        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=query_params if query_params else None,
                    json=body if body and method in ("POST", "PUT", "PATCH") else None,
                )
                response.raise_for_status()

                # 解析响应
                content_type = response.headers.get("content-type", "")
                if "json" in content_type:
                    data = response.json()
                elif "xml" in content_type:
                    data = {"raw_xml": response.text}
                else:
                    data = {"raw_text": response.text}

                # 生成摘要
                summary = await self._summarize(task.instruction, data)

                return AgentResult(
                    success=True,
                    data=data,
                    summary=summary,
                    metadata={
                        "url": url,
                        "method": method,
                        "status_code": response.status_code,
                    },
                )

        except httpx.HTTPStatusError as e:
            return AgentResult(
                success=False,
                error=f"API 请求失败: HTTP {e.response.status_code}",
                metadata={"url": url, "status_code": e.response.status_code},
            )
        except Exception as e:
            return AgentResult(success=False, error=f"API 调用失败: {e}")

    async def _summarize(self, instruction: str, data: Any) -> str:
        """生成 API 结果摘要。"""
        preview = json.dumps(data, ensure_ascii=False, default=str)[:2000]
        llm = get_llm()
        prompt = f"用户请求: {instruction}\nAPI 返回数据:\n{preview}\n\n请简要总结数据内容。"
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        return response.content
