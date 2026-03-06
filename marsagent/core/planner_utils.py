"""Planner 纯工具函数。"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from marsagent.config.datasource_agent_mapping_store import get_source_to_agent_mapping

def _extract_month_window(text: str) -> tuple[str, str] | None:
    """从文本中提取月份范围，返回 [start_date, end_date]。"""
    raw = (text or "").strip()
    m = re.search(r"(20\d{2})[-/年](\d{1,2})", raw)
    if not m:
        return None
    year = int(m.group(1))
    month = int(m.group(2))
    if month < 1 or month > 12:
        return None
    import calendar

    last_day = calendar.monthrange(year, month)[1]
    return (f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}")

def _detect_apaas_business_line(text: str) -> str | None:
    m = re.search(r"([A-Za-z0-9_\u4e00-\u9fa5]+)业务线", text or "")
    if not m:
        return None
    return m.group(1).strip()

def _extract_structured_fields(text: str) -> dict[str, str]:
    raw = (text or "").strip()
    low = raw.lower()

    out: dict[str, str] = {}

    month_window = _extract_month_window(raw)
    if month_window:
        out["start_date"] = month_window[0]
        out["end_date"] = month_window[1]
        out["month"] = month_window[0][:7]

    if any(k in low for k in ("apaas", "appas", "得帆")):
        out["system"] = "aPaaS"
    elif any(k in low for k in ("数据库", "database", "mysql", "postgres", "sqlite")):
        out["system"] = "数据库"
    elif "知识库" in raw:
        out["system"] = "知识库"
    elif any(k in low for k in ("老系统", "browser", "网页登录", "浏览器")):
        out["system"] = "老系统"

    business_line = _detect_apaas_business_line(raw)
    if business_line:
        out["business_line"] = f"{business_line}业务线"

    ds_patterns = [
        r"使用([A-Za-z0-9_\-\u4e00-\u9fa5]+)数据源",
        r"数据源[:：\s]*([A-Za-z0-9_\-\u4e00-\u9fa5]+)",
    ]
    for p in ds_patterns:
        m = re.search(p, raw, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            if candidate in {"查询", "数据", "表", "明细"}:
                continue
            out["datasource"] = candidate
            break

    table_patterns = [
        r"表[:：\s]*([A-Za-z0-9_]+)",
        r"([A-Za-z0-9_]+)\s*表",
    ]
    for p in table_patterns:
        m = re.search(p, raw, re.IGNORECASE)
        if m:
            out["table"] = m.group(1).strip()
            break

    kb_patterns = [
        r"知识库[:：\s]*([A-Za-z0-9_\-\u4e00-\u9fa5]+)",
        r"在([A-Za-z0-9_\-\u4e00-\u9fa5]+)知识库",
    ]
    for p in kb_patterns:
        m = re.search(p, raw, re.IGNORECASE)
        if m:
            out["knowledge_base"] = m.group(1).strip()
            out["collection"] = out["knowledge_base"]
            break

    return out

def _extract_missing_required_fields(user_message: str) -> list[str]:
    """通用缺字段澄清（规则未命中时兜底）。"""
    text = (user_message or "").strip()
    low = text.lower()
    # 知识库问答不应触发 aPaaS 的时间/业务线必填校验
    if "知识库" in text or "文档" in text or "rag" in low:
        return []
    trigger_keywords = ("预计开票", "项目收入管理", "收入管理", "开票", "业务线")
    if not any(k in text for k in trigger_keywords):
        return []

    fields = _extract_structured_fields(text)
    missing: list[str] = []
    if not _has_required_field("month", text, fields):
        missing.append("时间范围（例如 2026-02 或本月）")
    if not _has_required_field("system", text, fields):
        missing.append("目标系统（例如 aPaaS / 社区 / 数据库）")
    if not _has_required_field("business_line", text, fields):
        missing.append("业务线（例如 aPaaS业务线）")
    return missing

def _has_required_field(field: str, text: str, fields: dict[str, str] | None = None) -> bool:
    values = fields or {}
    low = text.lower()
    if field == "month":
        return bool(values.get("month")) or bool(
            re.search(r"20\d{2}[-/年]\d{1,2}", text)
            or re.search(r"\d{1,2}月", text)
            or any(k in text for k in ("本月", "上月", "这个月", "上个月", "本季度", "本年", "今年", "上季度"))
        )
    if field == "system":
        return bool(values.get("system")) or any(k in low for k in ("apaas", "appas", "得帆", "社区", "database", "数据库", "老系统", "browser"))
    if field == "business_line":
        return bool(values.get("business_line")) or ("业务线" in text) or bool(re.search(r"\b[a-zA-Z]+业务线\b", text))
    if field in {"datasource", "data_source"}:
        return bool(values.get("datasource"))
    if field in {"table", "table_name"}:
        return bool(values.get("table"))
    if field in {"knowledge_base", "collection"}:
        return bool(values.get("knowledge_base") or values.get("collection"))
    return True

def _match_rule(rule: dict[str, Any], text: str) -> bool:
    def _kw_hit(keyword: str, source_text: str, source_low: str) -> bool:
        kw = (keyword or "").strip()
        if not kw:
            return False
        if kw.lower() in source_low or kw in source_text:
            return True
        # 兼容历史规则里把多个词写在一个 trigger 里的写法，如“预计开票、已开票”
        if any(sep in kw for sep in ("、", "/", "|", "或")):
            alts = [x.strip() for x in re.split(r"[、/|]|或", kw) if x.strip()]
            return any(_kw_hit(x, source_text, source_low) for x in alts)
        # 中文口语变体容错
        if kw == "已开票":
            return bool(re.search(r"已(?:经)?开票|已开发票", source_text))
        if kw == "预计开票":
            return bool(re.search(r"预计开票|预期开票|待开票|计划开票|未开票", source_text))
        return False

    if not bool(rule.get("enabled", True)):
        return False
    low = text.lower()
    kws = [str(k).strip() for k in (rule.get("trigger_all_keywords") or []) if str(k).strip()]
    if not kws:
        return False
    for kw in kws:
        if not _kw_hit(kw, text, low):
            return False
    return True


def _rule_match_score(rule: dict[str, Any], text: str) -> float:
    """规则匹配得分。关键词全命中优先，其次走示例语义相似度。"""
    if not bool(rule.get("enabled", True)):
        return 0.0
    raw = (text or "").strip()
    if not raw:
        return 0.0

    # 关键词全命中：最高优先级
    if _match_rule(rule, raw):
        return 1.0

    examples = [str(x).strip() for x in (rule.get("trigger_examples") or []) if str(x).strip()]
    if not examples:
        return 0.0

    def _token_set(v: str) -> set[str]:
        # 中文按 2-gram，英文按单词
        words = {w for w in re.split(r"\W+", v.lower()) if w}
        grams = {v[i : i + 2] for i in range(len(v) - 1)} if len(v) > 1 else {v}
        return words | grams

    text_tokens = _token_set(raw)
    best = 0.0
    for ex in examples[:8]:
        ratio = SequenceMatcher(None, raw.lower(), ex.lower()).ratio()
        ex_tokens = _token_set(ex)
        union = text_tokens | ex_tokens
        jaccard = (len(text_tokens & ex_tokens) / len(union)) if union else 0.0
        score = 0.65 * ratio + 0.35 * jaccard
        if score > best:
            best = score

    try:
        threshold = float(rule.get("semantic_threshold", 0.78))
    except Exception:
        threshold = 0.78
    threshold = max(0.5, min(threshold, 0.95))
    return best if best >= threshold else 0.0

class _SafeFormatDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return ""

def _render_template(template: str, context: dict[str, Any]) -> str:
    try:
        return template.format_map(_SafeFormatDict(context))
    except Exception:
        return template

def _is_follow_up_analysis_request(user_message: str) -> bool:
    text = (user_message or "").strip().replace(" ", "")
    if not text:
        return False
    # 续问特征 + 分析动作
    refs = ("这", "这些", "上面", "上述", "刚才", "上一条", "前面", "对话", "会话", "聊天记录", "历史消息", "@上次结果", "@last")
    actions = ("分析", "可视化", "图表", "统计", "按", "分组", "维度")
    has_ref = any(k in text for k in refs) or bool(re.search(r"\d+条", text))
    has_action = any(k in text for k in actions)
    return has_ref and has_action

def _has_session_reuse_signal(user_message: str) -> bool:
    text = (user_message or "").strip().replace(" ", "")
    if not text:
        return False
    markers = (
        "@上次结果",
        "@last",
        "基于对话",
        "基于会话",
        "基于上文",
        "基于历史",
        "基于前文",
        "基于刚才",
        "基于查询结果",
        "基于查询的结果",
        "查询的结果",
        "基于结果",
        "基于上次查询",
    )
    return any(m in text for m in markers)

def _is_analysis_only_request(user_message: str) -> bool:
    """识别“只做分析/可视化，不重新查询”的简短请求。"""
    text = (user_message or "").strip().replace(" ", "")
    if not text:
        return False
    actions = ("分析", "可视化", "图表", "统计", "洞察", "总结")
    has_action = any(k in text for k in actions)
    if not has_action:
        return False
    reuse_markers = ("基于查询结果", "基于查询的结果", "查询的结果", "基于结果", "上次查询结果", "上一轮查询结果")
    if any(k in text for k in reuse_markers):
        return True
    # 避免把明确新查询请求误判成复用
    query_markers = ("查询", "查一下", "重新查", "重查", "新系统", "新数据源", "数据库", "aPaaS", "知识库", "RAG")
    if any(k.lower() in text.lower() for k in query_markers):
        return False
    return True

def _has_breakout_signal(user_message: str) -> bool:
    """识别用户明确要求“切换到新数据源/新系统重查”的信号。"""
    text = (user_message or "").strip()
    low = text.lower()
    if not text:
        return False

    phrases = (
        "另一个库", "另外一个库", "另一个数据库", "另外一个数据库",
        "另一个系统", "另外一个系统", "新系统", "重新查询", "重查",
        "不要用上次", "别用上次", "不用上次", "重新拉取",
        "切换数据源", "换个数据源", "换系统", "切换系统",
    )
    if any(p in text for p in phrases):
        return True

    if re.search(r"https?://[^\s]+", text):
        return True
    if re.search(r"数据源[:：\s]*[A-Za-z0-9_\-\u4e00-\u9fa5]+", text):
        return True
    if re.search(r"(在|从).{0,12}(数据库|data.?base).{0,6}(查|查询)", low):
        return True
    if re.search(r"(在|从).{0,12}(系统).{0,6}(查|查询)", text):
        return True
    if re.search(r"([A-Za-z0-9_]+)\s*表", text):
        return True
    return False

def _needs_conflict_clarification(user_message: str) -> bool:
    """同时出现“复用上次”与“切换新源”信号时，先追问确认。"""
    return _is_follow_up_analysis_request(user_message) and _has_breakout_signal(user_message)

def _available_sources_from_instances(instances: list[dict[str, Any]]) -> list[str]:
    """从已发布实例的 agent_type 反推可用数据源，与 datasource_agent_mapping 配置一致。"""
    source_to_agent = get_source_to_agent_mapping()
    agent_types = {str(inst.get("agent_type") or "").strip() for inst in instances}
    sources: set[str] = set()
    for source, agent_type in source_to_agent.items():
        if agent_type in agent_types:
            sources.add(source)
    return sorted(sources)
