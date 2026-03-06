"""所有智能体的基类定义。"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from marsagent.models.agent_models import AgentCapability, AgentInfo, AgentResult, AgentStatus
from marsagent.models.task_models import AgentTask
from marsagent.config.llm_config import llm_audit_context
from marsagent.utils.logger import get_logger
from marsagent.utils.telemetry import record_agent_execution, record_trace_event

logger = get_logger(__name__)


class BaseAgent(ABC):
    """所有子智能体的抽象基类。

    子智能体必须继承此类并实现:
    - get_capabilities(): 声明能力清单
    - _execute(): 实际执行逻辑
    """

    name: str = "base_agent"
    description: str = "基础智能体"
    output_schema: type[BaseModel] | None = None

    def __init__(self) -> None:
        self.status: AgentStatus = AgentStatus.IDLE
        self._total_executions: int = 0
        self._success_count: int = 0
        self._total_time: float = 0.0

    @abstractmethod
    def get_capabilities(self) -> list[AgentCapability]:
        """声明该智能体的能力清单。"""
        ...

    @abstractmethod
    async def _execute(self, task: AgentTask) -> AgentResult:
        """内部执行逻辑，子类实现。"""
        ...

    async def execute(self, task: AgentTask) -> AgentResult:
        """执行任务并返回结果（带监控、日志、异常捕获）。"""
        self.status = AgentStatus.RUNNING
        self._total_executions += 1
        start_time = time.time()

        logger.info(
            "agent_execution_started",
            agent=self.name,
            task_id=task.task_id,
            task_type=task.task_type,
        )
        trace_id = str((task.parameters or {}).get("_trace_id") or task.trace_id or "").strip()
        if trace_id:
            record_trace_event(
                trace_id=trace_id,
                phase="agent",
                step=f"{self.name}:start",
                status="running",
                agent_name=self.name,
                message=task.instruction[:120],
            )

        try:
            with llm_audit_context(agent_name=self.name, trace_id=trace_id):
                result = await self._execute(task)
            elapsed = time.time() - start_time
            result.task_id = task.task_id
            result.agent_name = self.name
            result.execution_time = round(elapsed, 3)

            if result.success:
                self._success_count += 1

            self._total_time += elapsed
            self.status = AgentStatus.IDLE

            record_agent_execution(self.name, result.success, elapsed)

            meta = result.metadata or {}
            log_extra: dict[str, Any] = {}
            for key in ("datasource_id", "sql", "menu_name", "row_count", "code", "error_code", "retries"):
                val = meta.get(key)
                if val is None:
                    continue
                if key == "sql":
                    log_extra["sql"] = str(val)[:120]
                elif key == "code":
                    log_extra["code_length"] = len(str(val))
                else:
                    log_extra[key] = val
            if "row_count" not in log_extra and isinstance(result.data, dict):
                rows = result.data.get("rows")
                if isinstance(rows, list):
                    log_extra["row_count"] = len(rows)
                elif result.data.get("row_count") is not None:
                    log_extra["row_count"] = result.data.get("row_count")

            logger.info(
                "agent_execution_completed",
                agent=self.name,
                task_id=task.task_id,
                success=result.success,
                elapsed=round(elapsed, 3),
                summary_length=len(result.summary or ""),
                has_charts=bool(result.charts),
                **log_extra,
            )
            if trace_id:
                record_trace_event(
                    trace_id=trace_id,
                    phase="agent",
                    step=f"{self.name}:end",
                    status="done" if result.success else "error",
                    elapsed_ms=int(elapsed * 1000),
                    error_code=result.error_code or "",
                    agent_name=self.name,
                    message=(result.summary or result.error or "")[:160],
                    metadata={"task_id": task.task_id},
                )

            return result

        except Exception as e:
            elapsed = time.time() - start_time
            self._total_time += elapsed
            self.status = AgentStatus.ERROR

            record_agent_execution(self.name, False, elapsed)

            logger.error(
                "agent_execution_failed",
                agent=self.name,
                task_id=task.task_id,
                error=str(e),
                elapsed=round(elapsed, 3),
            )
            if trace_id:
                record_trace_event(
                    trace_id=trace_id,
                    phase="agent",
                    step=f"{self.name}:exception",
                    status="error",
                    elapsed_ms=int(elapsed * 1000),
                    error_code="AGENT_EXCEPTION",
                    agent_name=self.name,
                    message=str(e)[:160],
                    metadata={"task_id": task.task_id},
                )

            return AgentResult(
                task_id=task.task_id,
                agent_name=self.name,
                success=False,
                error=str(e),
                execution_time=round(elapsed, 3),
            )

    async def health_check(self) -> bool:
        """健康检查，默认返回 True，子类可覆盖。"""
        return True

    def get_info(self) -> AgentInfo:
        """获取智能体信息。"""
        avg_time = self._total_time / max(self._total_executions, 1)
        success_rate = self._success_count / max(self._total_executions, 1)
        return AgentInfo(
            name=self.name,
            description=self.description,
            status=self.status,
            capabilities=self.get_capabilities(),
            total_executions=self._total_executions,
            success_rate=round(success_rate, 3),
            avg_execution_time=round(avg_time, 3),
        )

    def get_capabilities_text(self) -> str:
        """将能力清单转为可读文本，供 LLM 理解。"""
        caps = self.get_capabilities()
        lines = [
            f"智能体: {self.name} - {self.description}",
            "能力清单:",
        ]
        for cap in caps:
            lines.append(f"- {cap.name}: {cap.description}")
            if cap.keywords:
                lines.append(f"  关键词: {', '.join(cap.keywords)}")
        lines.extend(
            [
                "",
                "提示:",
                "- 如果你要我执行某个具体动作（例如发送通知、调用 API、处理文件），请提供必要参数或配置；否则我会先输出能力清单与所需信息。",
            ]
        )
        return "\n".join(lines)
