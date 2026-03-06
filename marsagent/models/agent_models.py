"""智能体相关数据模型。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from marsagent.models.schemas import ChartData


class AgentStatus(str, Enum):
    """智能体运行状态。"""

    IDLE = "idle"
    RUNNING = "running"
    ERROR = "error"
    DISABLED = "disabled"


class AgentCapability(BaseModel):
    """智能体能力描述，供 Agent-Main 路由决策。"""

    name: str
    description: str
    input_types: list[str] = []
    output_types: list[str] = []
    keywords: list[str] = []
    priority: int = 0


class AgentResult(BaseModel):
    """智能体执行结果的统一格式。"""

    task_id: str = ""
    agent_name: str = ""
    success: bool = True
    data: Any | None = None
    explanation: str = ""
    citations: list[dict[str, Any] | str] = []
    summary: str | None = None
    charts: list[ChartData] = []
    error: str | None = None
    error_code: str | None = None
    retryable: bool = True
    source: str = "none"  # primary | supplement | fallback | none
    execution_time: float = 0.0
    metadata: dict[str, Any] = {}
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AgentInfo(BaseModel):
    """智能体信息（对外暴露的元数据）。"""

    name: str
    description: str
    status: AgentStatus = AgentStatus.IDLE
    capabilities: list[AgentCapability] = []
    total_executions: int = 0
    success_rate: float = 1.0
    avg_execution_time: float = 0.0
