"""对话反馈路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from marsagent.config.feedback_store import feedback_store
from marsagent.utils.logger import get_logger

from ._deps import _require_current_user
from ._deps import _require_admin

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/feedback", tags=["feedback"])


class FeedbackRequest(BaseModel):
    session_id: str
    trace_id: str = ""
    message_index: int = -1
    rating: int  # 1 = 👍, -1 = 👎, 0 = 取消
    comment: str = ""


@router.post("")
async def submit_feedback(req: FeedbackRequest, request: Request):
    """提交对话反馈（👍/👎）。"""
    user = _require_current_user(request)
    if req.rating not in (1, -1, 0):
        raise HTTPException(status_code=400, detail="rating 只能是 1（好评）、-1（差评）或 0（取消）")
    record = feedback_store.save({
        "session_id": req.session_id,
        "trace_id": req.trace_id,
        "message_index": req.message_index,
        "rating": req.rating,
        "comment": req.comment,
        "username": user.get("username", ""),
    })
    return {"feedback": record}


@router.get("/session/{session_id}")
async def list_session_feedback(session_id: str, request: Request, limit: int = 100):
    """查询某个会话的所有反馈。"""
    _require_current_user(request)
    items = feedback_store.list_by_session(session_id, limit=limit)
    return {"session_id": session_id, "feedbacks": items}


@router.get("/stats")
async def feedback_stats(request: Request):
    """全局反馈统计。"""
    _require_current_user(request)
    return feedback_store.stats()


@router.get("")
async def list_feedback(request: Request, rating: int | None = None, limit: int = 100):
    """全局反馈列表（管理员）。可按 rating 过滤。"""
    _require_admin(request)
    if rating is not None and rating not in (-1, 0, 1):
        raise HTTPException(status_code=400, detail="rating 仅支持 -1/0/1")
    items = feedback_store.list_feedback(rating=rating, limit=limit)
    return {"feedbacks": items}


class FeedbackPatchRequest(BaseModel):
    doc_updated: bool | None = None


@router.patch("/{feedback_id}")
async def patch_feedback(feedback_id: str, req: FeedbackPatchRequest, request: Request):
    """更新反馈（如标记已更新文档）。管理员或当前用户可操作。"""
    _require_current_user(request)
    if req.doc_updated is None:
        return {"message": "ok"}
    ok = feedback_store.set_doc_updated(feedback_id, req.doc_updated)
    if not ok:
        raise HTTPException(status_code=404, detail="反馈不存在")
    return {"message": "ok"}
