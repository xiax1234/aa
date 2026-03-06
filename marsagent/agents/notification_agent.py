"""通知告警智能体：定时任务、邮件/企微/钉钉/飞书推送。"""

from __future__ import annotations

from typing import Any

from marsagent.agents.base import BaseAgent
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.notification_tools import (
    send_dingtalk,
    send_email,
    send_feishu,
    send_wecom,
)
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


@agent_registry.register
class NotificationAgent(BaseAgent):
    """通知告警智能体。

    能力：
    - 邮件发送（支持附件）
    - 企业微信/钉钉/飞书推送
    - 多渠道同时发送
    """

    name = "notification_agent"
    description = "通知告警智能体：发送邮件、企业微信、钉钉、飞书等多渠道通知"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="通知推送",
                description="发送分析结果或报告通知到指定渠道（邮件、企业微信、钉钉、飞书）",
                input_types=["text", "file"],
                output_types=["notification"],
                keywords=["通知", "发送", "邮件", "企业微信", "钉钉", "飞书", "推送", "告知", "发给"],
                priority=3,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证通知工具模块可用。"""
        try:
            from marsagent.tools.notification_tools import send_email  # noqa: F401
            return True
        except ImportError:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行通知发送任务。"""
        params = task.parameters
        instruction = task.instruction

        channel = params.get("channel", "email")
        recipients = params.get("recipients", params.get("to", []))
        subject = params.get("subject", "MarsAgent 分析通知")
        content = params.get("content", "")
        attachments = params.get("attachments", [])

        # 从上下文中获取内容
        if not content and task.context:
            parts = []
            for key, value in task.context.items():
                if isinstance(value, dict) and value.get("summary"):
                    parts.append(value["summary"])
                elif isinstance(value, str):
                    parts.append(value)
            content = "\n\n".join(parts) if parts else instruction

        if not content:
            content = instruction

        results: dict[str, Any] = {}
        errors: list[str] = []

        # 支持多渠道
        channels = [channel] if isinstance(channel, str) else channel

        for ch in channels:
            try:
                if ch == "email":
                    if not recipients:
                        errors.append("邮件发送需要指定收件人 (recipients)")
                        continue
                    to_list = recipients if isinstance(recipients, list) else [recipients]
                    await send_email(to_list, subject, content, attachments=attachments)
                    results["email"] = f"已发送到 {', '.join(to_list)}"

                elif ch == "wecom":
                    await send_wecom(content)
                    results["wecom"] = "已发送"

                elif ch == "dingtalk":
                    await send_dingtalk(content)
                    results["dingtalk"] = "已发送"

                elif ch == "feishu":
                    await send_feishu(content)
                    results["feishu"] = "已发送"

                else:
                    errors.append(f"不支持的通知渠道: {ch}")

            except Exception as e:
                errors.append(f"{ch} 发送失败: {e}")

        success = len(results) > 0
        summary_parts = [f"{k}: {v}" for k, v in results.items()]
        if errors:
            summary_parts.extend([f"失败: {e}" for e in errors])

        return AgentResult(
            success=success,
            data=results,
            summary="; ".join(summary_parts),
            error="; ".join(errors) if errors and not success else None,
            metadata={"channels": channels},
        )
