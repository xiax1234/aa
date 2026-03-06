"""Skills 冲突检测：同名、意图冲突、高风险写操作冲突。"""

from __future__ import annotations

import re
from typing import Any


def _norm_name(name: str) -> str:
    return re.sub(r"[\s_\-（）()【】\[\]：:，,。./\\]", "", (name or "").strip().lower())


def _tokens(text: str) -> set[str]:
    stop = {
        "技能",
        "能力",
        "处理",
        "执行",
        "支持",
        "根据",
        "用户",
        "数据",
        "结果",
        "系统",
        "流程",
        "操作",
        "skill",
        "agent",
    }
    out: set[str] = set()
    for t in re.findall(r"[A-Za-z0-9\u4e00-\u9fff]{2,}", (text or "").lower()):
        if t not in stop:
            out.add(t)
    return out


def _skill_text(skill: dict[str, Any]) -> str:
    return " ".join(
        [
            str(skill.get("name") or ""),
            str(skill.get("description") or ""),
            str(skill.get("instructions") or ""),
        ]
    ).strip()


def _intent_of_skill(skill: dict[str, Any]) -> str:
    text = _skill_text(skill).lower()
    read_hits = sum(
        1
        for k in (
            "查询",
            "检索",
            "查找",
            "分析",
            "统计",
            "汇总",
            "报表",
            "query",
            "search",
            "analy",
            "read",
        )
        if k in text
    )
    write_hits = sum(
        1
        for k in (
            "新增",
            "创建",
            "删除",
            "修改",
            "更新",
            "审批",
            "提交",
            "写入",
            "create",
            "delete",
            "update",
            "insert",
            "approve",
        )
        if k in text
    )
    if write_hits > read_hits:
        return "write"
    if read_hits > 0:
        return "read"
    return "unknown"


def _is_high_risk_write(skill: dict[str, Any]) -> bool:
    intent = _intent_of_skill(skill)
    if intent != "write":
        return False
    risk = str(skill.get("risk_level") or "").strip().lower()
    if risk in {"high", "critical", "严重", "高"}:
        return True
    # 未标注确认但写操作，按高风险处理
    return not bool(skill.get("requires_confirmation"))


def _normalize_skills(skills: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in skills or []:
        if isinstance(s, str):
            name = s.strip()
            if name:
                out.append({"name": name, "description": "", "instructions": ""})
            continue
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        out.append(
            {
                "name": name,
                "description": str(s.get("description") or "").strip(),
                "instructions": str(s.get("instructions") or "").strip(),
                "risk_level": s.get("risk_level"),
                "requires_confirmation": s.get("requires_confirmation"),
            }
        )
    return out


def detect_skill_conflicts(skills: list[Any] | None) -> list[str]:
    items = _normalize_skills(skills)
    if not items:
        return []

    issues: list[str] = []

    # 1) 同名冲突
    seen: dict[str, str] = {}
    for s in items:
        name = str(s.get("name") or "")
        key = _norm_name(name)
        if key in seen:
            issues.append(f"SKILL_NAME_DUPLICATE: 技能名称冲突「{name}」与「{seen[key]}」")
        else:
            seen[key] = name

    # 2) 意图冲突（同域 token 重叠 + 意图相反）
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a = items[i]
            b = items[j]
            ta = _tokens(_skill_text(a))
            tb = _tokens(_skill_text(b))
            overlap = ta & tb
            if len(overlap) < 2:
                continue
            ia = _intent_of_skill(a)
            ib = _intent_of_skill(b)
            if {ia, ib} == {"read", "write"}:
                issues.append(
                    "SKILL_INTENT_CONFLICT: "
                    f"技能「{a.get('name')}」与「{b.get('name')}」在同一意图域存在读写冲突（关键词: {', '.join(sorted(list(overlap))[:4])}）"
                )

    # 3) 高风险写操作冲突（多个高风险写技能落在同域）
    risky = [x for x in items if _is_high_risk_write(x)]
    for i in range(len(risky)):
        for j in range(i + 1, len(risky)):
            a = risky[i]
            b = risky[j]
            overlap = _tokens(_skill_text(a)) & _tokens(_skill_text(b))
            if overlap:
                issues.append(
                    "SKILL_HIGH_RISK_CONFLICT: "
                    f"高风险写操作技能「{a.get('name')}」与「{b.get('name')}」存在重叠，请拆分边界或提升确认级别"
                )

    # 去重并保持顺序
    dedup: list[str] = []
    seen_msg: set[str] = set()
    for msg in issues:
        if msg not in seen_msg:
            seen_msg.add(msg)
            dedup.append(msg)
    return dedup


def validate_skill_conflicts(skills: list[Any] | None) -> None:
    issues = detect_skill_conflicts(skills)
    if issues:
        raise ValueError("技能冲突，已阻断保存：\n- " + "\n- ".join(issues[:8]))
