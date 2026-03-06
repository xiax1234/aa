"""构建给 Planner 使用的结构化 Agent 能力卡片。"""

from __future__ import annotations

from typing import Any

from marsagent.core.registry import agent_registry


def _extract_skill_names(config: dict[str, Any]) -> list[str]:
    skills = config.get("skills") or []
    out: list[str] = []
    if not isinstance(skills, list):
        return out
    for s in skills:
        if isinstance(s, str) and s.strip():
            out.append(s.strip())
        elif isinstance(s, dict):
            name = str(s.get("name") or "").strip()
            if name:
                out.append(name)
    return out[:20]


def _collect_apaas_menus(config: dict[str, Any]) -> list[str]:
    bound_ids = [str(x or "").strip() for x in (config.get("bound_apaas") or []) if str(x or "").strip()]
    if not bound_ids:
        return []
    names: list[str] = []
    try:
        from marsagent.config.datasource_config import datasource_config
    except Exception:
        return []
    for sid in bound_ids:
        sys_cfg = datasource_config.get_apaas_system(sid)
        if not sys_cfg:
            continue
        for menu in (sys_cfg.allowed_menus or []):
            if not isinstance(menu, dict):
                continue
            name = str(menu.get("menuName") or "").strip()
            if name and name not in names:
                names.append(name)
    return names[:30]


def _default_typical_queries(agent_type: str) -> list[str]:
    m = {
        "apaas_agent": ["本月已开票明细", "项目收入管理数据", "aPaaS业务线商机查询"],
        "db_agent": ["查询某数据源某表明细", "按时间范围筛选数据库记录"],
        "rag_agent": ["知识库问答", "根据文档解释概念"],
        "browser_agent": ["老系统页面数据抓取", "网页流程操作并提取结果"],
        "lowcode_builder_agent": ["搭建 CRM 原型", "输出低代码实施步骤"],
        "image_gen_agent": ["根据提示词生成海报", "生成插画或产品概念图"],
        "video_gen_agent": ["根据提示词生成短视频", "生成产品宣传视频草稿"],
        "composite_agent": ["综合调度数据库/知识库/aPaaS能力", "先查内部系统再补外部信息"],
        "sandbox_agent": ["基于上次结果做统计分析", "生成图表洞察"],
    }
    return m.get(agent_type, ["处理用户请求并返回结构化结果"])


def _default_required_context(agent_type: str) -> list[str]:
    m = {
        "apaas_agent": ["系统/菜单线索", "时间范围（查询月度数据时）"],
        "db_agent": ["数据源", "表名（或字段线索）"],
        "rag_agent": ["知识库范围（可选）"],
        "browser_agent": ["目标系统页面/入口线索"],
        "lowcode_builder_agent": ["业务目标", "范围与验收标准（可选）"],
        "image_gen_agent": ["图片风格/主题描述", "尺寸（可选）"],
        "video_gen_agent": ["视频主题/风格", "时长/比例（可选）"],
        "composite_agent": ["请描述目标（查数据/查文档/查外部信息）", "若有范围请给出系统或时间约束"],
        "sandbox_agent": ["已查询结果或会话上下文"],
    }
    return m.get(agent_type, [])


def _collect_knowledge_bases(config: dict[str, Any]) -> list[str]:
    """提取实例绑定的知识库 ID/名称列表。"""
    bound = config.get("bound_knowledge") or []
    if not isinstance(bound, list):
        return []
    return [str(x).strip() for x in bound if str(x).strip()][:20]


def build_agent_capability_cards(instances: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for inst in instances[:40]:
        if not bool(inst.get("enabled", True)):
            continue
        instance_id = str(inst.get("id") or "").strip()
        agent_type = str(inst.get("agent_type") or "").strip()
        if not instance_id or not agent_type:
            continue
        config = inst.get("config") or {}
        agent = agent_registry.get(agent_type)
        knowledge_bases = _collect_knowledge_bases(config)
        description = str(inst.get("description") or "").strip() or str(getattr(agent, "description", "") or "")
        responsibility = str(inst.get("responsibility") or "").strip()
        persona = str(config.get("persona") or "").strip()
        system_prompt = str(config.get("system_prompt") or "").strip()
        # 人设与职责参与路由：让 LLM 能按「谁更合适」选实例，而不是只看类型
        card: dict[str, Any] = {
            "instance_id": instance_id,
            "name": str(inst.get("name") or "未命名"),
            "agent_type": agent_type,
            "description": description,
            "responsibility": responsibility[:300] if responsibility else "",
            "persona": persona[:300] if persona else "",
            "system_prompt_hint": system_prompt[:200] if system_prompt else "",
            "skills": _extract_skill_names(config),
            "available_menus": _collect_apaas_menus(config) if agent_type == "apaas_agent" else [],
            "bound_knowledge": knowledge_bases,
            "typical_queries": _default_typical_queries(agent_type),
            "required_context": _default_required_context(agent_type),
        }
        # 如果非 rag_agent 但绑定了知识库，在描述中补充提示，让 LLM 规划器知道该实例也能做知识库问答
        if knowledge_bases and agent_type != "rag_agent":
            card["description"] += f"（已绑定知识库: {', '.join(knowledge_bases[:5])}，可进行知识库检索问答）"
        cards.append(card)
    return cards
