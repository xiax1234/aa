"""任务相关数据模型。"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from marsagent.utils.helpers import generate_task_id


class TaskStatus(str, Enum):
    """任务状态。"""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class AgentTask(BaseModel):
    """智能体任务输入。"""

    task_id: str = Field(default_factory=generate_task_id)
    task_type: str = ""
    instruction: str = ""
    parameters: dict[str, Any] = {}
    context: dict[str, Any] = {}
    trace_id: str = ""
    timeout: int = 300
    priority: int = 0


class StepRole(str, Enum):
    """步骤在协同执行中的角色。"""

    PRIMARY = "primary"          # 主路径：最可能正确的数据源
    SUPPLEMENT = "supplement"    # 辅助路径：补充参考数据
    FALLBACK = "fallback"        # 降级路径：主路径失败时使用


class Confidence(str, Enum):
    """步骤结果的置信度。"""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class PlanStrategy(str, Enum):
    """执行策略。"""

    SINGLE = "single"                    # 单 Agent 足够
    PARALLEL_EXPLORE = "parallel_explore" # 多路并行探测


class TaskStep(BaseModel):
    """任务执行计划中的单个步骤。"""

    step_id: int
    agent_name: str
    instruction: str
    parameters: dict[str, Any] = {}
    depends_on: list[int] = []
    status: TaskStatus = TaskStatus.PENDING
    result_key: str = ""
    role: StepRole = StepRole.PRIMARY
    confidence: Confidence = Confidence.HIGH
    instance_id: str | None = None  # 若选用用户已发布的智能体实例，填其 id，执行时用该实例的配置
    decision_trace: dict[str, Any] | None = None  # 路由决策依据（候选、命中、拒绝原因）


class TaskPlan(BaseModel):
    """Agent-Main 生成的任务执行计划。"""

    plan_id: str = Field(default_factory=generate_task_id)
    user_message: str = ""
    intent: str = ""
    strategy: PlanStrategy = PlanStrategy.SINGLE
    steps: list[TaskStep] = []
    parallel_groups: list[list[int]] = []
    summary_instruction: str = ""
    error_code: str | None = None
