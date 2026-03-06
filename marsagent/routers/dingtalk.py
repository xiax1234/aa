"""钉钉机器人双向对话回调路由。"""

from __future__ import annotations

import asyncio
import hashlib
import base64
import hmac
import json
import time
from typing import Any

import httpx
from fastapi import APIRouter, Request, Response

from marsagent.config.settings import settings
from marsagent.core.orchestrator import run_orchestrator
from marsagent.utils.helpers import generate_session_id
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["dingtalk"])

# 钉钉 access_token 缓存
_token_cache: dict[str, Any] = {"token": "", "expires_at": 0}


async def _get_access_token() -> str:
    """获取钉钉 access_token（带缓存）。"""
    now = time.time()
    if _token_cache["token"] and _token_cache["expires_at"] > now + 60:
        return _token_cache["token"]

    app_key = settings.dingtalk.app_key
    app_secret = settings.dingtalk.app_secret
    if not app_key or not app_secret:
        raise RuntimeError("钉钉 AppKey/AppSecret 未配置")

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://oapi.dingtalk.com/gettoken",
            params={"appkey": app_key, "appsecret": app_secret},
        )
        data = resp.json()

    if data.get("errcode") != 0:
        raise RuntimeError(f"获取钉钉 token 失败: {data.get('errmsg', data)}")

    token = data["access_token"]
    _token_cache["token"] = token
    _token_cache["expires_at"] = now + data.get("expires_in", 7200)
    logger.info("dingtalk_token_refreshed", expires_in=data.get("expires_in"))
    return token


def _verify_signature(timestamp: str, sign: str) -> bool:
    """验证钉钉回调签名。"""
    app_secret = settings.dingtalk.app_secret
    if not app_secret:
        return False
    string_to_sign = f"{timestamp}\n{app_secret}"
    hmac_code = hmac.new(
        app_secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    expected = base64.b64encode(hmac_code).decode("utf-8")
    return sign == expected


async def _reply_to_dingtalk(
    webhook_url: str,
    content: str,
    msg_type: str = "text",
) -> None:
    """通过钉钉 webhook 回复消息。"""
    if msg_type == "markdown":
        payload = {
            "msgtype": "markdown",
            "markdown": {"title": "MarsAgent", "text": content},
        }
    else:
        payload = {
            "msgtype": "text",
            "text": {"content": content},
        }

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(webhook_url, json=payload)
        result = resp.json()
        if result.get("errcode") != 0:
            logger.warning("dingtalk_reply_failed", error=result)


async def _send_by_openapi(
    access_token: str,
    open_conversation_id: str,
    content: str,
    robot_code: str,
) -> None:
    """通过钉钉 OpenAPI 发送消息到群会话。"""
    url = "https://api.dingtalk.com/v1.0/robot/groupMessages/send"
    headers = {"x-acs-dingtalk-access-token": access_token}
    payload = {
        "msgParam": json.dumps({"content": content}, ensure_ascii=False),
        "msgKey": "sampleText",
        "openConversationId": open_conversation_id,
        "robotCode": robot_code,
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            logger.warning("dingtalk_openapi_send_failed", status=resp.status_code, body=resp.text[:300])


async def _send_private_message(
    access_token: str,
    staff_id: str,
    content: str,
    robot_code: str,
) -> None:
    """通过钉钉 OpenAPI 发送单聊消息。"""
    url = "https://api.dingtalk.com/v1.0/robot/oToMessages/batchSend"
    headers = {"x-acs-dingtalk-access-token": access_token}
    payload = {
        "msgParam": json.dumps({"content": content}, ensure_ascii=False),
        "msgKey": "sampleText",
        "robotCode": robot_code,
        "userIds": [staff_id],
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            logger.warning("dingtalk_private_send_failed", status=resp.status_code, body=resp.text[:300])


async def _handle_message(body: dict[str, Any]) -> None:
    """处理钉钉消息并回复。"""
    # 提取消息内容
    msg_type = body.get("msgtype", "")
    text_content = ""
    if msg_type == "text":
        text_content = (body.get("text", {}).get("content") or "").strip()
    else:
        text_content = body.get("text", {}).get("content", "") or str(body.get("content", ""))
        text_content = text_content.strip()

    if not text_content:
        return

    sender_id = body.get("senderStaffId") or body.get("senderId") or "dingtalk_user"
    conversation_id = body.get("conversationId") or ""
    conversation_type = body.get("conversationType", "")  # "1"=单聊, "2"=群聊
    session_webhook = body.get("sessionWebhook") or ""
    robot_code = settings.dingtalk.app_key

    # 用 sender_id 作为 session 标识，保持对话上下文
    session_id = f"dingtalk_{sender_id}"

    logger.info(
        "dingtalk_message_received",
        sender=sender_id,
        conversation_type=conversation_type,
        text=text_content[:100],
    )

    try:
        # 调用 MarsAgent 编排器
        result = await run_orchestrator(
            text_content,
            session_id,
            attachments=[],
            instance_agent_type=None,
            instance_config=None,
        )
        response_text = result.get("response", "")
        if not response_text:
            response_text = "抱歉，我暂时无法处理这个请求。"
    except Exception as e:
        logger.exception("dingtalk_orchestrator_error", error=str(e))
        response_text = f"处理出错了：{str(e)[:200]}"

    # 回复消息
    try:
        if session_webhook:
            # 优先用 sessionWebhook 回复（最简单可靠）
            await _reply_to_dingtalk(session_webhook, response_text)
        else:
            # 用 OpenAPI 回复
            access_token = await _get_access_token()
            if conversation_type == "1":
                # 单聊
                await _send_private_message(access_token, sender_id, response_text, robot_code)
            elif conversation_type == "2" and conversation_id:
                # 群聊
                await _send_by_openapi(access_token, conversation_id, response_text, robot_code)
            else:
                logger.warning("dingtalk_no_reply_channel", conversation_type=conversation_type)
    except Exception as e:
        logger.exception("dingtalk_reply_error", error=str(e))


@router.post("/api/v1/dingtalk/callback")
async def dingtalk_callback(request: Request):
    """钉钉机器人消息回调接口。

    钉钉开放平台配置：
    - 消息接收地址填: https://<你的域名>/api/v1/dingtalk/callback
    """
    try:
        body = await request.json()
    except Exception:
        return Response(status_code=400, content="invalid json")

    logger.debug("dingtalk_callback_raw", body=str(body)[:500])

    # 签名验证（可选，钉钉新版 Stream 模式不需要）
    timestamp = request.headers.get("timestamp", "")
    sign = request.headers.get("sign", "")
    if timestamp and sign:
        if not _verify_signature(timestamp, sign):
            logger.warning("dingtalk_signature_invalid")
            return Response(status_code=403, content="signature invalid")

    # 异步处理消息，立即返回 200（钉钉要求 3 秒内响应）
    asyncio.create_task(_handle_message(body))

    return {"success": True}


@router.get("/api/v1/dingtalk/status")
async def dingtalk_status():
    """检查钉钉集成状态。"""
    configured = bool(settings.dingtalk.app_key and settings.dingtalk.app_secret)
    token_ok = False
    if configured:
        try:
            await _get_access_token()
            token_ok = True
        except Exception as e:
            logger.warning("dingtalk_status_token_failed", error=str(e))

    return {
        "configured": configured,
        "token_ok": token_ok,
        "app_key": settings.dingtalk.app_key[:6] + "***" if settings.dingtalk.app_key else "",
    }
