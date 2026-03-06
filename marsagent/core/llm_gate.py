"""LLM 门控逻辑。"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.config.llm_config import get_llm
from marsagent.i18n.prompts import GATE_SYSTEM_PROMPT
from marsagent.core.orchestrator_helpers import _extract_json_obj
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

async def _llm_first_gate_response(
    user_message: str,
    attachments: list[str],
    history_excerpt: str = "",
    context: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    llm = get_llm(temperature=0.1)
    last_exec_hint = ""
    last_exec = context.get("last_execution") if isinstance(context, dict) else None
    if isinstance(last_exec, dict) and last_exec:
        parts: list[str] = ["[上一轮执行摘要]"]
        if last_exec.get("agent_name"):
            parts.append(f"智能体: {last_exec['agent_name']}")
        if last_exec.get("success") is not None:
            parts.append(f"结果: {'成功' if bool(last_exec.get('success')) else '失败'}")
        schema = last_exec.get("data_schema") if isinstance(last_exec.get("data_schema"), dict) else {}
        if schema.get("columns"):
            parts.append(f"返回字段: {', '.join([str(x) for x in schema['columns'][:10]])}")
        if schema.get("row_count") is not None:
            parts.append(f"返回行数: {schema['row_count']}")
        last_exec_hint = " | ".join(parts)[:200]

    sys_prompt = (
        f"{GATE_SYSTEM_PROMPT}\n"
        "规则：\n"
        "1) 闲聊、问候、简单解释、主观建议、改写润色 -> need_agent=false，直接回复。\n"
        "2) 用户明确要求查数据/执行系统动作/检索知识库/调用技能 -> need_agent=true。\n"
        "3) 有附件时，若用户明确要求“提取文字/表格、OCR、图表分析、统计、可视化”等 -> need_agent=true。\n"
        "4) 若用户提到“这块数据/上面的结果/查出来的数据/上一条结果”等跟进语，且历史里有查询或图片内容 -> need_agent=true。\n"
        "5) 只有在附件意图确实不明确（如“你看懂不？”）且历史也无可复用结果时，才 need_agent=false 先澄清。\n"
        "6) 重要：如果上一轮有成功的 agent 执行结果，且用户当前消息含“分析/统计/图表/汇总/对比/趋势/详细/展开/继续”等词，"
        "必须设 need_agent=true（续问分析场景）。\n"
        "仅输出 JSON：{\"need_agent\":bool,\"response\":\"...\",\"reason\":\"...\"}"
    )
    human = (
        f"用户消息：{user_message}\n"
        f"附件数量：{len(attachments)}\n"
        f"附件列表：{attachments[:5]}\n"
        f"最近会话摘要：\n{history_excerpt[:1200]}\n"
        f"{last_exec_hint}"
    )

    if isinstance(last_exec, dict) and bool(last_exec.get("success")):
        followup_markers = ("分析", "统计", "图表", "汇总", "对比", "趋势", "详细", "展开", "继续")
        if any(m in (user_message or "") for m in followup_markers):
            return {"need_agent": True, "reason": "last_execution_followup_detected"}

    try:
        resp = await llm.ainvoke([SystemMessage(content=sys_prompt), HumanMessage(content=human)])
        content = getattr(resp, "content", "")
        parsed = _extract_json_obj(str(content))
        if not isinstance(parsed, dict):
            return None
        need_agent = bool(parsed.get("need_agent", True))
        response = str(parsed.get("response", "") or "").strip()
        reason = str(parsed.get("reason", "") or "").strip()
        if not need_agent and response:
            return {"need_agent": False, "response": response, "reason": reason}
        if need_agent:
            return {"need_agent": True, "reason": reason}
    except Exception as e:
        logger.warning("llm_first_gate_failed", error=str(e))
    return None
