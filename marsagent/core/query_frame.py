"""轻量 QueryFrame：用最少规则实现高置信路由 + 单次关键澄清。"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel


class QueryFrame(BaseModel):
    intent: str = "general_query"
    source: str = "unknown"  # db | apaas | excel | rag | browser | lowcode | unknown
    confidence: float = 0.0  # 0~1
    candidate_sources: list[str] = []
    followup_analysis: bool = False
    datasource_hint: str = ""
    table_hint: str = ""
    menu_hint: str = ""
    needs_clarification: bool = False
    clarification_question: str = ""
    rationale: str = ""


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text for w in words)


def _extract_table_hint(text: str) -> str:
    patterns = [
        r"表[:：\s]*([A-Za-z0-9_]+)",
        r"([A-Za-z0-9_]+)\s*表",
    ]
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def _extract_datasource_hint(text: str) -> str:
    patterns = [
        r"使用([A-Za-z0-9_\-\u4e00-\u9fa5]+)数据源",
        r"数据源[:：\s]*([A-Za-z0-9_\-\u4e00-\u9fa5]+)",
    ]
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def _extract_menu_hint(text: str) -> str:
    terms = re.findall(r"([\u4e00-\u9fa5A-Za-z0-9]{2,20}?(?:管理|明细|报表|待办))", text)
    return terms[0] if terms else ""


def _is_followup_analysis_request(user_message: str) -> bool:
    text = (user_message or "").strip().replace(" ", "")
    refs = ("这", "这些", "上面", "上述", "刚才", "上一条", "前面")
    actions = ("分析", "可视化", "图表", "统计", "按", "分组", "维度")
    has_ref = any(k in text for k in refs) or bool(re.search(r"\d+条", text))
    has_action = any(k in text for k in actions)
    return has_ref and has_action


def build_query_frame(
    user_message: str,
    *,
    context: dict[str, Any] | None = None,
    available_sources: list[str] | None = None,
) -> QueryFrame:
    text = (user_message or "").strip()
    low = text.lower()
    available = set(available_sources or [])

    if not text:
        return QueryFrame()

    scores: dict[str, float] = {"db": 0.0, "apaas": 0.0, "excel": 0.0, "rag": 0.0, "browser": 0.0, "lowcode": 0.0}
    hints: list[str] = []

    # follow-up: 直接偏向上一次来源，减少重复确认
    followup = _is_followup_analysis_request(text)
    if followup and isinstance((context or {}).get("previous_query_data"), dict):
        prev = (context or {}).get("previous_query_data") or {}
        counts: dict[str, int] = {}
        for v in prev.values():
            if not isinstance(v, dict):
                continue
            a = str(v.get("agent_name") or "").strip()
            if a:
                counts[a] = counts.get(a, 0) + 1
        if counts:
            top = sorted(counts.items(), key=lambda x: x[1], reverse=True)[0][0]
            mapping = {
                "db_agent": "db",
                "apaas_agent": "apaas",
                "rag_agent": "rag",
                "browser_agent": "browser",
            }
            src = mapping.get(top)
            if src:
                scores[src] += 1.2
                hints.append(f"followup->{src}")

    # db
    if _contains_any(low, ("数据库", "database", "sql", "table", "表")):
        scores["db"] += 1.0
        hints.append("db_keywords")
    if _extract_datasource_hint(text):
        scores["db"] += 0.8
        hints.append("datasource_hint")
    if _extract_table_hint(text):
        scores["db"] += 0.8
        hints.append("table_hint")

    # apaas
    if _contains_any(low, ("apaas", "appas", "得帆", "业务线", "菜单", "项目收入管理", "商机", "待办", "单据", "详情", "打开")):
        scores["apaas"] += 1.1
        hints.append("apaas_keywords")

    # excel
    if _contains_any(low, ("excel", ".xlsx", "sheet", "表格文件")):
        scores["excel"] += 1.1
        scores["db"] += 0.3  # excel 最终走 db_agent 查询落库表
        hints.append("excel_keywords")

    # rag
    if _contains_any(text, ("知识库", "文档", "资料", "低代码如何学习", "怎么学习")):
        scores["rag"] += 1.6
        # 明确“知识库”问句时，避免被业务术语（如“项目收入管理”）误导到 aPaaS 查询
        if "知识库" in text:
            scores["apaas"] = max(0.0, scores["apaas"] - 0.5)
        hints.append("rag_keywords")

    # browser
    if _contains_any(low, ("老系统", "网页登录", "浏览器操作", "页面抓取")):
        scores["browser"] += 1.0
        hints.append("browser_keywords")

    # lowcode
    if _contains_any(low, ("低代码", "crm", "客户管理", "搭建系统", "应用搭建", "业务建模")):
        scores["lowcode"] += 1.2
        hints.append("lowcode_keywords")

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    top_src, top_score = ranked[0]
    second_score = ranked[1][1]
    candidates = [k for k, v in ranked if v > 0]

    # 只在候选接入源内选择
    if available:
        candidates = [c for c in candidates if c in available]
        if top_src not in available:
            top_src = candidates[0] if candidates else "unknown"
            top_score = scores.get(top_src, 0.0)

    # 置信度：top 与 second 拉开越大越高
    confidence = max(0.0, min(1.0, 0.45 + 0.25 * top_score + 0.2 * max(0.0, top_score - second_score)))
    needs_clarification = False
    question = ""
    if top_score <= 0.0 or top_src == "unknown":
        needs_clarification = True
    elif confidence < 0.62:
        needs_clarification = True
    elif confidence < 0.72 and len(candidates) >= 2:
        needs_clarification = True

    if needs_clarification:
        needs_clarification = True
        show = " / ".join(candidates[:3] or list(available)[:3] or ["数据库", "aPaaS", "知识库"])
        question = f"本次你要查询哪个来源？请直接回复其一：{show}。"

    return QueryFrame(
        intent="analysis_query" if followup else "general_query",
        source=top_src,
        confidence=round(confidence, 3),
        candidate_sources=candidates,
        followup_analysis=followup,
        datasource_hint=_extract_datasource_hint(text),
        table_hint=_extract_table_hint(text),
        menu_hint=_extract_menu_hint(text),
        needs_clarification=needs_clarification,
        clarification_question=question,
        rationale=";".join(hints[:8]),
    )
