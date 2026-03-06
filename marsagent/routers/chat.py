"""对话相关路由（HTTP + WebSocket）。"""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress
from datetime import datetime
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, field_validator

from marsagent.config.settings import settings
from marsagent.config.llm_config import llm_audit_context
from marsagent.config.trace_store import trace_store
from marsagent.core.auth import decode_access_token, get_user_from_payload
from marsagent.core.capability_contract import resolve_capability_contract
from marsagent.core.memory import memory_manager
from marsagent.core.orchestrator import run_orchestrator
from marsagent.models.schemas import WSMessage
from marsagent.utils.helpers import generate_session_id
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["chat"])

WS_HEARTBEAT_SEC = max(3.0, float(getattr(settings.ws, "heartbeat_sec", 6.0)))


def _extract_user_from_auth_header(auth_header: str) -> tuple[str, str]:
    raw = str(auth_header or "").strip()
    if not raw.startswith("Bearer "):
        return ("", "")
    payload = decode_access_token(raw[7:])
    try:
        user = get_user_from_payload(payload)
    except Exception:
        user = None
    if not user:
        return ("", "")
    user_id = str(user.get("id") or "")
    username = str(user.get("username") or user.get("display_name") or "")
    return (user_id, username)


# -- 请求/响应模型 --

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None
    trace_id: str = ""
    attachments: list[str] = []
    agent_instance_id: str | None = None
    mars_user_id: str = ""
    mars_user_login: str = ""

    @field_validator("message")
    @classmethod
    def validate_message(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("消息不能为空")
        if len(v) > 10000:
            raise ValueError("消息长度不能超过 10000 个字符")
        return v


class ChatResponse(BaseModel):
    session_id: str
    response: str
    trace_id: str = ""
    error_code: str | None = None
    replan_count: int = 0
    final_source: str = "none"
    charts: list[dict] = []
    attachments: list[str] = []
    intent: str = ""
    execution_steps: list[dict] = []
    agent_results: dict = {}
    actions: list[dict[str, Any]] = []
    route_explanation: dict[str, Any] | None = None  # 本次请求的路由依据（选路原因、绑定与过滤条件摘要）


def _build_trace_record(
    session_id: str,
    request_payload: dict[str, Any],
    result: dict[str, Any],
    channel: str,
) -> dict[str, Any]:
    """构建可回放的 trace 记录：完整请求（含规划结果）+ 关键响应摘要，与现有 Trace 打通。"""
    steps = result.get("execution_steps") or []
    response_preview = str(result.get("response") or "")[:200]
    record = {
        "trace_id": result.get("trace_id", ""),
        "session_id": session_id,
        "request": {
            "message": request_payload.get("message", ""),
            "attachments": request_payload.get("attachments", []),
            "agent_instance_id": request_payload.get("agent_instance_id"),
            "intent": result.get("intent", ""),
            "route_explanation": _extract_route_explanation(steps),
        },
        "result": result,
        "response_summary": {
            "step_count": len(steps),
            "error_code": result.get("error_code"),
            "response_preview": response_preview,
        },
        "channel": channel,
    }
    return record


def _extract_route_explanation(execution_steps: list[dict] | None) -> dict[str, Any] | None:
    """从执行步骤中提取本次请求的路由依据（第一个含路由信息的步骤）。用于前端「路由解释」面板。"""
    if not isinstance(execution_steps, list):
        return None
    for step in execution_steps:
        if not isinstance(step, dict):
            continue
        data = step.get("data") or {}
        out: dict[str, Any] = {}
        if data.get("llm_route_reason"):
            out["llm_route_reason"] = str(data["llm_route_reason"])
        if isinstance(data.get("route_explain"), dict):
            out["route_explain"] = data["route_explain"]
        if isinstance(data.get("decision_trace"), dict):
            out["decision_trace"] = data["decision_trace"]
        if out:
            out["step_title"] = step.get("title") or ""
            out["step_agent"] = step.get("agent") or ""
            return out
    return None


def _extract_ui_actions(agent_results: dict[str, Any] | None) -> list[dict[str, Any]]:
    """从 agent_results 聚合前端可执行动作（当前仅 open_url）。"""
    if not isinstance(agent_results, dict):
        return []
    actions: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for _, result in agent_results.items():
        if not isinstance(result, dict):
            continue
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        metadata = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
        source_actions: list[Any] = []
        if isinstance(data.get("actions"), list):
            source_actions.extend(data.get("actions") or [])
        if isinstance(metadata.get("actions"), list):
            source_actions.extend(metadata.get("actions") or [])

        for item in source_actions:
            if not isinstance(item, dict):
                continue
            action_type = str(item.get("type") or "").strip()
            url = str(item.get("url") or "").strip()
            if action_type != "open_url" or not url:
                continue
            if not (url.startswith("http://") or url.startswith("https://")):
                continue
            key = (action_type, url)
            if key in seen:
                continue
            seen.add(key)
            actions.append(
                {
                    "type": action_type,
                    "url": url,
                    "label": str(item.get("label") or item.get("title") or "打开链接"),
                    "title": str(item.get("title") or item.get("label") or "打开链接"),
                    "auto_open": bool(item.get("auto_open", False)),
                }
            )
    return actions


def _render_session_markdown(session_id: str, title: str, messages: list[dict[str, Any]]) -> str:
    role_map = {"user": "用户", "assistant": "助手", "system": "系统"}
    lines: list[str] = []
    lines.append(f"# {title or '会话导出'}")
    lines.append("")
    lines.append(f"- 会话 ID: `{session_id}`")
    lines.append(f"- 导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 消息数: {len(messages)}")
    lines.append("")
    for idx, msg in enumerate(messages, start=1):
        role_raw = str(msg.get("role") or "unknown").lower()
        role = role_map.get(role_raw, role_raw)
        lines.append(f"## {idx}. {role}")
        content = str(msg.get("content") or "").strip()
        if content:
            lines.append("")
            lines.append(content)
            lines.append("")
        else:
            lines.append("")
            lines.append("_（空内容）_")
            lines.append("")
        attachments = msg.get("attachments")
        if isinstance(attachments, list) and attachments:
            lines.append("附件:")
            for a in attachments:
                lines.append(f"- {a}")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


# -- HTTP 路由 --

@router.post("/api/v1/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, raw_request: Request):
    """发送消息并获取 Agent 分析回复。支持 agent_instance_id 指定智能体实例。"""
    session_id = request.session_id or generate_session_id()

    instance_agent_type = None
    instance_config = None
    instance_id = None
    if request.agent_instance_id:
        from marsagent.config.agent_instance_store import agent_instance_store
        rec = agent_instance_store.get(request.agent_instance_id)
        if not rec or not rec.get("enabled", True):
            raise HTTPException(status_code=404, detail="智能体实例不存在或已停用")
        instance_id = str(rec.get("id") or request.agent_instance_id)
        instance_agent_type = str(rec.get("agent_type") or "")
        try:
            contract = resolve_capability_contract(instance_agent_type, rec.get("config") or {}, strict=False)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        instance_config = dict(contract.config)
        instance_config["_effective_capabilities"] = contract.effective_capabilities
        if contract.dropped_bindings:
            logger.warning(
                "chat_instance_dropped_unsupported_bindings",
                agent_instance_id=instance_id,
                agent_type=instance_agent_type,
                dropped_bindings=contract.dropped_bindings,
            )

    try:
        auth_user_id, auth_username = _extract_user_from_auth_header(raw_request.headers.get("Authorization", ""))
        user_id = str(request.mars_user_id or auth_user_id or "").strip()
        username = str(request.mars_user_login or auth_username or "").strip()
        with llm_audit_context(
            user_id=user_id,
            username=username,
            session_id=session_id,
            trace_id=str(request.trace_id or ""),
            channel="http",
            agent_name="orchestrator",
        ):
            result = await run_orchestrator(
                request.message,
                session_id,
                trace_id=request.trace_id,
                attachments=request.attachments,
                instance_agent_type=instance_agent_type,
                instance_config=instance_config,
                user_identity={
                    "mars_user_id": user_id,
                    "mars_user_login": username,
                },
            )
        agent_results = result.get("agent_results", {})
        actions = _extract_ui_actions(agent_results)
        if instance_id:
            with suppress(Exception):
                from marsagent.config.agent_instance_store import agent_instance_store
                agent_instance_store.record_execution(instance_id)
        trace_store.save(
            _build_trace_record(
                session_id,
                {
                    "message": request.message,
                    "attachments": request.attachments,
                    "agent_instance_id": request.agent_instance_id,
                },
                result,
                "http",
            )
        )
        return ChatResponse(
            session_id=session_id,
            response=result.get("response", ""),
            trace_id=result.get("trace_id", ""),
            error_code=result.get("error_code"),
            replan_count=result.get("replan_count", 0),
            final_source=result.get("final_source", "none"),
            charts=result.get("charts", []),
            attachments=result.get("attachments", []),
            intent=result.get("intent", ""),
            execution_steps=result.get("execution_steps", []),
            agent_results=agent_results,
            actions=actions,
            route_explanation=_extract_route_explanation(result.get("execution_steps")),
        )
    except Exception as e:
        logger.exception("chat_error", error=str(e), session_id=session_id)
        raise HTTPException(status_code=500, detail=f"处理失败: {e}")


@router.get("/api/v1/chat/sessions")
async def list_sessions(
    limit: int = 50,
    keyword: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
):
    """获取会话列表；支持按关键词（标题）和时间范围筛选。"""
    sessions = await memory_manager.list_sessions(
        limit=limit,
        keyword=keyword,
        start_date=start_date,
        end_date=end_date,
    )
    return {"sessions": sessions}


@router.get("/api/v1/chat/{session_id}")
async def get_chat_history(session_id: str):
    """获取对话历史。"""
    messages = await memory_manager.get_messages(session_id)
    return {"session_id": session_id, "messages": messages}


@router.get("/api/v1/chat/{session_id}/export/markdown")
async def export_chat_markdown(session_id: str):
    """导出会话为 Markdown 文件。"""
    messages = await memory_manager.get_messages(session_id, limit=5000)
    if not messages:
        raise HTTPException(status_code=404, detail="会话不存在或无消息可导出")
    sessions = await memory_manager.list_sessions(limit=5000)
    title = ""
    for s in sessions:
        if str(s.get("session_id") or "") == session_id:
            title = str(s.get("title") or "")
            break
    markdown_text = _render_session_markdown(session_id, title, messages)
    safe_base = (title or session_id).replace("/", "_").replace("\\", "_")
    safe_name = f"{safe_base}.md"
    filename = safe_name if safe_name.endswith(".md") else f"{safe_name}.md"
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
    }
    return Response(content=markdown_text, media_type="text/markdown; charset=utf-8", headers=headers)


@router.put("/api/v1/chat/{session_id}/title")
async def update_session_title(session_id: str, title: str):
    """更新会话标题。"""
    await memory_manager.update_session_title(session_id, title)
    return {"message": "标题已更新"}


@router.delete("/api/v1/chat/{session_id}")
async def delete_chat(session_id: str):
    """删除对话。"""
    await memory_manager.clear_session(session_id)
    return {"message": "对话已删除"}


# -- 一键 Replay（按会话或 trace 回放，与 Trace 打通） --

@router.get("/api/v1/chat/{session_id}/replay")
async def list_session_replay(session_id: str, limit: int = 50):
    """按 session_id 列出可回放的 trace 列表，便于从 Trace 跳转或按会话排障。"""
    traces = trace_store.list(limit=max(1, min(limit, 200)), session_id=session_id)
    items = []
    for t in traces:
        tid = (t.get("trace_id") or "").strip()
        req = t.get("request") or {}
        summary = t.get("response_summary") or {}
        items.append({
            "trace_id": tid,
            "session_id": t.get("session_id", ""),
            "message_preview": str(req.get("message") or "")[:120],
            "intent": req.get("intent") or (t.get("result") or {}).get("intent", ""),
            "response_summary": summary,
            "replay_url": f"/api/v1/traces/{tid}/replay" if tid else None,
        })
    return {"session_id": session_id, "traces": items}


class SessionReplayRequest(BaseModel):
    """按会话一键回放：可选指定 trace_id，不指定则回放该会话最近一次 trace。"""
    trace_id: str | None = None


@router.post("/api/v1/chat/{session_id}/replay")
async def run_session_replay(session_id: str, body: SessionReplayRequest | None = None):
    """按 session 一键回放：指定 trace_id 则重放该 trace，否则重放该会话最近一次。返回与 GET /api/v1/traces/{trace_id}/replay?rerun=true 一致。"""
    trace_id = (body.trace_id if body else None) or ""
    if not trace_id:
        traces = trace_store.list(limit=1, session_id=session_id)
        if not traces:
            raise HTTPException(status_code=404, detail="该会话下无 trace，无法回放")
        trace_id = str(traces[0].get("trace_id") or "").strip()
        if not trace_id:
            raise HTTPException(status_code=404, detail="该会话下无有效 trace")
    record = trace_store.get(trace_id)
    if not record:
        raise HTTPException(status_code=404, detail="Trace 不存在")
    req = record.get("request") or {}
    msg = (req.get("message") or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="该 trace 缺少原始请求，无法重放")
    replay_result = await run_orchestrator(
        msg,
        session_id=f"{record.get('session_id') or session_id}__replay",
        attachments=req.get("attachments") or [],
    )
    old_result = record.get("result") or {}
    old_steps = old_result.get("execution_steps") or []
    new_steps = replay_result.get("execution_steps") or []
    compare = {
        "old_trace_id": record.get("trace_id"),
        "new_trace_id": replay_result.get("trace_id"),
        "old_error_code": old_result.get("error_code"),
        "new_error_code": replay_result.get("error_code"),
        "same_error_code": old_result.get("error_code") == replay_result.get("error_code"),
        "same_intent": old_result.get("intent") == replay_result.get("intent"),
        "old_response_preview": str(old_result.get("response") or "")[:180],
        "new_response_preview": str(replay_result.get("response") or "")[:180],
        "old_step_count": len(old_steps),
        "new_step_count": len(new_steps),
        "old_failed_steps": sum(1 for s in old_steps if isinstance(s, dict) and s.get("status") in ("error", "failed")),
        "new_failed_steps": sum(1 for s in new_steps if isinstance(s, dict) and s.get("status") in ("error", "failed")),
    }
    return {"trace": record, "replay": replay_result, "compare": compare}


# -- WebSocket 流式对话 --

@router.websocket("/ws/v1/chat/{session_id}")
async def ws_chat(websocket: WebSocket, session_id: str):
    """WebSocket 流式对话接口，实时推送执行步骤。"""
    await websocket.accept()
    logger.info("ws_connected", session_id=session_id)

    async def safe_send(payload: dict) -> bool:
        try:
            await websocket.send_json(payload)
            return True
        except Exception:
            return False

    async def run_with_ws_heartbeat(coro):
        task = asyncio.create_task(coro)
        try:
            while True:
                try:
                    return await asyncio.wait_for(asyncio.shield(task), timeout=WS_HEARTBEAT_SEC)
                except asyncio.TimeoutError:
                    ok = await safe_send(
                        WSMessage(type="heartbeat", status="running", content="processing").model_dump(mode="json")
                    )
                    if not ok:
                        task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task
                        raise WebSocketDisconnect()
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    try:
        auth_user_id, auth_username = _extract_user_from_auth_header(websocket.headers.get("authorization", ""))
        while True:
            try:
                data = await websocket.receive_text()
            except WebSocketDisconnect:
                logger.info("ws_disconnected", session_id=session_id)
                break
            msg = json.loads(data)
            user_message = msg.get("message", "")
            attachments = msg.get("attachments") if isinstance(msg.get("attachments"), list) else []
            agent_instance_id = (msg.get("agent_instance_id") or "").strip()
            req_trace_id = str(msg.get("trace_id") or "").strip()
            mars_user_id = str(msg.get("mars_user_id") or "").strip()
            mars_user_login = str(msg.get("mars_user_login") or "").strip()

            if not user_message:
                continue

            instance_agent_type = None
            instance_config = None
            if agent_instance_id:
                from marsagent.config.agent_instance_store import agent_instance_store
                rec = agent_instance_store.get(agent_instance_id)
                if not rec or not rec.get("enabled", True):
                    ok = await safe_send(
                        WSMessage(
                            type="error",
                            status="error",
                            error_code="INSTANCE_NOT_FOUND",
                            content="智能体实例不存在或已停用",
                        ).model_dump(mode="json")
                    )
                    if not ok:
                        logger.info("ws_send_skipped_closed", session_id=session_id, ws_event="instance_not_found")
                        break
                    continue
                instance_agent_type = rec.get("agent_type")
                instance_config = rec.get("config") or {}

            async def on_step(step: dict):
                try:
                    ok = await safe_send(
                        WSMessage(
                            type="execution_step",
                            agent=step.get("agent", ""),
                            trace_id=step.get("trace_id"),
                            step_id=step.get("id"),
                            status=step.get("status"),
                            error_code=(step.get("data") or {}).get("error_code"),
                            content=step.get("title", ""),
                            data=step,
                        ).model_dump(mode="json")
                    )
                    if not ok:
                        raise WebSocketDisconnect()
                except Exception:
                    raise

            try:
                effective_user_id = mars_user_id or auth_user_id
                effective_username = mars_user_login or auth_username
                with llm_audit_context(
                    user_id=effective_user_id,
                    username=effective_username,
                    session_id=session_id,
                    trace_id=req_trace_id,
                    channel="ws",
                    agent_name="orchestrator",
                ):
                    result = await run_with_ws_heartbeat(
                        run_orchestrator(
                            user_message,
                            session_id,
                            trace_id=req_trace_id,
                            attachments=attachments,
                            step_callback=on_step,
                            instance_agent_type=instance_agent_type,
                            instance_config=instance_config,
                            user_identity={"mars_user_id": effective_user_id, "mars_user_login": effective_username},
                        )
                    )
                trace_store.save(
                    _build_trace_record(
                        session_id,
                        {
                            "message": user_message,
                            "attachments": attachments,
                            "agent_instance_id": agent_instance_id or None,
                        },
                        result,
                        "ws",
                    )
                )
                if agent_instance_id:
                    with suppress(Exception):
                        from marsagent.config.agent_instance_store import agent_instance_store
                        agent_instance_store.record_execution(agent_instance_id)

                ok = await safe_send(
                    WSMessage(
                        type="final",
                        trace_id=result.get("trace_id"),
                        status="done",
                        error_code=result.get("error_code"),
                        content=result.get("response", ""),
                        data={
                            "charts": result.get("charts", []),
                            "execution_steps": result.get("execution_steps", []),
                            "replan_count": result.get("replan_count", 0),
                            "final_source": result.get("final_source", "none"),
                            "agent_results": result.get("agent_results", {}),
                            "actions": _extract_ui_actions(result.get("agent_results", {})),
                            "route_explanation": _extract_route_explanation(result.get("execution_steps")),
                        },
                    ).model_dump(mode="json")
                )
                if not ok:
                    logger.info("ws_send_skipped_closed", session_id=session_id, ws_event="final")
                    break
            except WebSocketDisconnect:
                logger.info("ws_disconnected_during_stream", session_id=session_id)
                break
            except Exception as e:
                ok = await safe_send(
                    WSMessage(type="error", status="error", error_code="WS_RUNTIME_ERROR", content=str(e)).model_dump(mode="json")
                )
                if not ok:
                    logger.info("ws_send_skipped_closed", session_id=session_id, ws_event="error")
                    break

    except WebSocketDisconnect:
        logger.info("ws_disconnected", session_id=session_id)
