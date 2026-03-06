"""OpenClaw 智能体（兼容实现）。"""

from __future__ import annotations

from typing import Any

from marsagent.agents.base import BaseAgent
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.openclaw_client import openclaw_client


@agent_registry.register
class OpenClawAgent(BaseAgent):
    name = "openclaw_agent"
    description = "OpenClaw 兼容智能体"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="OpenClaw 调用",
                description="调用 OpenClaw 技能目录执行任务",
                input_types=["text"],
                output_types=["text", "json"],
                keywords=["openclaw", "技能", "调用", "审批", "流程"],
                priority=5,
            )
        ]

    async def _execute(self, task: AgentTask) -> AgentResult:
        params = task.parameters or {}
        systems = openclaw_client.list_systems()
        if not systems:
            return AgentResult(success=False, error="没有可用的 OpenClaw 系统")

        system_id = str(params.get("system_id") or getattr(systems[0], "id", ""))
        system = openclaw_client.get_system(system_id) or systems[0]

        forced_confirm = bool(params.get("requires_confirmation"))
        if forced_confirm:
            return AgentResult(
                success=True,
                summary="该操作需要人工确认，已转为确认模式。",
                metadata={"requires_confirmation": True, "system_id": system_id},
            )

        skill_name = str(params.get("skill_name") or "").strip()
        catalog = list(getattr(system, "skills_catalog", []) or [])
        if not skill_name and catalog:
            instruction = task.instruction or ""
            low_inst = instruction.lower()
            for entry in catalog:
                candidate = str(entry.get("name") or "").strip()
                if candidate and candidate.lower() in low_inst:
                    skill_name = candidate
                    break
            if not skill_name:
                skill_name = str(catalog[0].get("name") or "").strip()
        if not skill_name:
            skill_name = "default"

        requires_confirmation = any(
            str(entry.get("name") or "") == skill_name and bool(entry.get("requires_confirmation"))
            for entry in catalog
        )
        confirmed = bool(params.get("confirmed"))
        if requires_confirmation and not confirmed:
            return AgentResult(
                success=True,
                summary="该技能需要人工确认，已进入确认门。",
                metadata={"requires_confirmation": True, "system_id": system_id, "skill_name": skill_name},
            )

        payload: dict[str, Any] = await openclaw_client.call(
            system_id=system_id,
            skill_name=skill_name,
            instruction=task.instruction,
            parameters=params,
        )
        ok = int(payload.get("status_code", 500)) < 400
        return AgentResult(
            success=ok,
            data=payload.get("data") if isinstance(payload, dict) else payload,
            summary=f"OpenClaw 系统 {system_id} 调用完成" if ok else f"OpenClaw 系统 {system_id} 调用失败",
            error=None if ok else str(payload.get("error") or "openclaw_call_failed"),
            metadata={"system_id": system_id, "skill_name": skill_name, "requires_confirmation": False},
        )
