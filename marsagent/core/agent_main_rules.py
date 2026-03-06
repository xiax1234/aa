"""Agent-Main 可视化规则（可查看、可编辑）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

_RULES_FILE = Path(os.environ.get("MARS_AGENT_MAIN_RULES_FILE", "config_data/agent_main_rules.json"))


def _default_rules() -> list[dict[str, Any]]:
    """内置默认规则：覆盖 aPaaS 项目收入/商机、数据库、知识库、低代码、浏览器等现网主要场景。

    规则按 priority 降序匹配；trigger_all_keywords 需全部命中或 trigger_examples 语义相似度达 semantic_threshold。
    模板变量：menu_hint, date_field_hint, business_line, start_date, end_date, month, datasource, table,
    knowledge_base, system, user_message。必填字段由 _has_required_field 与 _extract_structured_fields 配合校验。
    """
    return [
        # ----- aPaaS：项目收入管理 已开票 -----
        {
            "id": "apaas_invoice_monthly_issued",
            "enabled": True,
            "priority": 102,
            "intent": "apaas_deterministic_invoice_issued_query",
            "target_agent_type": "apaas_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["项目收入管理", "已开票"],
            "trigger_examples": [
                "帮我查项目收入管理里 aPaaS 业务线本月已经开票的数据",
                "查询 aPaaS 项目收入管理 已开票 明细",
                "项目收入管理已开票本月",
            ],
            "semantic_threshold": 0.78,
            "required_fields": ["month", "system", "business_line"],
            "required_fields_hint": {
                "month": "时间范围（例如 2026-02 或本月）",
                "system": "目标系统（例如 aPaaS / 社区 / 数据库）",
                "business_line": "业务线（例如 aPaaS业务线）",
            },
            "menu_hint": "项目收入管理",
            "date_field_hint": "开票日期",
            "summary_instruction": "优先输出原始明细，不要生成无执行依据的建议性分析。",
            "instruction_template": "在aPaaS系统中查询「{menu_hint}」菜单，仅返回业务线={business_line}，{date_field_hint}在 {start_date}~{end_date} 的明细记录；输出结构化表格（原始明细），并附总行数。",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"query_time_budget_sec": 60},
        },
        # ----- aPaaS：项目收入管理 预计开票 -----
        {
            "id": "apaas_invoice_monthly",
            "enabled": True,
            "priority": 101,
            "intent": "apaas_deterministic_invoice_query",
            "target_agent_type": "apaas_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["项目收入管理", "预计开票"],
            "trigger_examples": [
                "帮我查项目收入管理里 aPaaS 业务线本月预计开票的数据",
                "查询 aPaaS 项目收入管理 预计开票 明细",
                "项目收入管理预计开票本月",
            ],
            "semantic_threshold": 0.78,
            "required_fields": ["month", "system", "business_line"],
            "required_fields_hint": {
                "month": "时间范围（例如 2026-02 或本月）",
                "system": "目标系统（例如 aPaaS / 社区 / 数据库）",
                "business_line": "业务线（例如 aPaaS业务线）",
            },
            "menu_hint": "项目收入管理",
            "date_field_hint": "预计开票日期",
            "summary_instruction": "优先输出明细数据，不要生成无执行依据的建议性分析。",
            "instruction_template": "在aPaaS系统中查询「{menu_hint}」菜单，仅返回业务线={business_line}，{date_field_hint}在 {start_date}~{end_date} 的明细记录；输出结构化表格（原始明细），并附总行数。",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"query_time_budget_sec": 60},
        },
        # ----- aPaaS：商机查询 -----
        {
            "id": "apaas_opportunity_query",
            "enabled": True,
            "priority": 100,
            "intent": "apaas_deterministic_opportunity_query",
            "target_agent_type": "apaas_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["商机", "查询"],
            "trigger_examples": [
                "查一下 aPaaS 商机列表",
                "帮我查商机数据",
                "得帆系统里商机本月有哪些",
            ],
            "semantic_threshold": 0.78,
            "required_fields": ["system"],
            "required_fields_hint": {
                "system": "目标系统（例如 aPaaS / 得帆）",
            },
            "menu_hint": "商机",
            "date_field_hint": "",
            "summary_instruction": "优先输出商机明细或列表，不要生成无执行依据的建议性分析。",
            "instruction_template": "在aPaaS系统中查询「{menu_hint}」相关菜单，按用户描述的时间或条件筛选；若有 {start_date}~{end_date} 则按日期过滤；输出结构化表格并附总行数。用户原话：{user_message}",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"query_time_budget_sec": 60},
        },
        # ----- 数据库：数据源 + 表查询 -----
        {
            "id": "db_deterministic_table_query",
            "enabled": True,
            "priority": 90,
            "intent": "db_deterministic_table_query",
            "target_agent_type": "db_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["数据源", "查询"],
            "trigger_examples": [
                "用数据源查一下某张表的数据",
                "在数据源里查询表明细",
                "从数据库/数据源查表",
            ],
            "semantic_threshold": 0.78,
            "required_fields": ["datasource", "table"],
            "required_fields_hint": {
                "datasource": "数据源（例如 数字员工数据库）",
                "table": "表名（例如 employees）",
            },
            "menu_hint": "",
            "date_field_hint": "",
            "summary_instruction": "优先输出原始明细，除非用户明确要求统计/分析。",
            "instruction_template": "在数据库数据源「{datasource}」中查询表「{table}」的明细记录；若用户要求月度范围，则按 {start_date}~{end_date} 过滤；返回结构化表格与总行数。",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"query_time_budget_sec": 45},
        },
        # ----- 低代码 / CRM 搭建 -----
        {
            "id": "lowcode_crm_builder",
            "enabled": True,
            "priority": 85,
            "intent": "lowcode_crm_builder",
            "target_agent_type": "lowcode_builder_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["低代码", "crm"],
            "trigger_examples": [
                "帮我搭一个低代码 CRM 示例",
                "用低代码做客户管理系统",
            ],
            "semantic_threshold": 0.8,
            "required_fields": [],
            "required_fields_hint": {},
            "menu_hint": "",
            "date_field_hint": "",
            "summary_instruction": "优先输出可执行的搭建步骤与验收清单，避免空泛概念解释。",
            "instruction_template": "请基于低代码方法搭建 CRM 示例系统，输出学习任务、开发任务、技能清单、模型/表单/流程/权限/自检方案。用户诉求：{user_message}",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"mode": "build"},
        },
        # ----- 知识库问答 -----
        {
            "id": "rag_deterministic_qa",
            "enabled": True,
            "priority": 80,
            "intent": "rag_deterministic_qa",
            "target_agent_type": "rag_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["知识库", "问答"],
            "trigger_examples": [
                "在知识库里回答这个问题",
                "基于知识库做问答",
                "用文档/知识库回答",
            ],
            "semantic_threshold": 0.78,
            "required_fields": ["knowledge_base"],
            "required_fields_hint": {
                "knowledge_base": "知识库名称（例如 aPaaS）",
            },
            "menu_hint": "",
            "date_field_hint": "",
            "summary_instruction": "基于检索结果作答，优先引用原文片段，不编造事实。",
            "instruction_template": "在知识库「{knowledge_base}」中检索并回答用户问题；若未命中，明确说明未找到并给出可补充关键词建议。",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"top_k": 5},
        },
        # ----- 知识库检索（无「问答」但明确知识库） -----
        {
            "id": "rag_deterministic_search",
            "enabled": True,
            "priority": 79,
            "intent": "rag_deterministic_search",
            "target_agent_type": "rag_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["知识库", "检索"],
            "trigger_examples": [
                "在知识库里检索相关内容",
                "从知识库检索文档",
            ],
            "semantic_threshold": 0.78,
            "required_fields": ["knowledge_base"],
            "required_fields_hint": {
                "knowledge_base": "知识库名称",
            },
            "menu_hint": "",
            "date_field_hint": "",
            "summary_instruction": "基于检索结果返回相关片段，并注明来源。",
            "instruction_template": "在知识库「{knowledge_base}」中检索与用户问题相关的文档片段；返回结构化结果并附来源。用户问题：{user_message}",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {"top_k": 5},
        },
        # ----- 浏览器 / 老系统操作 -----
        {
            "id": "browser_legacy_system",
            "enabled": True,
            "priority": 70,
            "intent": "browser_legacy_system_operation",
            "target_agent_type": "browser_agent",
            "target_instance_id": "",
            "trigger_all_keywords": ["老系统", "浏览器"],
            "trigger_examples": [
                "在老系统里用浏览器登录查一下",
                "用浏览器打开老系统页面",
            ],
            "semantic_threshold": 0.78,
            "required_fields": [],
            "required_fields_hint": {},
            "menu_hint": "",
            "date_field_hint": "",
            "summary_instruction": "按用户描述执行浏览器操作，完成后说明结果与截图/关键信息。",
            "instruction_template": "按用户诉求在老系统/网页中执行浏览器操作（登录、打开页面、抓取等）。用户诉求：{user_message}",
            "preferred_model_id": "",
            "multimodal_enabled": False,
            "default_parameters": {},
        },
    ]


def _ensure_parent() -> None:
    _RULES_FILE.parent.mkdir(parents=True, exist_ok=True)


def load_agent_main_rules() -> list[dict[str, Any]]:
    _ensure_parent()
    defaults = _default_rules()
    if not _RULES_FILE.exists():
        rules = defaults
        _RULES_FILE.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
        return rules
    try:
        data = json.loads(_RULES_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            if len(data) == 0:
                # 文件存在但为空数组时，恢复默认规则并写回，避免页面一直显示「暂无规则」
                _RULES_FILE.write_text(json.dumps(defaults, ensure_ascii=False, indent=2), encoding="utf-8")
                return defaults
            return data
    except Exception as e:
        logger.warning("agent_main_rules_load_failed", error=str(e))
    return defaults


def save_agent_main_rules(rules: list[dict[str, Any]]) -> None:
    _ensure_parent()
    _RULES_FILE.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")


def rules_file_path() -> str:
    return str(_RULES_FILE)


def normalize_agent_main_rules(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """规则归一化，补齐新增字段并清理空白。"""
    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(rules or []):
        if not isinstance(raw, dict):
            continue
        r = dict(raw)
        r["id"] = str(r.get("id") or f"rule_{idx + 1}").strip()
        r["intent"] = str(r.get("intent") or "deterministic_rule").strip()
        r["target_agent_type"] = str(r.get("target_agent_type") or "").strip()
        r["target_instance_id"] = str(r.get("target_instance_id") or "").strip()
        r["enabled"] = bool(r.get("enabled", True))
        try:
            r["priority"] = int(r.get("priority", 10))
        except Exception:
            r["priority"] = 10
        r["trigger_all_keywords"] = [str(x).strip() for x in (r.get("trigger_all_keywords") or []) if str(x).strip()]
        r["trigger_examples"] = [str(x).strip() for x in (r.get("trigger_examples") or []) if str(x).strip()]
        try:
            threshold = float(r.get("semantic_threshold", 0.78))
        except Exception:
            threshold = 0.78
        r["semantic_threshold"] = max(0.5, min(threshold, 0.95))
        r["required_fields"] = [str(x).strip() for x in (r.get("required_fields") or []) if str(x).strip()]
        hint = r.get("required_fields_hint") if isinstance(r.get("required_fields_hint"), dict) else {}
        r["required_fields_hint"] = {str(k): str(v) for k, v in hint.items()}
        r["preferred_model_id"] = str(r.get("preferred_model_id") or "").strip()
        r["multimodal_enabled"] = bool(r.get("multimodal_enabled", False))
        r["menu_hint"] = str(r.get("menu_hint") or "")
        r["date_field_hint"] = str(r.get("date_field_hint") or "")
        r["summary_instruction"] = str(r.get("summary_instruction") or "")
        r["instruction_template"] = str(r.get("instruction_template") or "")
        r["default_parameters"] = r.get("default_parameters") if isinstance(r.get("default_parameters"), dict) else {}
        normalized.append(r)
    return normalized


def validate_agent_main_rules(rules: list[dict[str, Any]]) -> None:
    """规则冲突检测。发现冲突时抛 ValueError。"""
    normalized = normalize_agent_main_rules(rules)
    errors: list[str] = []
    id_seen: dict[str, int] = {}
    intent_seen: dict[str, int] = {}
    signature_seen: dict[str, int] = {}

    for idx, r in enumerate(normalized):
        rid = str(r.get("id") or "")
        if rid:
            if rid in id_seen:
                errors.append(f"规则ID重复：{rid}（第 {id_seen[rid] + 1} 条和第 {idx + 1} 条）")
            else:
                id_seen[rid] = idx
        if not r.get("enabled", True):
            continue
        intent = str(r.get("intent") or "").strip().lower()
        if intent:
            if intent in intent_seen:
                errors.append(f"意图冲突：intent={intent}（第 {intent_seen[intent] + 1} 条和第 {idx + 1} 条）")
            else:
                intent_seen[intent] = idx
        sig = f"{str(r.get('target_agent_type') or '').strip().lower()}|{'|'.join(sorted(r.get('trigger_all_keywords') or []))}"
        if sig.endswith("|"):
            continue
        if sig in signature_seen:
            errors.append(f"触发条件冲突：第 {signature_seen[sig] + 1} 条和第 {idx + 1} 条关键词完全相同")
        else:
            signature_seen[sig] = idx

    if errors:
        raise ValueError("；".join(errors))


def check_agent_main_rules(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """规则健康检查，返回 warnings 列表（不抛异常）。

    检测项：
    - ID 重复
    - 意图重复
    - 关键词完全相同
    - 关键词子集包含（A 的关键词是 B 的子集，可能导致误匹配）
    - 缺少触发关键词
    - 缺少触发示例
    """
    normalized = normalize_agent_main_rules(rules)
    warnings: list[dict[str, Any]] = []
    id_seen: dict[str, int] = {}
    intent_seen: dict[str, int] = {}

    enabled_rules: list[tuple[int, dict[str, Any]]] = []

    for idx, r in enumerate(normalized):
        rid = str(r.get("id") or "")
        # ID 重复
        if rid:
            if rid in id_seen:
                warnings.append({
                    "level": "error",
                    "type": "duplicate_id",
                    "message": f"规则ID重复：{rid}",
                    "rule_indices": [id_seen[rid], idx],
                })
            else:
                id_seen[rid] = idx

        if not r.get("enabled", True):
            continue

        enabled_rules.append((idx, r))

        # 意图重复
        intent = str(r.get("intent") or "").strip().lower()
        if intent:
            if intent in intent_seen:
                warnings.append({
                    "level": "error",
                    "type": "duplicate_intent",
                    "message": f"意图冲突：intent={intent}",
                    "rule_indices": [intent_seen[intent], idx],
                })
            else:
                intent_seen[intent] = idx

        # 缺少关键词
        kws = r.get("trigger_all_keywords") or []
        if not kws:
            warnings.append({
                "level": "warning",
                "type": "missing_keywords",
                "message": f"规则 {rid} 缺少触发关键词，可能导致无法匹配",
                "rule_indices": [idx],
            })

        # 缺少示例
        examples = r.get("trigger_examples") or []
        if not examples:
            warnings.append({
                "level": "info",
                "type": "missing_examples",
                "message": f"规则 {rid} 缺少触发示例，建议补充以提升语义匹配准确度",
                "rule_indices": [idx],
            })

    # 关键词完全相同 & 子集包含
    for i, (idx_a, ra) in enumerate(enabled_rules):
        kws_a = set(s.lower() for s in (ra.get("trigger_all_keywords") or []))
        agent_a = str(ra.get("target_agent_type") or "").strip().lower()
        if not kws_a:
            continue
        for j in range(i + 1, len(enabled_rules)):
            idx_b, rb = enabled_rules[j]
            kws_b = set(s.lower() for s in (rb.get("trigger_all_keywords") or []))
            agent_b = str(rb.get("target_agent_type") or "").strip().lower()
            if not kws_b:
                continue
            rid_a = str(ra.get("id") or f"#{idx_a + 1}")
            rid_b = str(rb.get("id") or f"#{idx_b + 1}")
            if kws_a == kws_b and agent_a == agent_b:
                warnings.append({
                    "level": "error",
                    "type": "duplicate_keywords",
                    "message": f"规则 {rid_a} 和 {rid_b} 关键词完全相同（同 agent_type={agent_a}）",
                    "rule_indices": [idx_a, idx_b],
                })
            elif kws_a < kws_b:
                warnings.append({
                    "level": "warning",
                    "type": "keyword_subset",
                    "message": f"规则 {rid_a} 的关键词是 {rid_b} 的子集，优先级低的规则可能永远不会触发",
                    "rule_indices": [idx_a, idx_b],
                })
            elif kws_b < kws_a:
                warnings.append({
                    "level": "warning",
                    "type": "keyword_subset",
                    "message": f"规则 {rid_b} 的关键词是 {rid_a} 的子集，优先级低的规则可能永远不会触发",
                    "rule_indices": [idx_b, idx_a],
                })

    return warnings
