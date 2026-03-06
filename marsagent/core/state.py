"""LangGraph 编排器的全局状态定义。"""

from __future__ import annotations

from typing import Annotated, Any

from langgraph.graph import add_messages
from typing_extensions import TypedDict

from marsagent.models.agent_models import AgentResult
from marsagent.models.agent_messages import AgentMessage
from marsagent.models.schemas import ChartData
from marsagent.models.task_models import TaskPlan


def merge_agent_results(old: dict[str, AgentResult], new: dict[str, AgentResult]) -> dict[str, AgentResult]:
    """合并智能体执行结果。"""
    merged = dict(old)
    merged.update(new)
    return merged


def merge_charts(old: list[ChartData], new: list[ChartData]) -> list[ChartData]:
    """合并图表数据。"""
    return old + new


def merge_typed_messages(old: dict[str, AgentMessage], new: dict[str, AgentMessage]) -> dict[str, AgentMessage]:
    merged = dict(old)
    merged.update(new)
    return merged


class OrchestratorState(TypedDict, total=False):
    """Agent-Main 编排器的全局状态。

    LangGraph 状态图中的所有节点共享此状态。
    """

    # 用户输入
    user_message: str
    session_id: str
    trace_id: str

    # 意图与规划
    intent: str
    task_plan: TaskPlan | None

    # 执行过程
    current_step: int
    agent_results: Annotated[dict[str, AgentResult], merge_agent_results]
    shared_memory: dict[str, Any]
    typed_messages: Annotated[dict[str, AgentMessage], merge_typed_messages]

    # 输出
    final_response: str
    final_source: str
    error_code: str | None
    charts: Annotated[list[ChartData], merge_charts]
    attachments: list[str]

    # 对话历史
    messages: Annotated[list, add_messages]

    # 控制
    retry_count: int
    replan_count: int
    max_replans: int
    force_execute: bool
    error: str | None

    # 智能体实例模式：指定只跑该类型并使用实例配置
    fixed_agent_type: str | None
    instance_config: dict[str, Any] | None
