"""aPaaS 菜单匹配与路由逻辑。"""

from __future__ import annotations

import difflib
import json
import re
from typing import Any

from langchain_core.messages import HumanMessage

from marsagent.config.llm_config import get_llm


def iter_menus(menus: list[Any]) -> list[dict[str, Any]]:
    """递归遍历菜单树，返回扁平化 menu dict 列表。"""
    out: list[dict[str, Any]] = []

    def walk(items: list[Any]) -> None:
        for m in items or []:
            if isinstance(m, dict):
                out.append(m)
                for key in ("submenus", "children"):
                    ch = m.get(key, [])
                    if ch:
                        walk(ch)

    walk(menus)
    return out


def apply_allowed_menu_scope(all_menus: list[Any], allowed_menus: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """按 aPaaS 系统白名单过滤可查询菜单。"""
    flat = iter_menus(all_menus)
    allowed = list(allowed_menus or [])
    if not allowed:
        return flat

    allowed_ids = {str(m.get("id") or "").strip() for m in allowed if str(m.get("id") or "").strip()}
    allowed_form_ids = {str(m.get("formId") or "").strip() for m in allowed if str(m.get("formId") or "").strip()}
    allowed_names = {str(m.get("menuName") or "").strip() for m in allowed if str(m.get("menuName") or "").strip()}
    allowed_paths = {str(m.get("path") or "").strip() for m in allowed if str(m.get("path") or "").strip()}

    scoped: list[dict[str, Any]] = []
    for m in flat:
        menu_id = str(m.get("id") or "").strip()
        form_id = str(m.get("formId") or "").strip()
        menu_name = str(m.get("menuName") or "").strip()
        menu_path = str(m.get("path") or "").strip()
        if (
            (menu_id and menu_id in allowed_ids)
            or (form_id and form_id in allowed_form_ids)
            or (menu_name and menu_name in allowed_names)
            or (menu_path and menu_path in allowed_paths)
        ):
            scoped.append(m)
    return scoped


def is_menu_confirmation_needed(
    instruction: str,
    explicit_menu: str,
    resolved: list[tuple[str, dict[str, Any]]],
    suggestions: dict[str, list[str]],
) -> bool:
    """判断是否需要先向用户确认菜单，避免误查到相似菜单。"""
    if explicit_menu:
        return not any((m.get("menuName") or "").strip() == explicit_menu for _, m in resolved)

    if not resolved:
        return True

    for kw, menu in resolved:
        keyword = (kw or "").strip()
        menu_name = str(menu.get("menuName") or "").strip()
        cand = [c for c in (suggestions.get(keyword) or []) if c]
        if not keyword or not cand:
            continue
        if keyword not in menu_name and len(cand) >= 2:
            return True
        tags = ("管理", "明细", "报表", "分析")
        if any(t in keyword for t in tags) and not any(t in menu_name for t in tags):
            return True

    text = instruction or ""
    explicit_terms = re.findall(r"([\u4e00-\u9fa5A-Za-z0-9]{2,20}?(?:管理|明细|报表|分析))", text)
    if explicit_terms:
        names = [str(m.get("menuName") or "") for _, m in resolved]
        for term in explicit_terms:
            if term and not any(term in n for n in names):
                return True
    return False


def build_menu_confirmation_text(
    explicit_menu: str,
    requested_keywords: list[str],
    resolved: list[tuple[str, dict[str, Any]]],
    suggestions: dict[str, list[str]],
    available_menus: list[dict[str, Any]],
) -> str:
    """构造菜单确认问题。"""
    if explicit_menu:
        top = [str(m.get("menuName") or "").strip() for m in available_menus[:8] if str(m.get("menuName") or "").strip()]
        lines = [
            f"你指定了菜单「{explicit_menu}」，但在当前接入菜单里没有精确匹配。",
            "请确认要查询的菜单名（可直接回复菜单名）：",
        ]
        for i, name in enumerate(top, start=1):
            lines.append(f"{i}. {name}")
        return "\n".join(lines)

    candidates: list[str] = []
    for kw, menu in resolved:
        menu_name = str(menu.get("menuName") or "").strip()
        if menu_name and menu_name not in candidates:
            candidates.append(menu_name)
        for s in (suggestions.get(kw) or [])[:3]:
            if s and s not in candidates:
                candidates.append(s)
    if not candidates:
        for m in available_menus[:8]:
            n = str(m.get("menuName") or "").strip()
            if n and n not in candidates:
                candidates.append(n)

    req = "、".join([k for k in requested_keywords if k][:4]) or "当前问题"
    lines = [
        f"为避免查错菜单，我需要先确认本次查询要用哪个菜单（你当前需求关键词：{req}）。",
        "请回复以下菜单名之一：",
    ]
    for i, name in enumerate(candidates[:8], start=1):
        lines.append(f"{i}. {name}")
    lines.append("确认后我会按该菜单执行查询。")
    return "\n".join(lines)


def split_keywords(keywords: list[str]) -> list[str]:
    """将“商机、项目收入管理”这类合并关键词拆分为可匹配的短关键词列表。"""
    out: list[str] = []
    for k in keywords:
        if not k:
            continue
        raw = str(k).strip()
        if not raw:
            continue
        parts = re.split(r"[，,、;；\n\r\t]+|\\s+和\\s+|\\s+及\\s+|\\s+与\\s+", raw)
        for p in parts:
            p = (p or "").strip()
            if not p:
                continue
            p = re.sub(r"(的数据|数据|表单|模块)$", "", p).strip()
            if len(p) >= 2 and p not in out:
                out.append(p)
    return out[:6]


def guess_menu_keywords_from_instruction(instruction: str) -> list[str]:
    """无需 LLM 的规则提取：优先抓取用户明确点名的菜单域关键词。"""
    text = instruction or ""
    keys: list[str] = []

    if "流程待办" in text:
        keys.append("流程待办管理")
    if "待办" in text:
        keys.append("我的待办")
    if "待阅" in text:
        keys.append("我的待阅")
    if any(x in text for x in ("我发起", "发起的")):
        keys.append("我发起的")
    if "已办" in text:
        keys.append("我的已办")
    if "问题工单" in text:
        keys.append("问题工单")
    if "支持工单" in text:
        keys.append("支持工单")
    if "需求工单" in text:
        keys.append("需求工单")
    if "个人看板" in text:
        keys.append("个人看板")
    if "工单" in text:
        keys.append("工单")

    if "商机管理" in text:
        keys.append("商机管理")
    elif "商机" in text:
        keys.append("商机")
    if any(x in text for x in ("预计开票", "开票", "发票", "收款", "回款")):
        keys.append("项目收入管理")
    if "项目收入" in text or "收入管理" in text:
        keys.append("项目收入管理" if "项目" in text else "收入管理")
    if "项目" in text and ("收入" in text or "金额" in text):
        keys.append("项目金额")

    if "业务线" in text and "报表" in text:
        keys.append("业务线报表")

    for m in re.findall(r"([\\u4e00-\\u9fa5A-Za-z0-9]{2,18}?(?:管理|明细|报表|分析|统计))", text):
        if m and m not in keys:
            keys.append(m)

    return keys[:4]


async def extract_menu_keyword_llm(instruction: str) -> list[str]:
    """让 LLM 提取多个菜单关键词，输出 JSON 数组，便于多菜单查询。"""
    llm = get_llm(temperature=0.0)
    resp = await llm.ainvoke([HumanMessage(content=(
        "从用户指令中提取要查询的 aPaaS 菜单/表单关键词（最多 3 个）。\n"
        "只输出 JSON 数组，例如: [\"商机\", \"项目收入管理\", \"业务线报表\"]。\n\n"
        f"用户指令: {instruction}"
    ))])
    raw = (resp.content or "").strip()
    try:
        arr = json.loads(raw)
        if isinstance(arr, list):
            out = []
            for x in arr:
                s = str(x).strip().strip('"').strip("'")
                if s:
                    out.append(s[:30])
            return out[:3]
    except Exception:
        pass
    lines = [x.strip() for x in raw.splitlines() if x.strip()]
    return lines[:3]


def extract_explicit_menu_hint(instruction: str) -> str:
    """提取指令中的“强制菜单”提示。"""
    text = instruction or ""
    patterns = [
        r"查询[「\"]([^」\"]+)[」\"]菜单",
        r"仅查询[「\"]([^」\"]+)[」\"]菜单",
        r"只查询[「\"]([^」\"]+)[」\"]菜单",
        r"菜单名(?:严格)?等于[「\"]([^」\"]+)[」\"]",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            return (m.group(1) or "").strip()
    return ""


def extract_direct_menu_reply(instruction: str, menus: list[dict[str, Any]]) -> str:
    """识别用户在澄清场景中的直接菜单回复（例如仅回复“工单”）。"""
    raw = str(instruction or "").strip()
    if not raw:
        return ""
    normalized = re.sub(r"[“”\"'「」`]+", "", raw).strip()
    normalized = re.sub(r"[。！!？，,\s]+$", "", normalized)
    if not normalized or len(normalized) > 24:
        return ""
    menu_names = {
        str(m.get("menuName") or "").strip()
        for m in (menus or [])
        if isinstance(m, dict) and str(m.get("menuName") or "").strip()
    }
    if normalized in menu_names:
        return normalized
    return ""


def resolve_menus_from_keywords(
    all_menus: list[Any],
    keywords: list[str],
    preferred_menu_names: list[str] | None = None,
) -> tuple[list[tuple[str, dict[str, Any]]], list[str], dict[str, list[str]]]:
    """将关键词解析为最佳菜单（支持模糊匹配 + 同义词 + 候选建议）。"""
    flat = iter_menus(all_menus)

    items = []
    for m in flat:
        name = (m.get("menuName") or "").strip()
        if not name:
            continue
        items.append((name, m))

    synonyms: dict[str, list[str]] = {
        "商机": ["商机", "商机金额", "商机金额明细", "商机明细"],
        "项目收入管理": ["项目收入管理", "项目收入", "项目金额", "项目金额明细", "项目分析", "项目管理", "项目过程管理"],
        "业务线报表": ["业务线报表", "业务线", "aPaaS业务线报表", "业务线统计"],
    }

    resolved: list[tuple[str, dict[str, Any]]] = []
    missing: list[str] = []
    suggestions: dict[str, list[str]] = {}

    def score_one(keyword: str, menu_name: str) -> float:
        if not keyword or not menu_name:
            return 0.0
        if keyword in menu_name:
            return 10.0 + len(keyword) / 10.0
        kw_tokens = [t for t in re.split(r"[\\s/\\-_,，、]+", keyword) if t]
        bonus = sum(1.0 for t in kw_tokens if t and t in menu_name)
        ratio = difflib.SequenceMatcher(None, keyword, menu_name).ratio()
        return bonus + ratio

    preferred = {str(x).strip() for x in (preferred_menu_names or []) if str(x).strip()}

    def pick_best(keyword: str) -> tuple[dict[str, Any] | None, list[str]]:
        trials = [keyword]
        trials.extend(synonyms.get(keyword, []))
        cleaned = re.sub(r"(数据|管理)$", "", keyword).strip()
        if cleaned and cleaned not in trials:
            trials.append(cleaned)

        cand_scored: list[tuple[float, str, dict[str, Any]]] = []
        for trial in trials:
            for name, m in items:
                s = score_one(trial, name)
                if s <= 0:
                    continue
                menu_type = str(m.get("menuType") or "").upper()
                has_form = bool(m.get("formId"))
                # 优先可直接查询/录入的真实菜单，避免同名 GROUP 抢占。
                if has_form and m.get("id"):
                    s += 2.0
                if menu_type == "MENU":
                    s += 0.6
                elif menu_type == "GROUP":
                    s -= 2.5
                # 历史上下文加权：上一轮命中的菜单在同义词场景下优先复用
                if name in preferred:
                    s += 1.4
                cand_scored.append((s, name, m))

        if not cand_scored:
            return None, []

        cand_scored.sort(key=lambda x: x[0], reverse=True)
        top_names = [n for _, n, _ in cand_scored[:5]]
        best = cand_scored[0][2]
        return best, top_names

    used_menu_ids: set[str] = set()
    for kw in keywords:
        menu, tops = pick_best(kw)
        if not menu:
            missing.append(kw)
            suggestions[kw] = []
            continue
        mid = str(menu.get("id") or "")
        if mid and mid in used_menu_ids:
            continue
        if mid:
            used_menu_ids.add(mid)
        resolved.append((kw, menu))
        if tops:
            suggestions[kw] = tops

    return resolved, missing, suggestions


def preflight_check(
    *,
    scoped_menus: list[dict[str, Any]],
    resolved: list[tuple[str, dict[str, Any]]],
    menu_keywords: list[str],
) -> tuple[bool, str]:
    """执行前菜单预检：必须命中绑定范围内的可执行菜单。"""
    if not scoped_menus:
        return False, "当前实例未配置可用菜单（绑定范围为空）"
    if not resolved:
        hint = "、".join([k for k in menu_keywords if k][:3]) or "当前关键词"
        return False, f"未命中可执行菜单，请确认菜单名是否准确（关键词：{hint}）"

    scoped_ids = {str(m.get("id") or "").strip() for m in scoped_menus if str(m.get("id") or "").strip()}
    for _, m in resolved:
        menu_id = str(m.get("id") or "").strip()
        menu_type = str(m.get("menuType") or "").upper()
        if menu_id and scoped_ids and menu_id not in scoped_ids:
            return False, "命中的菜单不在实例绑定范围内"
        if menu_type == "GROUP":
            return False, "命中了上级分组菜单，请改为选择具体叶子菜单"
    return True, ""


def flatten_menu_names(menus: list[Any], depth: int = 0) -> list[str]:
    """递归展平菜单名称列表。"""
    names: list[str] = []
    for m in menus:
        name = m.get("menuName", "")
        if name:
            names.append(name)
        for key in ("submenus", "children"):
            children = m.get(key, [])
            if children:
                names.extend(flatten_menu_names(children, depth + 1))
    return names
