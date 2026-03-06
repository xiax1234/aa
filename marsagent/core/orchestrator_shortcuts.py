"""run_orchestrator 的快捷路径：能力问答、实例模式等不走 LangGraph 的场景。"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Awaitable, Callable

from marsagent.core.memory import memory_manager
from marsagent.core.orchestrator_helpers import _inject_skill_context
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger
from marsagent.core.orchestrator_helpers import ERROR_AGENT_NOT_FOUND, ERROR_AGENT_TIMEOUT

logger = get_logger(__name__)

# 连接/网络类错误关键词，用于给出「检查 LLM 配置与网络」的提示
_CONNECTION_ERROR_KEYS = (
    "connection error",
    "connection refused",
    "connection reset",
    "name or service not known",
    "network unreachable",
    "无法连接",
)


def _failure_suggestion(error: str | None) -> str:
    """根据错误内容返回对用户的建议文案。"""
    if not (error or "").strip():
        return "建议：检查该智能体是否已绑定必要能力（数据源/知识库/系统等），或补充缺失参数后重试。"
    err_lower = error.strip().lower()
    if any(k in err_lower for k in _CONNECTION_ERROR_KEYS):
        return "建议：无法连接至 LLM 服务。请检查网络、后端配置（MARS_LLM_BASE_URL、MARS_LLM_API_KEY）或模型管理中的 API 地址与密钥，确认服务可访问后重试。"
    return "建议：检查该智能体是否已绑定必要能力（数据源/知识库/系统等），或补充缺失参数后重试。"


def _is_capability_question(text: str) -> bool:
    """识别“能力/功能/支持范围说明类问题”。"""
    raw = (text or "").strip()
    if not raw:
        return False

    t = raw.lower()

    keywords = (
        "你能做什么",
        "你能干什么",
        "你可以做什么",
        "你可以干什么",
        "你可以做哪些",
        "你能做哪些",
        "你的能力",
        "能力清单",
        "能力列表",
        "功能列表",
        "有哪些功能",
        "支持哪些",
        "支持什么",
        "支持的",
        "说明你",
        "请说明",
        "请介绍",
        "自我介绍",
        "帮我介绍",
        "/help",
        "help",
    )
    if any(k in t for k in keywords):
        return True

    patterns = (
        r"^(请|麻烦|帮我)?(说明|介绍|列出|讲讲|告诉我|说一下).*(支持|能力|功能|方式|渠道|接口|工具|文件|流程)",
        r"(支持|有哪些|有什么|能做|可以做|能干|可以干).*(能力|功能|方式|渠道|接口|工具|文件类型|处理流程|流程)",
        r"(你|本智能体|这个智能体).*(能|可以|支持).*(做什么|干什么|哪些|什么)",
    )
    if any(re.search(p, t) for p in patterns):
        return True

    if len(t) <= 120:
        has_domain = any(x in t for x in ("能力", "功能", "支持", "方式", "渠道", "接口", "工具", "文件", "流程"))
        has_question = any(x in t for x in ("哪些", "什么", "吗", "？", "?", "列表", "清单"))
        if has_domain and has_question:
            return True

    return False


def _pick_agent_for_capability_question(text: str) -> str | None:
    """从用户问句里识别更偏向哪个 agent 的「能力说明」请求。"""
    t = (text or "").lower()
    mapping: list[tuple[str, str]] = [
        ("低代码", "lowcode_builder_agent"),
        ("crm", "lowcode_builder_agent"),
        ("客户管理", "lowcode_builder_agent"),
        ("文生图", "image_gen_agent"),
        ("画图", "image_gen_agent"),
        ("生成图片", "image_gen_agent"),
        ("海报", "image_gen_agent"),
        ("插画", "image_gen_agent"),
        ("文生视频", "video_gen_agent"),
        ("生成视频", "video_gen_agent"),
        ("视频生成", "video_gen_agent"),
        ("短视频", "video_gen_agent"),
        ("apaas", "apaas_agent"),
        ("mcp", "mcp_agent"),
        ("api", "api_agent"),
        ("通知", "notification_agent"),
        ("邮件", "notification_agent"),
        ("企业微信", "notification_agent"),
        ("钉钉", "notification_agent"),
        ("飞书", "notification_agent"),
        ("浏览器", "browser_agent"),
        ("老系统", "browser_agent"),
        ("文件", "file_agent"),
        ("excel", "file_agent"),
        ("csv", "file_agent"),
        ("pdf", "file_agent"),
        ("word", "file_agent"),
        ("ppt", "file_agent"),
        ("知识库", "rag_agent"),
        ("rag", "rag_agent"),
        ("报告", "report_agent"),
        ("报表", "report_agent"),
        ("清洗", "data_clean_agent"),
        ("数据清洗", "data_clean_agent"),
        ("数据库", "db_agent"),
        ("sql", "db_agent"),
        ("沙箱", "sandbox_agent"),
        ("python", "sandbox_agent"),
    ]
    for k, agent_type in mapping:
        if k in t:
            return agent_type
    return None


async def handle_capability_question(
    *,
    user_message: str,
    trace_id: str,
    attachments: list[str],
    instance_agent_type: str | None,
    tracer: Any,
    dump_agent_results: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any] | None:
    """处理全局能力问答快捷路径。"""
    if instance_agent_type or not _is_capability_question(user_message):
        return None

    step_id = await tracer.add_step("capabilities", "返回能力清单", status="running")
    try:
        agent_type = _pick_agent_for_capability_question(user_message)
        if agent_type and agent_registry.get(agent_type):
            agent = agent_registry.get(agent_type)
            assert agent is not None
            caps_text = agent.get_capabilities_text()
            tracer.update_step(step_id, status="done", detail=f"{agent_type}")
            return {
                "response": caps_text,
                "trace_id": trace_id,
                "error_code": None,
                "replan_count": 0,
                "final_source": "primary",
                "charts": [],
                "attachments": attachments,
                "intent": f"能力说明（{agent_type}）",
                "execution_steps": tracer.to_list(),
                "agent_results": dump_agent_results({
                    "step0": AgentResult(
                        success=True,
                        agent_name=agent_type,
                        summary=caps_text,
                        data={"capabilities": [c.model_dump() for c in agent.get_capabilities()]},
                    )
                }),
            }

        response_text = agent_registry.get_capabilities_summary()
        tracer.update_step(step_id, status="done", detail="all")
        return {
            "response": response_text,
            "trace_id": trace_id,
            "error_code": None,
            "replan_count": 0,
            "final_source": "primary",
            "charts": [],
            "attachments": attachments,
            "intent": "能力说明（全局）",
            "execution_steps": tracer.to_list(),
            "agent_results": dump_agent_results({
                "step0": AgentResult(
                    success=True,
                    agent_name="agent_registry",
                    summary="返回全局能力清单",
                    data={"agents": agent_registry.list_names()},
                )
            }),
        }
    except Exception as e:  # noqa: BLE001
        tracer.update_step(step_id, status="error", detail=str(e)[:200])
        return {
            "response": "当前无法生成能力清单，请稍后重试。",
            "trace_id": trace_id,
            "error_code": "CAPABILITIES_FAILED",
            "replan_count": 0,
            "final_source": "none",
            "charts": [],
            "attachments": attachments,
            "intent": "能力说明",
            "execution_steps": tracer.to_list(),
            "agent_results": {},
        }


async def _detect_pending_clarification(session_id: str) -> dict[str, Any] | None:
    """检查上一轮 assistant 消息是否包含 clarification_required 标记。

    如果是，返回 {"original_query": "...", "clarification_data": {...}}，
    表示当前用户消息是对上一轮确认问题的回复，而非全新查询。
    """
    if not session_id:
        return None
    try:
        messages = await memory_manager.get_messages(session_id, limit=4)
    except Exception:
        return None
    if not messages or len(messages) < 2:
        return None

    # 从最近的消息中寻找：最后一条 assistant 消息是否有 clarification_required
    last_assistant = None
    original_user_query = ""
    for msg in reversed(messages):
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "").strip()
        if role == "assistant" and last_assistant is None:
            last_assistant = msg
        elif role == "user" and last_assistant is not None:
            # 这是 clarification 之前的用户原始查询
            original_user_query = str(msg.get("content") or "").strip()
            break

    if not last_assistant:
        return None

    metadata = last_assistant.get("metadata") if isinstance(last_assistant, dict) else None
    if not isinstance(metadata, dict):
        return None

    # 检查 metadata 中的 clarification_required 标记
    clarification = False
    # 1) 直接在 metadata 中
    if metadata.get("clarification_required"):
        clarification = True
    # 2) 在 agent_results 的 data 中
    agent_results = metadata.get("agent_results")
    if isinstance(agent_results, dict):
        for _, ar in agent_results.items():
            if isinstance(ar, dict):
                ar_data = ar.get("data")
                if isinstance(ar_data, dict) and ar_data.get("clarification_required"):
                    clarification = True
                    break
    # 3) 检查 assistant 消息内容本身是否是菜单确认模式
    content = str(last_assistant.get("content") or "").strip()
    if not clarification and ("请回复以下菜单名之一" in content or "确认本次查询要用哪个菜单" in content):
        clarification = True

    if not clarification:
        return None

    return {
        "original_query": original_user_query,
        "clarification_data": metadata.get("agent_results") or {},
    }


async def handle_instance_mode(
    *,
    user_message: str,
    session_id: str,
    trace_id: str,
    attachments: list[str],
    instance_agent_type: str | None,
    instance_config: dict[str, Any],
    previous_data: dict[str, Any],
    tracer: Any,
    normalize_charts: Callable[[list[Any] | None], list[dict]],
    dump_agent_results: Callable[[dict[str, Any]], dict[str, Any]],
    safe_add_message: Callable[..., Awaitable[None]],
    safe_shared_put: Callable[..., Awaitable[None]],
) -> dict[str, Any] | None:
    """处理智能体实例模式快捷路径。"""
    if not instance_agent_type:
        return None

    await tracer.add_step("intent", "智能体实例模式", detail=f"固定智能体类型: {instance_agent_type}", status="done")
    if session_id:
        await safe_add_message(
            session_id,
            "user",
            user_message,
            trace_id=trace_id,
            attachments=attachments,
            intent=f"智能体实例（{instance_agent_type}）",
        )
    agent = agent_registry.get(instance_agent_type)
    if agent is None:
        await tracer.add_step("execute", "执行失败", detail="未找到智能体", status="error", agent=instance_agent_type)
        return {
            "response": f"智能体 {instance_agent_type} 不存在或未注册",
            "trace_id": trace_id,
            "error_code": ERROR_AGENT_NOT_FOUND,
            "replan_count": 0,
            "final_source": "none",
            "charts": [],
            "attachments": attachments,
            "intent": f"智能体实例（{instance_agent_type}）",
            "execution_steps": tracer.to_list(),
            "agent_results": {},
        }

    configured_skills: list[str] = []
    for s in (instance_config.get("skills") or []):
        if isinstance(s, dict):
            n = str(s.get("name") or "").strip()
            if n:
                configured_skills.append(n)
        elif isinstance(s, str) and s.strip():
            configured_skills.append(s.strip())
    step_id = await tracer.add_step(
        "execute",
        f"{instance_agent_type} 执行",
        status="running",
        agent=instance_agent_type,
        data={"used_skills": configured_skills} if configured_skills else {},
    )
    try:
        if _is_capability_question(user_message):
            caps_text = agent.get_capabilities_text()
            tracer.update_step(step_id, status="done", detail="返回能力清单")
            return {
                "response": caps_text,
                "trace_id": trace_id,
                "error_code": None,
                "replan_count": 0,
                "final_source": "primary",
                "charts": [],
                "attachments": attachments,
                "intent": f"智能体实例（{instance_agent_type}）",
                "execution_steps": tracer.to_list(),
                "agent_results": dump_agent_results({
                    "step0": AgentResult(
                        success=True,
                        agent_name=instance_agent_type,
                        summary=caps_text,
                        data={"capabilities": [c.model_dump() for c in agent.get_capabilities()]},
                    ),
                }),
            }

        # 检查上一轮是否是菜单确认请求，若是则将原始查询注入 context
        clarification_ctx: dict[str, Any] | None = None
        if session_id:
            clarification_ctx = await _detect_pending_clarification(session_id)
            if clarification_ctx:
                logger.info(
                    "instance_mode_clarification_detected",
                    session_id=session_id,
                    original_query=str(clarification_ctx.get("original_query") or "")[:100],
                    confirmation_reply=user_message[:60],
                )

        task_context: dict[str, Any] = {}
        if previous_data:
            task_context["previous_query_data"] = previous_data
        if clarification_ctx:
            task_context["pending_clarification"] = True
            task_context["original_query"] = clarification_ctx.get("original_query") or ""

        task = AgentTask(
            task_type=instance_agent_type,
            instruction=_inject_skill_context(
                user_message,
                instance_config or {},
                session_id=session_id,
            )[0],
            parameters={
                "instance_config": instance_config or {},
                "attachments": attachments,
                "_user_message": user_message,
                "_session_id": session_id,
                "_trace_id": trace_id,
                "_hop_count": 0,
            },
            context=task_context,
            trace_id=trace_id,
            timeout=120,
        )
        result: AgentResult = await asyncio.wait_for(agent.execute(task), timeout=task.timeout)
        tracer.update_step(
            step_id,
            status="done" if result.success else "error",
            detail=result.error or "",
            data={"used_skills": configured_skills} if configured_skills else {},
        )

        final_source = "primary" if result.success else "none"
        response_text = result.summary or (result.error or "执行完成")
        if not result.success:
            response_text = (result.error or "执行失败") + "\n\n" + _failure_suggestion(result.error)

        if session_id:
            await safe_add_message(
                session_id,
                "assistant",
                response_text,
                trace_id=trace_id,
                final_source=final_source,
                error_code=None if result.success else "INSTANCE_AGENT_FAILED",
                replan_count=0,
                charts=normalize_charts(result.charts),
                execution_steps=tracer.to_list(),
                intent=f"智能体实例（{instance_agent_type}）",
            )
            if result.success and result.data:
                cache_data = {
                    "step0": {
                        "agent_name": result.agent_name,
                        "summary": result.summary or "",
                        "data": result.data,
                        "metadata": result.metadata,
                    }
                }
                await safe_shared_put(session_id, "last_query_result", cache_data, ttl=1800)
                logger.info("orchestrator_cached_query_result", session_id=session_id, keys=list(cache_data.keys()))

        return {
            "response": response_text,
            "trace_id": trace_id,
            "error_code": None if result.success else "INSTANCE_AGENT_FAILED",
            "replan_count": 0,
            "final_source": final_source,
            "charts": normalize_charts(result.charts),
            "attachments": attachments,
            "intent": f"智能体实例（{instance_agent_type}）",
            "execution_steps": tracer.to_list(),
            "agent_results": dump_agent_results({"step0": result}),
        }
    except asyncio.TimeoutError:
        tracer.update_step(step_id, status="error", detail="timeout")
        return {
            "response": "智能体执行超时，请缩小问题范围后重试。",
            "trace_id": trace_id,
            "error_code": ERROR_AGENT_TIMEOUT,
            "replan_count": 0,
            "final_source": "none",
            "charts": [],
            "attachments": attachments,
            "intent": f"智能体实例（{instance_agent_type}）",
            "execution_steps": tracer.to_list(),
            "agent_results": {},
        }
