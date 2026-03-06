"""通知工具：邮件、企业微信、钉钉、飞书推送。"""

from __future__ import annotations

from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

import httpx

from marsagent.config.settings import settings
from marsagent.utils.exceptions import NotificationError
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


async def send_email(
    to: list[str],
    subject: str,
    body: str,
    html: bool = False,
    attachments: list[str] | None = None,
) -> bool:
    """发送邮件。

    Args:
        to: 收件人列表。
        subject: 邮件主题。
        body: 邮件正文。
        html: 是否为 HTML 格式。
        attachments: 附件文件路径列表。
    """
    try:
        import aiosmtplib

        msg = MIMEMultipart()
        msg["From"] = settings.smtp.from_addr
        msg["To"] = ", ".join(to)
        msg["Subject"] = subject

        content_type = "html" if html else "plain"
        msg.attach(MIMEText(body, content_type, "utf-8"))

        # 添加附件
        if attachments:
            for file_path in attachments:
                path = Path(file_path)
                if path.exists():
                    with open(path, "rb") as f:
                        part = MIMEApplication(f.read(), Name=path.name)
                    part["Content-Disposition"] = f'attachment; filename="{path.name}"'
                    msg.attach(part)

        await aiosmtplib.send(
            msg,
            hostname=settings.smtp.host,
            port=settings.smtp.port,
            username=settings.smtp.user,
            password=settings.smtp.password,
            use_tls=True,
        )

        logger.info("email_sent", to=to, subject=subject)
        return True

    except Exception as e:
        logger.error("email_send_failed", error=str(e), to=to)
        raise NotificationError(f"邮件发送失败: {e}") from e


async def send_wecom(content: str, msg_type: str = "text") -> bool:
    """发送企业微信消息。"""
    url = settings.notification.wecom_webhook_url
    if not url:
        raise NotificationError("企业微信 Webhook URL 未配置")

    payload: dict[str, Any]
    if msg_type == "markdown":
        payload = {"msgtype": "markdown", "markdown": {"content": content}}
    else:
        payload = {"msgtype": "text", "text": {"content": content}}

    return await _send_webhook(url, payload, "wecom")


async def send_dingtalk(content: str, msg_type: str = "text") -> bool:
    """发送钉钉消息。"""
    url = settings.notification.dingtalk_webhook_url
    if not url:
        raise NotificationError("钉钉 Webhook URL 未配置")

    payload: dict[str, Any]
    if msg_type == "markdown":
        payload = {"msgtype": "markdown", "markdown": {"title": "MarsAgent 通知", "text": content}}
    else:
        payload = {"msgtype": "text", "text": {"content": content}}

    return await _send_webhook(url, payload, "dingtalk")


async def send_feishu(content: str, msg_type: str = "text") -> bool:
    """发送飞书消息。"""
    url = settings.notification.feishu_webhook_url
    if not url:
        raise NotificationError("飞书 Webhook URL 未配置")

    payload: dict[str, Any]
    if msg_type == "text":
        payload = {"msg_type": "text", "content": {"text": content}}
    else:
        payload = {"msg_type": "interactive", "card": {"header": {"title": {"content": "MarsAgent 通知"}}, "elements": [{"tag": "markdown", "content": content}]}}

    return await _send_webhook(url, payload, "feishu")


async def _send_webhook(url: str, payload: dict[str, Any], channel: str) -> bool:
    """发送 Webhook 请求。"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            logger.info("webhook_sent", channel=channel)
            return True
    except Exception as e:
        logger.error("webhook_failed", channel=channel, error=str(e))
        raise NotificationError(f"{channel} 通知发送失败: {e}") from e
