"""aPaaS 低代码平台智能体：通过 REST API 直连得帆云平台，查询和管理业务数据。"""

from __future__ import annotations

import json
import re
import difflib
import calendar
from urllib.parse import urljoin, urlparse
from collections import Counter
from datetime import datetime
from datetime import date
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.chart_tools import auto_chart_from_data, create_table_chart
from marsagent.core.apaas_skills import TODO_MENU_TYPES, build_apaas_skills
from marsagent.core.routing_policy import select_skill_with_policy
from marsagent.config.feature_flags import get_apaas_auth_mode
from marsagent.config.semantic_guard_store import get_semantic_guard_config
from marsagent.core.semantic_guard import check_execution_consistency, SEMANTIC_GUARD_PARAM
from marsagent.services.apaas_auth_service import apaas_auth_service
from marsagent.services.apaas_user_binding_service import apaas_user_binding_service
from marsagent.config.apaas_audit_store import apaas_audit_store
from marsagent.utils.telemetry import record_apaas_call
from marsagent.utils.logger import get_logger
from marsagent.agents.apaas.auth import (
    _load_apaas_client_cls,
    _create_client,
    _get_apaas_systems,
    register_apaas_system,
)
from marsagent.agents.apaas.api_client import (
    approve_todo_rows,
    apply_deterministic_filters,
    apply_single_filter,
    choose_existing_field,
    create_form_data,
    delete_form_data,
    parse_todo_action_args,
    extract_and_apply_filter,
    extract_tab_hint,
    find_record_by_keyword,
    reject_todo_rows,
    query_form_data_limited,
    resolve_field_values,
    select_todo_target_rows,
    update_form_data,
    preflight_permission_check,
)
from marsagent.agents.apaas.data_parser import (
    build_apaas_page_url,
    build_apaas_sso_url,
    build_invoice_plan_table_summary,
    build_open_actions_from_results,
    build_todo_menu_summary,
    convert_rows,
    convert_rows_generic,
    convert_value,
    detect_invoice_date_preference,
    extract_max_rows_from_text,
    extract_open_index_hint,
    extract_open_record_hint,
    extract_prefill_fields,
    extract_previous_apaas_menus,
    extract_recent_months_hint,
    extract_year_month_hint,
    filter_rows_by_recent_months,
    filter_invoice_plan_rows,
    generate_multi_menu_summary,
    generate_summary,
    is_howto_query,
    is_invoice_plan_question,
    is_todo_count_only_request,
    is_open_document_request,
    month_range,
    normalize_todo_rows,
    parse_date_any,
    pick_first,
    pick_invoice_columns,
    pick_row_open_url,
    to_abs_http_url,
    to_markdown_table,
    wants_table_output,
)
from marsagent.agents.apaas.menu_matcher import (
    apply_allowed_menu_scope,
    build_menu_confirmation_text,
    extract_direct_menu_reply,
    extract_explicit_menu_hint,
    extract_menu_keyword_llm,
    flatten_menu_names,
    guess_menu_keywords_from_instruction,
    is_menu_confirmation_needed,
    iter_menus,
    preflight_check,
    resolve_menus_from_keywords,
    split_keywords,
)

logger = get_logger(__name__)

@agent_registry.register
class APaaSAgent(BaseAgent):
    """aPaaS 低代码平台智能体。

    通过 REST API 直连得帆云 aPaaS 平台，比浏览器操作快10倍且更稳定。
    支持：菜单发现、数据查询、字段映射、数据分析。
    """

    name = "apaas_agent"
    description = "aPaaS低代码平台智能体：通过API直连得帆云aPaaS系统，查询项目收入、合同、工单等业务数据，比浏览器操作更快更稳定"
    TODO_MENU_TYPES = TODO_MENU_TYPES  # 引用统一常量
    OPEN_URL_KEYS = ("链接", "详情链接", "url", "link", "detailUrl", "单据链接", "详情地址", "跳转地址")
    STAGE_TERMS = ("forecast", "upside", "pipeline", "nurturing", "预测", "高概率", "管道", "培育")

    def __init__(self) -> None:
        super().__init__()
        # 轻量缓存，降低对 aPaaS 侧的重复请求压力（尤其是菜单与字段配置）
        self._menus_cache: dict[str, tuple[float, list]] = {}
        self._field_map_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    @staticmethod
    def _cache_get(cache: dict, key: str, ttl_sec: int) -> Any | None:
        item = cache.get(key)
        if not item:
            return None
        ts, val = item
        if (time.time() - ts) > ttl_sec:
            return None
        return val

    @staticmethod
    def _cache_put(cache: dict, key: str, val: Any) -> None:
        cache[key] = (time.time(), val)

    @staticmethod
    def _resolve_mars_identity(task: AgentTask) -> dict[str, str]:
        params = task.parameters if isinstance(task.parameters, dict) else {}
        ctx = task.context if isinstance(task.context, dict) else {}
        merged = {}
        merged.update(ctx)
        merged.update(params)
        return apaas_auth_service.extract_mars_identity(merged)

    @staticmethod
    def _is_followup_dimension_analysis_request(instruction: str) -> bool:
        text = (instruction or "").strip().replace(" ", "")
        if not text:
            return False
        has_action = any(
            x in text
            for x in ("分析", "统计", "分组", "占比", "排行", "排名", "汇总", "看一下", "列出", "清单", "排序", "高低")
        )
        has_dimension = ("按" in text or "按照" in text or "维度" in text)
        query_words = any(x in text for x in ("查询", "查一下", "帮我查", "查下"))
        has_menu_or_time = (
            any(x in text for x in ("菜单", "系统", "项目收入管理", "合同管理", "工单", "待办", "业务线"))
            or bool(re.search(r"\d{4}年\d{1,2}月|\d{4}[-/]\d{1,2}|本月|上月|下月|这个月|当月", text))
        )
        has_requery = any(x in text for x in ("重新查询", "重查", "切换", "新系统", "新数据源")) or (query_words and has_menu_or_time)
        return has_action and has_dimension and not has_requery

    @staticmethod
    def _extract_followup_dimension_hint(instruction: str) -> str:
        text = (instruction or "").strip()
        if not text:
            return ""
        patterns = [
            r"(?:按照|按)\s*([A-Za-z0-9_\-\u4e00-\u9fa5]{1,24}?)\s*(?:做个|做|进行|来)?(?:分析|统计|分组|汇总|排行|排名|列出|清单|排序)",
            r"(?:以)\s*([A-Za-z0-9_\-\u4e00-\u9fa5]{1,24}?)\s*(?:为)?(?:维度|分组)",
            r"(?:按|按照)\s*([A-Za-z0-9_\-\u4e00-\u9fa5]{1,24}?)(?:高低|从高到低|从低到高)",
        ]
        for p in patterns:
            m = re.search(p, text)
            if m:
                return str(m.group(1) or "").strip().strip("的")
        return ""

    @staticmethod
    def _is_followup_sort_list_request(instruction: str) -> bool:
        text = (instruction or "").strip().replace(" ", "")
        if not text:
            return False
        has_sort_signal = any(x in text for x in ("高低", "排序", "从高到低", "从低到高", "降序", "升序"))
        has_list_signal = any(x in text for x in ("列出", "清单", "列表"))
        return has_sort_signal or has_list_signal

    @staticmethod
    def _parse_followup_sort_desc(instruction: str) -> bool:
        text = (instruction or "").strip().replace(" ", "")
        if any(x in text for x in ("从低到高", "升序", "由低到高", "小到大")):
            return False
        # 默认高到低（降序）
        return True

    @staticmethod
    def _extract_followup_top_n(instruction: str, default_n: int = 20) -> int:
        text = (instruction or "").strip().lower().replace(" ", "")
        if not text:
            return default_n
        patterns = [
            r"top(\d{1,3})",
            r"前(\d{1,3})(?:条|个|项|名)?",
            r"(\d{1,3})(?:条|个|项|名)",
        ]
        for p in patterns:
            m = re.search(p, text)
            if not m:
                continue
            try:
                n = int(m.group(1))
            except Exception:
                continue
            if n > 0:
                return max(1, min(n, 100))
        return default_n

    @staticmethod
    def _is_generic_followup_keyword(token: str) -> bool:
        t = str(token or "").strip().lower()
        if not t:
            return False
        generic = {
            "清单", "列表", "列出", "排序", "排名", "高低", "从高到低", "从低到高",
            "top", "list", "rank", "ranking",
        }
        return t in generic

    @staticmethod
    def _has_new_menu_signal(instruction: str, available_menus: list[dict[str, Any]]) -> bool:
        """Detect whether user explicitly asks to switch/query another menu."""
        text = (instruction or "").strip()
        if not text:
            return False
        switch_signals = ("换个菜单", "切换到", "改查", "换成", "查一下", "帮我查")
        if any(s in text for s in switch_signals):
            return True
        for m in available_menus or []:
            menu_name = str(m.get("menuName") or "").strip()
            if menu_name and menu_name in text:
                return True
        return False

    @staticmethod
    def _extract_rows_from_previous_menus(previous_menus: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
        rows: list[dict[str, Any]] = []
        menu_name = ""
        for m in previous_menus:
            r = m.get("rows") if isinstance(m, dict) else None
            if isinstance(r, list) and r:
                if not menu_name:
                    menu_name = str(m.get("menu") or m.get("keyword") or "")
                for item in r:
                    if isinstance(item, dict):
                        rows.append(item)
                if len(rows) >= 2000:
                    break
        return rows[:2000], menu_name

    @classmethod
    def _pick_dimension_field(cls, rows: list[dict[str, Any]], dim_hint: str) -> str:
        if not rows or not dim_hint:
            return ""
        keys: list[str] = []
        for r in rows[:30]:
            for k in r.keys():
                if k not in keys:
                    keys.append(str(k))
        if not keys:
            return ""
        hint = dim_hint.strip()
        for k in keys:
            if hint == k or hint in k or k in hint:
                return k
        # 归一化再做近似
        def _norm(s: str) -> str:
            return re.sub(r"[\s_\-（）()【】\[\]：:，,。./\\]", "", (s or "").lower())

        by_norm = {_norm(k): k for k in keys}
        nh = _norm(hint)
        if nh in by_norm:
            return by_norm[nh]
        close = difflib.get_close_matches(nh, list(by_norm.keys()), n=1, cutoff=0.6)
        if close:
            return by_norm[close[0]]
        return ""

    @classmethod
    def _analyze_previous_rows_by_dimension(
        cls,
        instruction: str,
        previous_menus: list[dict[str, Any]],
        *,
        system_name: str,
    ) -> AgentResult | None:
        if not cls._is_followup_dimension_analysis_request(instruction):
            return None
        dim_hint = cls._extract_followup_dimension_hint(instruction)
        if not dim_hint:
            return None
        rows, menu_name = cls._extract_rows_from_previous_menus(previous_menus)
        if not rows:
            return None

        dim_field = cls._pick_dimension_field(rows, dim_hint)
        if not dim_field:
            sample_keys = list(rows[0].keys())[:12]
            return AgentResult(
                success=True,
                summary=(
                    f"我已识别到你要按「{dim_hint}」做分析，但在上一轮结果里没找到对应字段。\n"
                    f"请从以下字段里选一个：{', '.join(sample_keys)}"
                ),
                data={"menus": previous_menus, "analysis_mode": "followup_reuse_missing_field", "available_fields": sample_keys},
            )

        def _to_num(v: Any) -> float | None:
            if isinstance(v, (int, float)):
                return float(v)
            s = str(v or "").replace(",", "").replace("，", "").strip()
            if not s:
                return None
            if s.endswith("%"):
                s = s[:-1]
            try:
                return float(s)
            except Exception:
                return None

        all_keys: list[str] = []
        for r in rows[:40]:
            for k in r.keys():
                key = str(k)
                if key not in all_keys:
                    all_keys.append(key)

        amount_field = ""
        best_amount_score = -1
        for c in all_keys:
            if not any(x in c for x in ("金额", "合同额", "收款额", "开票额", "阶段金额", "收入")):
                continue
            score = 0
            if "阶段金额" in c:
                score += 100
            if "开票金额" in c:
                score += 90
            if "收入金额" in c:
                score += 80
            if "收款金额" in c:
                score += 70
            valid = 0
            non_zero = 0
            for r in rows[:80]:
                n = _to_num((r or {}).get(c))
                if n is None:
                    continue
                valid += 1
                if abs(n) > 1e-9:
                    non_zero += 1
            if valid <= 0:
                continue
            score += valid * 3 + non_zero
            if score > best_amount_score:
                best_amount_score = score
                amount_field = c

        # 续问分析支持：按当前指令对上一轮结果做轻量过滤（不重查菜单）
        analysis_rows = list(rows)
        filter_notes: list[str] = []
        status_field = next((k for k in all_keys if "状态" in k), "")
        status_terms = [x for x in ("未开票", "待开票", "已开票", "已申请", "已收款", "已完成", "进行中") if x in instruction]
        if status_field and status_terms:
            before = len(analysis_rows)
            analysis_rows = [r for r in analysis_rows if any(t in str((r or {}).get(status_field, "") or "") for t in status_terms)]
            filter_notes.append(f"{status_field}包含 {'/'.join(status_terms)}（{before}->{len(analysis_rows)}）")

        biz_field = next((k for k in all_keys if "业务线" in k), "")
        if biz_field and "aPaaS业务线" in instruction:
            before = len(analysis_rows)
            analysis_rows = [r for r in analysis_rows if "aPaaS业务线" in str((r or {}).get(biz_field, "") or "")]
            filter_notes.append(f"{biz_field}包含 aPaaS业务线（{before}->{len(analysis_rows)}）")
        elif biz_field and "iPaaS业务线" in instruction:
            before = len(analysis_rows)
            analysis_rows = [r for r in analysis_rows if "iPaaS业务线" in str((r or {}).get(biz_field, "") or "")]
            filter_notes.append(f"{biz_field}包含 iPaaS业务线（{before}->{len(analysis_rows)}）")

        if not analysis_rows:
            return AgentResult(
                success=True,
                summary=(
                    "已识别为基于上一轮结果的续问分析，但应用当前筛选条件后没有命中数据。\n"
                    f"数据来源菜单：`{menu_name or '上一轮结果'}`\n"
                    f"筛选条件：{'；'.join(filter_notes) if filter_notes else '（无）'}\n"
                    "你可以放宽条件后再试，例如：按客户名称分析、按负责人分析金额Top10。"
                ),
                data={
                    "menus": previous_menus,
                    "analysis_mode": "followup_reuse_rows_empty_after_filter",
                    "dimension_field": dim_field,
                    "filters": filter_notes,
                    "rows": [],
                },
            )

        # 跟进请求：按某字段高低列出清单（复用上一轮结果，不重查菜单）
        if cls._is_followup_sort_list_request(instruction):
            sort_field = dim_field
            if amount_field and any(x in instruction for x in ("金额", "总额", "合计", "开票额", "收入", "收款", "高低", "排序", "top")):
                sort_field = amount_field
            sortable: list[tuple[float, dict[str, Any]]] = []
            for r in analysis_rows:
                n = _to_num(r.get(sort_field))
                if n is None:
                    continue
                sortable.append((n, r))

            if sortable:
                desc = cls._parse_followup_sort_desc(instruction)
                sortable.sort(key=lambda x: x[0], reverse=desc)
                top_n = cls._extract_followup_top_n(instruction, default_n=20)
                sorted_rows = [item[1] for item in sortable[:top_n]]
                table_rows: list[dict[str, Any]] = []
                for r in sorted_rows:
                    clean = {str(k): v for k, v in r.items() if not str(k).startswith("__")}
                    table_rows.append(clean)
                columns = list(table_rows[0].keys()) if table_rows else [dim_field]
                order_text = "从高到低" if desc else "从低到高"
                return AgentResult(
                    success=True,
                    summary=(
                        f"已基于上一轮查询结果直接排序列清单（未重新查询菜单）。\n"
                        f"数据来源菜单：`{menu_name or '上一轮结果'}`\n"
                        f"排序字段：`{sort_field}`（{order_text}）\n"
                        f"样本行数：{len(analysis_rows)}，可排序命中：{len(sortable)}\n"
                        f"筛选条件：{'；'.join(filter_notes) if filter_notes else '（无）'}\n\n"
                        f"{to_markdown_table(table_rows[:20], columns)}"
                    ),
                    data={
                        "menus": previous_menus,
                        "analysis_mode": "followup_reuse_rows_sort",
                        "dimension_field": sort_field,
                        "rows": table_rows,
                        "filters": filter_notes,
                        "sort_order": "desc" if desc else "asc",
                    },
                    charts=[create_table_chart(title=f"{sort_field}排序清单", columns=columns, rows=[[r.get(c, "") for c in columns] for r in table_rows[:50]])],
                )

        counter: dict[str, int] = {}
        amount_sum: dict[str, float] = {}
        for r in analysis_rows:
            key = str(r.get(dim_field, "") or "（空）").strip() or "（空）"
            counter[key] = counter.get(key, 0) + 1
            if amount_field:
                val = _to_num(r.get(amount_field))
                if val is None:
                    val = 0.0
                amount_sum[key] = amount_sum.get(key, 0.0) + val

        wants_amount_rank = bool(amount_field) and any(
            x in instruction for x in ("金额", "总额", "合计", "开票额", "收入", "收款", "大到小", "高到低")
        )
        wants_ratio = any(x in instruction for x in ("占比", "比例"))
        desc = cls._parse_followup_sort_desc(instruction)
        ranked = sorted(
            counter.items(),
            key=(lambda x: amount_sum.get(x[0], 0.0) if wants_amount_rank else x[1]),
            reverse=desc,
        )
        top_n = cls._extract_followup_top_n(instruction, default_n=20)
        table_rows: list[dict[str, Any]] = []
        total_rows = max(len(analysis_rows), 1)
        for k, cnt in ranked[:top_n]:
            row = {dim_field: k, "数量": cnt}
            if amount_field:
                row[f"{amount_field}汇总"] = round(amount_sum.get(k, 0.0), 2)
            if wants_ratio:
                row["占比"] = f"{(cnt * 100.0 / total_rows):.2f}%"
            table_rows.append(row)

        cols = list(table_rows[0].keys()) if table_rows else [dim_field, "数量"]
        summary = (
            f"已基于上一轮查询结果直接分析（未重新查询菜单）。\n"
            f"数据来源菜单：`{menu_name or '上一轮结果'}`\n"
            f"分析维度：`{dim_field}`\n"
            f"样本行数：{len(analysis_rows)}\n"
            f"筛选条件：{'；'.join(filter_notes) if filter_notes else '（无）'}\n"
            f"排序依据：{'金额汇总' if wants_amount_rank else '数量'}（{'降序' if desc else '升序'}）\n"
            f"你可以继续对话：例如“按{dim_field}看未开票金额Top10”或“只看已开票按{dim_field}占比”。\n\n"
            f"{to_markdown_table(table_rows[:20], cols)}"
        )
        return AgentResult(
            success=True,
            summary=summary,
            data={
                "menus": previous_menus,
                "analysis_mode": "followup_reuse_rows",
                "dimension_field": dim_field,
                "filters": filter_notes,
                "rows": table_rows,
            },
            charts=[create_table_chart(title=f"{dim_field}分组统计", columns=cols, rows=[[r.get(c, "") for c in cols] for r in table_rows[:50]])],
        )

    @staticmethod
    def _apply_allowed_menu_scope(
            all_menus: list[Any],
            allowed_menus: list[dict[str, Any]] | None,
        ) -> list[dict[str, Any]]:
        return apply_allowed_menu_scope(all_menus, allowed_menus)

    @staticmethod
    def _is_menu_confirmation_needed(
            instruction: str,
            explicit_menu: str,
            resolved: list[tuple[str, dict[str, Any]]],
            suggestions: dict[str, list[str]],
        ) -> bool:
        return is_menu_confirmation_needed(instruction, explicit_menu, resolved, suggestions)

    @staticmethod
    def _build_menu_confirmation_text(
            explicit_menu: str,
            requested_keywords: list[str],
            resolved: list[tuple[str, dict[str, Any]]],
            suggestions: dict[str, list[str]],
            available_menus: list[dict[str, Any]],
        ) -> str:
        return build_menu_confirmation_text(explicit_menu, requested_keywords, resolved, suggestions, available_menus)

    @classmethod
    def _should_skip_menu_confirmation(
            cls,
            instruction: str,
            resolved: list[tuple[str, dict[str, Any]]],
        ) -> bool:
        """开票月度查询命中项目收入菜单时，不再二次确认菜单。"""
        if not resolved:
            return False
        if not cls._is_invoice_plan_question(instruction):
            return False
        return any("项目收入" in str((m or {}).get("menuName") or "") for _, m in resolved)

    def get_capabilities(self) -> list[AgentCapability]:
        systems = _get_apaas_systems()
        base_keywords = ["aPaaS", "低代码", "得帆", "definesys", "表单", "业务数据"]

        if not systems:
            return [AgentCapability(
                name="aPaaS 数据查询",
                description="通过 API 直连得帆云 aPaaS 低代码平台（当前未配置系统）",
                input_types=["text"], output_types=["data", "table", "chart"],
                keywords=base_keywords, priority=10,
            )]

        caps = []
        all_kw = list(base_keywords)
        for sid, cfg in systems.items():
            desc = cfg.get("description", "")
            sys_kw = [sid, "aPaaS"]
            if desc:
                sys_kw.extend([w for w in desc.replace("，", " ").replace("、", " ").split() if len(w) >= 2])
            all_kw.extend(sys_kw)

            caps.append(AgentCapability(
                name=f"aPaaS:{sid}",
                description=f"直连「{sid}」aPaaS 系统查询业务数据。{desc}",
                input_types=["text"], output_types=["data", "table", "chart"],
                keywords=sys_kw, priority=12,  # 比 browser_agent 更高优先级
            ))

        sys_names = ", ".join(systems.keys())
        caps.insert(0, AgentCapability(
            name="aPaaS 数据查询",
            description=f"通过 API 直连得帆云 aPaaS 系统查询业务数据。已配置: {sys_names}。支持菜单发现、表单查询、字段映射、数据分析。",
            input_types=["text"], output_types=["data", "table", "chart"],
            keywords=list(set(all_kw)), priority=12,
        ))
        return caps

    async def execute(self, task: AgentTask) -> AgentResult:
        started = time.time()
        result = await super().execute(task)
        ident = self._resolve_mars_identity(task)
        trace_id = str((task.parameters or {}).get("_trace_id") or task.trace_id or "").strip()
        menu_name = str((result.metadata or {}).get("menu_name") or "")
        skill_id = str((result.metadata or {}).get("skill_id") or "")
        system_id = str((result.metadata or {}).get("system_id") or (task.parameters or {}).get("system_id") or "")
        operation = str((result.metadata or {}).get("operation") or (task.parameters or {}).get("_apaas_operation") or "query")
        outcome = "success" if result.success else ("denied" if str(result.error_code or "").startswith("APAAS_DENIED") else "failed")
        binding = task.context.get("apaas_binding") if isinstance(task.context, dict) else None
        apaas_user_id = str((binding or {}).get("apaas_user_id") or (result.metadata or {}).get("apaas_user_id") or "")
        elapsed_ms = int((time.time() - started) * 1000)
        record_apaas_call(
            trace_id=trace_id,
            mars_user_id=ident.get("mars_user_id", ""),
            apaas_user_id=apaas_user_id,
            system_id=system_id,
            menu_name=menu_name,
            skill_id=skill_id,
            operation=operation,
            result=outcome,
            error_code=str(result.error_code or ""),
            elapsed_ms=elapsed_ms,
        )
        apaas_audit_store.add(
            {
                "trace_id": trace_id,
                "tenant_id": "default",
                "mars_user_id": ident.get("mars_user_id", ""),
                "apaas_user_id": apaas_user_id,
                "system_id": system_id,
                "menu_name": menu_name,
                "skill_id": skill_id,
                "operation": operation,
                "result": outcome,
                "error_code": str(result.error_code or ""),
                "elapsed_ms": elapsed_ms,
                "metadata": result.metadata or {},
            }
        )
        return result

    async def _execute(self, task: AgentTask) -> AgentResult:
        instruction = task.instruction
        params = task.parameters

        # ── 菜单确认续接：上一轮返回了 clarification_required，当前消息是用户的菜单确认回复 ──
        _pending_clarification = bool((task.context or {}).get("pending_clarification"))
        _original_query = str((task.context or {}).get("original_query") or "").strip()
        _confirmed_menu = ""
        if _pending_clarification and _original_query:
            # 当前 instruction 是用户回复的菜单名（如"项目收入管理"）
            # 用原始查询替换 instruction，并把用户的回复当作显式菜单
            _confirmed_menu = self._extract_effective_user_request(instruction).strip()
            instruction = _original_query
            logger.info(
                "apaas_clarification_continuation",
                confirmed_menu=_confirmed_menu,
                original_query=_original_query[:100],
            )

        # 实例配置：按 bound_apaas 限制可操作系统（与 db_agent/browse_agent/mcp_agent 语义一致）
        instance_config = params.get("instance_config") or {}
        bound_apaas = instance_config.get("bound_apaas")
        if bound_apaas is not None and len(bound_apaas) == 0:
            return AgentResult(
                success=False,
                error="该智能体未绑定任何 aPaaS 系统，请在配置中至少选择一个 aPaaS 系统",
            )
        bound_apaas = list(bound_apaas or [])

        all_systems = _get_apaas_systems()
        systems = dict(all_systems)
        if bound_apaas:
            systems = {sid: cfg for sid, cfg in systems.items() if sid in bound_apaas}
            if not systems:
                logger.warning(
                    "apaas_agent_bound_no_available_systems",
                    bound_apaas=bound_apaas,
                    available_system_ids=list(all_systems.keys())[:20],
                )
                available_ids = list(all_systems.keys())
                hint = (
                    "请到「配置 → 能力接入 → aPaaS 系统」确认：① 已添加对应系统；② 该系统的「启用」已勾选。"
                    "保存智能体后请刷新配置页，确认「绑定 aPaaS」中仍勾选得帆-OA。"
                )
                return AgentResult(
                    success=False,
                    error=f"该智能体实例未绑定可用的 aPaaS 系统，或所选系统未就绪。实例绑定 id：{bound_apaas}；当前能力接入中已启用的系统 id：{available_ids}。{hint}",
                )
        if not systems:
            return AgentResult(success=False, error="没有配置任何 aPaaS 系统")

        # 口径守卫：规划/用户意图与执行层（指令及后续筛选）在关键口径上一致
        plan_terms = params.get(SEMANTIC_GUARD_PARAM) or []
        if plan_terms:
            guard_cfg = get_semantic_guard_config()
            if guard_cfg.get("enabled", True):
                execution_text = instruction or ""
                ok, drift_msgs = check_execution_consistency(plan_terms, execution_text, execution_type="apaas")
                if not ok:
                    if guard_cfg.get("reject_on_drift", False):
                        return AgentResult(
                            success=False,
                            error="；".join(drift_msgs[:3]) if drift_msgs else "查询语义偏移：执行与规划口径不一致，已拒绝执行。",
                        )
                    logger.warning("apaas_agent_semantic_guard_drift", drift_messages=drift_msgs, instruction_preview=instruction[:200])

        # 选择系统：优先用参数指定，否则根据用户指令智能匹配
        system_id = params.get("system_id", "")
        if bound_apaas and system_id and system_id not in bound_apaas:
            return AgentResult(
                success=False,
                error=f"该智能体实例未绑定 aPaaS 系统 {system_id}，仅可操作已绑定的 aPaaS 系统",
            )
        config = systems.get(system_id)
        effective_instruction = self._extract_effective_user_request(instruction)
        invoice_intent = self._is_invoice_plan_question(effective_instruction)
        if not config:
            # 1) 用户自然语言显式点名系统（ID/名称）时优先命中
            picked = self._pick_system_by_explicit_mention(systems, effective_instruction)
            if picked:
                system_id, config = picked
            else:
                # 2) 根据菜单关键词在系统白名单中择优，减少"跑错系统"
                explicit_menu = self._extract_explicit_menu_hint(effective_instruction)
                if explicit_menu:
                    pre_keywords = [explicit_menu]
                elif invoice_intent:
                    pre_keywords = ["项目收入管理"]
                else:
                    pre_keywords = self._guess_menu_keywords_from_instruction(effective_instruction)
                    if not pre_keywords:
                        try:
                            pre_keywords = await self._extract_menu_keywords_llm(effective_instruction)
                        except Exception:
                            pre_keywords = []
                    if not pre_keywords:
                        pre_keywords = [await self._extract_menu_keyword(effective_instruction)]
                    pre_keywords = self._split_keywords(pre_keywords)
                picked = self._pick_system_by_menu_keywords(systems, pre_keywords, instruction=effective_instruction)
                if picked:
                    system_id, config = picked
                else:
                    # 3) 最后回退旧逻辑
                    system_id, config = self._match_system(effective_instruction, systems)

        auth_mode = get_apaas_auth_mode()
        identity = self._resolve_mars_identity(task)
        mars_user_id = identity.get("mars_user_id", "")
        mars_user_login = identity.get("mars_user_login", "")
        binding = None
        if auth_mode in {"hybrid", "sso_only"}:
            if not mars_user_id:
                return AgentResult(
                    success=False,
                    error_code="APAAS_DENIED_MISSING_USER",
                    error="当前会话缺少用户身份，无法执行 aPaaS 查询。",
                    summary="请先登录后再执行 aPaaS 查询。",
                    metadata={"system_id": system_id, "operation": "query"},
                )
            binding_obj = apaas_user_binding_service.get_binding(
                tenant_id="default",
                system_id=system_id,
                mars_user_id=mars_user_id,
            )
            if not binding_obj:
                return AgentResult(
                    success=False,
                    error_code="APAAS_DENIED_BINDING_MISSING",
                    error="当前用户尚未绑定 aPaaS 身份。",
                    summary="你还没有绑定 aPaaS 账号，请联系管理员完成绑定后再试。",
                    metadata={"system_id": system_id, "mars_user_id": mars_user_id, "operation": "query"},
                )
            binding = binding_obj.model_dump()
            task.context = dict(task.context or {})
            task.context["apaas_binding"] = binding
            logger.info(
                "apaas_binding_resolved",
                system_id=system_id,
                mars_user_id=mars_user_id,
                apaas_user_id=str(binding.get("apaas_user_id") or ""),
            )

        try:
            # 1. 创建客户端并登录
            client = _create_client(
                config,
                system_id=system_id,
                mars_user_id=mars_user_id,
                mars_user_login=mars_user_login,
                apaas_user_id=str((binding or {}).get("apaas_user_id") or ""),
                apaas_account=str((binding or {}).get("apaas_user_name") or ""),
            )
            logger.info("apaas_logged_in", system_id=system_id)

            # 2. 菜单关键词：优先用规则提取，必要时再用 LLM（且对"商机、项目收入管理"这类合并关键词做拆分）
            # 注意：这里必须基于"真实用户请求"，不能用拼接后的整段 prompt/skills 文本，
            # 否则会被开场白、预设问题中的"项目收入管理"等词污染路由。
            effective_instruction = self._extract_effective_user_request(instruction)
            # 若规则模板显式指定"仅查询「XXX」菜单"，则强制使用该菜单，避免漂移到相似菜单。
            explicit_menu = self._extract_explicit_menu_hint(effective_instruction)
            # 菜单确认续接：用户在上一轮确认了菜单名，直接使用，跳过二次确认
            if _confirmed_menu and not explicit_menu:
                explicit_menu = _confirmed_menu
            previous_menus = self._extract_previous_apaas_menus(task.context, system_id=system_id)
            last_execution = (task.context or {}).get("last_execution")
            last_apaas_menu = ""
            if (
                isinstance(last_execution, dict)
                and str(last_execution.get("agent_name") or "").strip() == "apaas_agent"
            ):
                last_apaas_menu = str(last_execution.get("menu_name") or "").strip()
            followup_analysis_result = self._analyze_previous_rows_by_dimension(
                effective_instruction,
                previous_menus,
                system_name=(config.get("name", "") or system_id),
            )
            if followup_analysis_result is not None:
                return followup_analysis_result
            open_request = self._is_open_document_request(instruction)
            previous_menu_names = [str(m.get("menu") or "").strip() for m in previous_menus if str(m.get("menu") or "").strip()]
            if explicit_menu:
                menu_keywords = [explicit_menu]
            elif open_request and previous_menu_names:
                menu_keywords = previous_menu_names[:1]
            elif self._is_followup_dimension_analysis_request(instruction) and previous_menu_names:
                menu_keywords = previous_menu_names[:1]
            else:
                menu_keywords = self._guess_menu_keywords_from_instruction(effective_instruction)
            if not menu_keywords:
                try:
                    menu_keywords = await self._extract_menu_keywords_llm(effective_instruction)
                except Exception:
                    menu_keywords = []
            if not menu_keywords:
                # 最后兜底：沿用旧逻辑（单关键词）
                menu_keywords = [await self._extract_menu_keyword(effective_instruction)]
            menu_keywords = self._split_keywords(menu_keywords)
            # 月度预计开票/开票清单：固定落在「项目收入管理」，避免无谓多菜单查询扩大失败概率
            # 但如果显式给了菜单名，以显式菜单为准。
            if invoice_intent and not explicit_menu:
                menu_keywords = ["项目收入管理"]

            # 3. 菜单解析（一次性取菜单树，避免多次请求）
            all_menus = self._cache_get(self._menus_cache, system_id, ttl_sec=600)
            if not all_menus:
                all_menus = client.get_menus()
                self._cache_put(self._menus_cache, system_id, all_menus)
            allowed_menus = list(config.get("allowed_menus") or [])
            scoped_menus = self._apply_allowed_menu_scope(all_menus, allowed_menus)

            # ── 实例级菜单绑定：进一步缩小菜单搜索空间 ──
            bound_apaas_menus = (instance_config.get("bound_apaas_menus") or {})
            instance_menu_names = bound_apaas_menus.get(system_id) if isinstance(bound_apaas_menus, dict) else None
            if instance_menu_names and isinstance(instance_menu_names, list):
                instance_menu_set = set(str(n).strip() for n in instance_menu_names if str(n).strip())
                if instance_menu_set:
                    scoped_menus = [
                        m for m in scoped_menus
                        if str(m.get("menuName") or "").strip() in instance_menu_set
                    ]
                    logger.info(
                        "apaas_instance_menu_filter",
                        system_id=system_id,
                        bound_count=len(instance_menu_set),
                        scoped_count=len(scoped_menus),
                    )

            # ── Skill 匹配：根据用户意图选择执行路径 ──
            matched_skill = self._match_skill_from_instruction(
                instruction, scoped_menus, config.get("name", "") or system_id, instance_config,
            )
            effective_instruction = self._extract_effective_user_request(instruction)
            if matched_skill:
                logger.info(
                    "apaas_skill_matched",
                    skill_id=matched_skill.get("id"),
                    skill_name=matched_skill.get("name"),
                    category=matched_skill.get("category"),
                    routing_explain=matched_skill.get("_routing_explain"),
                )
            recent_months = extract_recent_months_hint(effective_instruction)
            use_recent_todo_window = bool(recent_months and any(k in effective_instruction for k in ("工单", "待办")))
            if matched_skill and str(matched_skill.get("id") or "").lower().endswith("_todo_recent_month_stats"):
                use_recent_todo_window = True
                if not recent_months:
                    recent_months = 3

            if (
                (not explicit_menu)
                and last_apaas_menu
                and not self._has_new_menu_signal(effective_instruction, scoped_menus)
            ):
                menu_keywords = [last_apaas_menu]
            if allowed_menus and not scoped_menus:
                return AgentResult(
                    success=False,
                    error_code="APAAS_MENU_SCOPE_EMPTY",
                    error="该系统已配置菜单白名单，但当前无法解析到可用菜单，请先刷新接入菜单配置。",
                    summary="该系统的接入菜单白名单为空或已失效，请到「能力接入 > aPaaS系统」重新拉取并勾选菜单后重试。",
                    metadata={"system_id": system_id, "allowed_menu_count": len(allowed_menus)},
                )

            # 句内已明确命中唯一菜单名时，直接按该菜单执行，避免多余澄清
            if not explicit_menu:
                mentioned = []
                text_raw = str(effective_instruction or "")
                for m in scoped_menus:
                    mn = str(m.get("menuName") or "").strip()
                    if mn and mn in text_raw and mn not in mentioned:
                        mentioned.append(mn)
                if len(mentioned) == 1:
                    explicit_menu = mentioned[0]
                    menu_keywords = [explicit_menu]

            # 用户可能在澄清后仅回复菜单名（如"工单"），这里将其视为显式菜单，避免重复追问。
            if not explicit_menu:
                direct_menu = self._extract_direct_menu_reply(effective_instruction, scoped_menus)
                if direct_menu:
                    explicit_menu = direct_menu
                    menu_keywords = [direct_menu]

            resolved, missing, suggestions = self._resolve_menus_from_keywords(
                scoped_menus,
                menu_keywords,
                preferred_menu_names=previous_menu_names,
            )
            # 跟进兜底：若仅命中"清单/排序"等泛词导致菜单解析失败，则回退上一轮菜单继续执行。
            if (
                not resolved
                and previous_menu_names
                and menu_keywords
                and all(self._is_generic_followup_keyword(k) for k in menu_keywords)
            ):
                fallback_menu = previous_menu_names[0]
                menu_keywords = [fallback_menu]
                resolved, missing, suggestions = self._resolve_menus_from_keywords(
                    scoped_menus,
                    menu_keywords,
                    preferred_menu_names=previous_menu_names,
                )
            # 进一步兜底：上一轮菜单名存在但 previous_menus 为空时，仍沿用上一轮菜单。
            if (
                not resolved
                and last_apaas_menu
                and menu_keywords
                and all(self._is_generic_followup_keyword(k) for k in menu_keywords)
            ):
                menu_keywords = [last_apaas_menu]
                resolved, missing, suggestions = self._resolve_menus_from_keywords(
                    scoped_menus,
                    menu_keywords,
                    preferred_menu_names=previous_menu_names,
                )
            preflight_ok, preflight_msg = self._preflight_check(
                scoped_menus=scoped_menus,
                resolved=resolved,
                menu_keywords=menu_keywords,
            )
            if not preflight_ok:
                return AgentResult(
                    success=False,
                    error_code="APAAS_MENU_PREFLIGHT_FAILED",
                    error=preflight_msg,
                    summary=preflight_msg,
                    data={
                        "requested_keywords": menu_keywords,
                        "resolved": [{"keyword": kw, "menuName": m.get("menuName", "")} for kw, m in resolved],
                    },
                    metadata={"system_id": system_id, "preflight_check": "failed"},
                )

            crud_intent = self._detect_crud_intent(effective_instruction)
            task.parameters = dict(task.parameters or {})
            task.parameters["_apaas_operation"] = crud_intent or "query"
            if auth_mode in {"hybrid", "sso_only"}:
                perm_ok, perm_msg = preflight_permission_check(
                    binding=binding,
                    resolved_menus=resolved,
                    operation=crud_intent or "query",
                )
                if not perm_ok:
                    return AgentResult(
                        success=False,
                        error_code="APAAS_DENIED_PERMISSION",
                        error=perm_msg,
                        summary=perm_msg,
                        metadata={
                            "system_id": system_id,
                            "mars_user_id": mars_user_id,
                            "apaas_user_id": str((binding or {}).get("apaas_user_id") or ""),
                            "operation": crud_intent or "query",
                        },
                    )

            skip_menu_confirmation = self._should_skip_menu_confirmation(effective_instruction, resolved)
            if open_request and previous_menu_names and resolved:
                pass
            elif (not skip_menu_confirmation) and self._is_menu_confirmation_needed(
                instruction=effective_instruction,
                explicit_menu=explicit_menu,
                resolved=resolved,
                suggestions=suggestions,
            ):
                summary = self._build_menu_confirmation_text(
                    explicit_menu=explicit_menu,
                    requested_keywords=menu_keywords,
                    resolved=resolved,
                    suggestions=suggestions,
                    available_menus=scoped_menus,
                )
                return AgentResult(
                    success=True,
                    summary=summary,
                    data={
                        "clarification_required": True,
                        "requested_keywords": menu_keywords,
                        "resolved": [{"keyword": kw, "menuName": m.get("menuName", "")} for kw, m in resolved],
                        "suggestions": suggestions,
                    },
                    metadata={
                        "clarification_required": True,
                        "system_id": system_id,
                    },
                )

            # 3.5 "如何查询/怎么查"类说明请求：不做真实大查询，直接给出可执行路径（并返回菜单表格图用于验证 charts 序列化链路）
            if self._is_howto_query(effective_instruction):
                menu_rows: list[list[Any]] = []
                for kw, m in resolved[:10]:
                    menu_rows.append([
                        kw,
                        m.get("menuName", ""),
                        (m.get("menuType") or "").upper(),
                        m.get("formId") or "",
                        m.get("id") or "",
                    ])
                if not menu_rows and suggestions:
                    for kw, items in suggestions.items():
                        for s in items[:3]:
                            menu_rows.append([
                                kw,
                                s.get("menuName", ""),
                                (s.get("menuType") or "").upper(),
                                s.get("formId") or "",
                                s.get("id") or "",
                            ])

                sys_name = config.get("name", "") or system_id
                year_hint = date.today().year
                chosen = resolved[0][1].get("menuName", "") if resolved else ""
                missing_text = "、".join(missing[:5]) if missing else ""

                summary_lines = [
                    f"系统：{sys_name}",
                    "",
                    "这次请求属于「如何查询/怎么查」说明类问题：我不会拉取 2000 行数据，也不会做真实查询；我会给你可直接在系统里执行的查询路径与筛选口径。",
                    "",
                ]
                if chosen:
                    summary_lines += [
                        f"推荐入口：`{chosen}`",
                        "",
                    ]
                if missing_text:
                    summary_lines += [
                        f"未命中的关键词：{missing_text}",
                        "你可以把系统左侧菜单里看到的准确菜单名复制给我，我会用精确匹配重新给出路径。",
                        "",
                    ]
                summary_lines += [
                    "建议筛选口径（常用）：",
                    f"- 年度：今年={year_hint}（用「开票日期/预计开票日期/收款日期」等字段做区间）",
                    "- 业务线：`所属业务线 = aPaaS业务线`（如字段存在）",
                    "- 状态：只看「已开票/已收款/已确认」或按阶段汇总（按你们财务口径）",
                    "",
                    "如果你要我直接出今年收入/收款分析：请补充你们系统里对应字段名（例如：收款金额、收款日期、回款状态、合同金额、阶段金额），我会按字段做可复现的统计与图表。",
                ]

                charts: list[Any] = []
                if menu_rows:
                    charts.append(
                        create_table_chart(
                            title="匹配到的菜单（预览）",
                            columns=["keyword", "menuName", "menuType", "formId", "menuId"],
                            rows=menu_rows,
                        )
                    )

                return AgentResult(
                    success=True,
                    data={
                        "system_name": sys_name,
                        "requested_keywords": menu_keywords,
                        "resolved": [{"keyword": kw, "menuName": m.get("menuName", ""), "menuType": m.get("menuType", "")} for kw, m in resolved],
                        "missing_keywords": missing,
                        "suggestions": suggestions,
                    },
                    summary="\n".join(summary_lines),
                    charts=charts,
                    metadata={
                        "system_id": system_id,
                        "system_name": sys_name,
                        "mode": "howto",
                    },
                )

            # 4. 查询与分析（支持多菜单）
            sys_name = config.get("name", "") or system_id

            # ── CUD 意图拦截：非查询操作 → 直接通过 API 执行 ──
            if crud_intent == "query" and matched_skill and str(matched_skill.get("operation_mode") or "") == "write":
                return AgentResult(
                    success=False,
                    error_code="APAAS_DENIED_POLICY",
                    error="查询请求被写操作技能拦截，已阻断执行。",
                    summary="这是查询类请求，我已阻断写操作技能执行。请改为查询技能后重试。",
                    metadata={"system_id": system_id, "skill_id": matched_skill.get("id"), "operation": "query"},
                )
            conditional_create_after_query = self._is_conditional_create_after_query(effective_instruction)
            customer_hint = self._extract_customer_name_hint(effective_instruction)

            # ── 待办审批动作：单条/批量同意与驳回 ──
            if crud_intent in ("approve", "reject") and resolved:
                todo_candidates = [
                    m for _, m in resolved
                    if str(m.get("menuType") or "").upper() in self.TODO_MENU_TYPES and m.get("id")
                ]
                if not todo_candidates:
                    return AgentResult(
                        success=False,
                        error_code="APAAS_TODO_MENU_MISSING",
                        error="当前请求是审批动作，但未命中待办菜单。",
                        summary="请先选择待办菜单（如：我的待办/我的待阅）再执行同意或驳回。",
                        metadata={"system_id": system_id, "crud_intent": crud_intent},
                    )

                target_menu = todo_candidates[0]
                target_menu_name = str(target_menu.get("menuName") or "待办")
                menu_id = str(target_menu.get("id") or "")
                try:
                    todo_page = client.query_todo_data(menu_id=menu_id, page=1, page_size=200)
                    raw_rows = list(todo_page.get("table") or [])
                except Exception as e:  # noqa: BLE001
                    return AgentResult(
                        success=False,
                        error_code="APAAS_TODO_QUERY_FAILED",
                        error=f"读取待办失败: {e}",
                        summary=f"读取「{target_menu_name}」待办失败，请稍后重试。",
                        metadata={"system_id": system_id, "crud_intent": crud_intent, "menu_name": target_menu_name},
                    )

                if not raw_rows:
                    return AgentResult(
                        success=True,
                        summary=f"「{target_menu_name}」当前没有可处理待办。",
                        data={"crud_intent": crud_intent, "menu_name": target_menu_name, "target_count": 0},
                        metadata={"system_id": system_id, "crud_intent": crud_intent},
                    )

                selected_rows = select_todo_target_rows(raw_rows, effective_instruction)
                action_args = parse_todo_action_args(effective_instruction)
                normalized_preview = self._normalize_todo_rows(raw_rows[:10], target_menu_name)

                if not selected_rows:
                    preview_lines = []
                    for i, row in enumerate(normalized_preview[:8], start=1):
                        title = str(row.get("标题") or row.get("单据标题") or row.get("流程标题") or f"待办{i}")
                        status = str(row.get("状态") or "")
                        preview_lines.append(f"{i}. {title}" + (f"（{status}）" if status else ""))
                    action_name = "同意" if crud_intent == "approve" else "驳回"
                    return AgentResult(
                        success=True,
                        summary=(
                            f"已命中「{target_menu_name}」，但还无法确定要{action_name}哪一条待办。\n\n"
                            f"可用示例：\n"
                            f"- 「{action_name}第1条待办」\n"
                            f"- 「批量{action_name}前5条待办」\n"
                            + (f"- 「驳回第1条，理由：资料不完整」\n" if crud_intent == "reject" else "")
                            + "\n当前待办预览：\n"
                            + ("\n".join(preview_lines) if preview_lines else "（暂无可预览待办）")
                        ),
                        data={
                            "crud_intent": crud_intent,
                            "needs_confirm_target": True,
                            "menu_name": target_menu_name,
                            "preview": normalized_preview[:8],
                        },
                        metadata={"system_id": system_id, "crud_intent": crud_intent},
                    )

                if len(selected_rows) > 1 and not any(x in effective_instruction for x in ("确认", "立即执行", "开始执行", "执行")):
                    action_name = "同意" if crud_intent == "approve" else "驳回"
                    targets = self._normalize_todo_rows(selected_rows[:10], target_menu_name)
                    lines = []
                    for i, row in enumerate(targets, start=1):
                        title = str(row.get("标题") or row.get("单据标题") or row.get("流程标题") or f"待办{i}")
                        lines.append(f"{i}. {title}")
                    return AgentResult(
                        success=True,
                        summary=(
                            f"将对 {len(selected_rows)} 条待办执行批量{action_name}。\n"
                            "请回复「确认执行」继续。\n\n"
                            "目标预览：\n" + "\n".join(lines)
                        ),
                        data={
                            "crud_intent": crud_intent,
                            "needs_confirm_batch": True,
                            "menu_name": target_menu_name,
                            "target_count": len(selected_rows),
                            "targets_preview": targets,
                        },
                        metadata={"system_id": system_id, "crud_intent": crud_intent},
                    )

                if crud_intent == "approve":
                    action_result = approve_todo_rows(
                        client, selected_rows,
                        comment=str(action_args.get("reason") or "同意"),
                    )
                else:
                    reject_reason = str(action_args.get("reason") or "").strip() or "驳回"
                    action_result = reject_todo_rows(
                        client, selected_rows,
                        reason=reject_reason,
                    )

                action_name = "同意" if crud_intent == "approve" else "驳回"
                summary_lines = [
                    f"已在「{target_menu_name}」执行{action_name}。",
                    f"目标条数：{action_result.get('total', 0)}",
                    f"成功：{action_result.get('success_count', 0)}",
                    f"失败：{action_result.get('failed_count', 0)}",
                ]
                failed = list(action_result.get("items_failed") or [])
                if failed:
                    summary_lines.append("")
                    summary_lines.append("失败明细（前5条）：")
                    for x in failed[:5]:
                        summary_lines.append(f"- {x.get('title') or x.get('task_id') or '未知待办'}：{x.get('error')}")

                return AgentResult(
                    success=bool(action_result.get("success")),
                    summary="\n".join(summary_lines),
                    data={
                        "crud_intent": crud_intent,
                        "crud_result": "success" if action_result.get("success") else "partial_failed",
                        "menu_name": target_menu_name,
                        "action_result": action_result,
                    },
                    metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": crud_intent},
                )

            if crud_intent in ("create", "update", "delete") and resolved and not conditional_create_after_query:
                target_menu = next((m for _, m in resolved if m.get("formId") and m.get("id")), resolved[0][1])
                target_menu_name = target_menu.get("menuName", "")
                form_id = target_menu.get("formId") or ""
                menu_id = target_menu.get("id") or ""
                skill_label = {"create": "新增", "update": "更新", "delete": "删除"}.get(crud_intent, crud_intent)

                if not form_id:
                    return AgentResult(
                        success=False,
                        error=f"菜单「{target_menu_name}」没有关联表单，无法执行{skill_label}操作",
                    )

                # 获取字段映射
                try:
                    field_map = self._cache_get(self._field_map_cache, form_id, ttl_sec=3600)
                    if not field_map:
                        field_map = client.get_field_mapping(form_id)
                        self._cache_put(self._field_map_cache, form_id, field_map)
                except Exception as e:
                    return AgentResult(
                        success=False,
                        error=f"获取表单字段失败: {e}",
                    )

                field_names = list(field_map.values())[:30]
                skill_info = matched_skill or {}
                system_url = str(config.get("url") or "")
                apaas_token = getattr(client, "token", "")

                # 从用户指令中提取字段值
                prefill = extract_prefill_fields(instruction, field_map)

                # ── CREATE: 直接通过 API 新增记录 ──
                if crud_intent == "create":
                    if not prefill:
                        # 没有提取到任何字段值 → 用 LLM 从自然语言中提取
                        prefill = await self._llm_extract_fields(instruction, field_names)

                    if not prefill:
                        # 仍然没有字段值 → 回退到 iframe 方式
                        page_url = build_apaas_sso_url(
                            system_url=system_url, token=apaas_token,
                            app_id=client.app_id, form_id=form_id,
                            menu_id=menu_id, menu_name=target_menu_name,
                            module="insertPage",
                        )
                        summary = (
                            f"已识别到你要在「{target_menu_name}」中新增记录，但未能从描述中提取到字段值。\n\n"
                            f"该表单包含以下字段：{', '.join(field_names[:15])}\n\n"
                            f"你可以：\n"
                            f"1. 重新描述，例如：「新增项目，项目名称：XXX，客户：YYY」\n"
                            f"2. 手动填写 👉 [打开「{target_menu_name}」新增页面]({page_url})"
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={
                                "crud_intent": "create", "system_name": sys_name,
                                "menu_name": target_menu_name, "form_id": form_id,
                                "page_url": page_url, "fields": field_names,
                                "needs_more_info": True,
                            },
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "create"},
                        )

                    # 有字段值 → 直接调 API 创建
                    result = create_form_data(client, form_id, field_map, prefill)
                    if result.get("success"):
                        record = result.get("record") or {}
                        doc_id = str(record.get("documentId") or record.get("id") or "")
                        # 构造详情页 URL
                        detail_url = ""
                        if doc_id:
                            detail_url = build_apaas_sso_url(
                                system_url=system_url, token=apaas_token,
                                app_id=client.app_id, form_id=form_id,
                                menu_id=menu_id, menu_name=target_menu_name,
                                module="pageDetail", document_id=doc_id,
                            )
                        filled_lines = [f"  - {k}：{v}" for k, v in prefill.items()]
                        detail_link = f"\n\n👉 [查看新记录详情]({detail_url})" if detail_url else ""
                        summary = (
                            f"✅ 已在「{target_menu_name}」中成功新增一条记录：\n"
                            + "\n".join(filled_lines)
                            + detail_link
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={
                                "crud_intent": "create", "crud_result": "success",
                                "system_name": sys_name, "menu_name": target_menu_name,
                                "form_id": form_id, "document_id": doc_id,
                                "created_fields": prefill, "detail_url": detail_url,
                            },
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "create"},
                        )
                    else:
                        error_msg = result.get("error", "未知错误")
                        page_url = build_apaas_sso_url(
                            system_url=system_url, token=apaas_token,
                            app_id=client.app_id, form_id=form_id,
                            menu_id=menu_id, menu_name=target_menu_name,
                            module="insertPage",
                        )
                        summary = (
                            f"❌ 通过 API 新增记录失败：{error_msg}\n\n"
                            f"你可以手动操作 👉 [打开「{target_menu_name}」新增页面]({page_url})"
                        )
                        return AgentResult(
                            success=False, error=summary,
                            data={"crud_intent": "create", "crud_result": "failed",
                                  "error_detail": error_msg, "page_url": page_url,
                                  "prefill_fields": prefill},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "create"},
                        )

                # ── UPDATE: 先定位记录，再通过 API 更新 ──
                elif crud_intent == "update":
                    if not prefill:
                        prefill = await self._llm_extract_fields(instruction, field_names)

                    # 从指令中提取搜索关键词（用于定位目标记录）
                    search_field, search_value = self._extract_search_hint(instruction, field_names)

                    if not search_field or not search_value:
                        page_url = build_apaas_sso_url(
                            system_url=system_url, token=apaas_token,
                            app_id=client.app_id, form_id=form_id,
                            menu_id=menu_id, menu_name=target_menu_name,
                            module="listPage",
                        )
                        summary = (
                            f"已识别到你要在「{target_menu_name}」中更新记录，但无法确定要更新哪条记录。\n\n"
                            f"请指明目标记录，例如：「把项目名称为 XXX 的客户改为 YYY」\n\n"
                            f"或手动操作 👉 [打开「{target_menu_name}」]({page_url})"
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={"crud_intent": "update", "needs_more_info": True,
                                  "page_url": page_url, "fields": field_names},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "update"},
                        )

                    # 查找目标记录
                    matches = find_record_by_keyword(
                        client, form_id, menu_id, field_map,
                        search_field=search_field, search_value=search_value,
                    )

                    if not matches:
                        summary = (
                            f"在「{target_menu_name}」中未找到 {search_field} 包含「{search_value}」的记录。\n\n"
                            f"请确认记录名称是否正确，或换个关键词重试。"
                        )
                        return AgentResult(
                            success=False, error=summary,
                            data={"crud_intent": "update", "crud_result": "not_found",
                                  "search_field": search_field, "search_value": search_value},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "update"},
                        )

                    if len(matches) > 1:
                        # 多条匹配 → 让用户确认
                        match_names = []
                        for m in matches[:5]:
                            name = str(m.get(search_field) or next(iter(m.values()), ""))
                            match_names.append(name)
                        summary = (
                            f"在「{target_menu_name}」中找到 {len(matches)} 条匹配记录：\n"
                            + "\n".join(f"  {i+1}. {n}" for i, n in enumerate(match_names))
                            + "\n\n请指明要更新第几条，例如：「更新第1条」"
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={"crud_intent": "update", "needs_confirm": True,
                                  "match_count": len(matches), "matches_preview": match_names},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "update"},
                        )

                    # 唯一匹配 → 执行更新（列表接口可能返回 id 而非 documentId）
                    target_row = matches[0]
                    doc_id = str(target_row.get("documentId") or target_row.get("id") or "")
                    row_id = str(target_row.get("rowId") or target_row.get("id") or "")
                    result = update_form_data(client, form_id, doc_id, row_id, field_map, prefill)
                    if result.get("success"):
                        filled_lines = [f"  - {k} → {v}" for k, v in prefill.items()]
                        detail_url = ""
                        if doc_id:
                            detail_url = build_apaas_sso_url(
                                system_url=system_url, token=apaas_token,
                                app_id=client.app_id, form_id=form_id,
                                menu_id=menu_id, menu_name=target_menu_name,
                                module="pageDetail", document_id=doc_id,
                            )
                        detail_link = f"\n\n👉 [查看更新后的记录]({detail_url})" if detail_url else ""
                        summary = (
                            f"✅ 已更新「{target_menu_name}」中 {search_field}=「{search_value}」的记录：\n"
                            + "\n".join(filled_lines)
                            + detail_link
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={"crud_intent": "update", "crud_result": "success",
                                  "document_id": doc_id, "updated_fields": prefill,
                                  "detail_url": detail_url},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "update"},
                        )
                    else:
                        error_msg = result.get("error", "未知错误")
                        summary = f"❌ 更新记录失败：{error_msg}"
                        return AgentResult(
                            success=False, error=summary,
                            data={"crud_intent": "update", "crud_result": "failed", "error_detail": error_msg},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "update"},
                        )

                # ── DELETE: 先定位记录，确认后通过 API 删除 ──
                else:
                    search_field, search_value = self._extract_search_hint(instruction, field_names)

                    if not search_field or not search_value:
                        page_url = build_apaas_sso_url(
                            system_url=system_url, token=apaas_token,
                            app_id=client.app_id, form_id=form_id,
                            menu_id=menu_id, menu_name=target_menu_name,
                            module="listPage",
                        )
                        summary = (
                            f"已识别到你要在「{target_menu_name}」中删除记录，但无法确定要删除哪条。\n\n"
                            f"请指明目标记录，例如：「删除项目名称为 XXX 的记录」\n\n"
                            f"或手动操作 👉 [打开「{target_menu_name}」]({page_url})"
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={"crud_intent": "delete", "needs_more_info": True,
                                  "page_url": page_url, "fields": field_names},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "delete"},
                        )

                    matches = find_record_by_keyword(
                        client, form_id, menu_id, field_map,
                        search_field=search_field, search_value=search_value,
                    )

                    if not matches:
                        summary = (
                            f"在「{target_menu_name}」中未找到 {search_field} 包含「{search_value}」的记录。"
                        )
                        return AgentResult(
                            success=False, error=summary,
                            data={"crud_intent": "delete", "crud_result": "not_found"},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "delete"},
                        )

                    doc_ids = [str(m.get("documentId") or m.get("id") or "") for m in matches]
                    doc_ids = [x for x in doc_ids if x]
                    if not doc_ids:
                        summary = f"找到匹配记录但缺少 documentId/id，无法执行删除。"
                        return AgentResult(
                            success=False, error=summary,
                            data={"crud_intent": "delete", "crud_result": "failed"},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "delete"},
                        )

                    result = delete_form_data(client, form_id, doc_ids)
                    if result.get("success"):
                        count = result.get("deleted_count", len(doc_ids))
                        summary = (
                            f"✅ 已从「{target_menu_name}」中删除 {count} 条记录"
                            f"（{search_field} 包含「{search_value}」）。\n\n"
                            f"⚠️ 删除操作不可恢复。"
                        )
                        return AgentResult(
                            success=True, summary=summary,
                            data={"crud_intent": "delete", "crud_result": "success",
                                  "deleted_count": count, "deleted_ids": doc_ids},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "delete"},
                        )
                    else:
                        error_msg = result.get("error", "未知错误")
                        summary = f"❌ 删除记录失败：{error_msg}"
                        return AgentResult(
                            success=False, error=summary,
                            data={"crud_intent": "delete", "crud_result": "failed", "error_detail": error_msg},
                            metadata={"system_id": system_id, "system_name": sys_name, "crud_intent": "delete"},
                        )

            max_rows = int(params.get("max_rows") or 10000)
            max_rows_hint = self._extract_max_rows_from_text(instruction)
            if max_rows_hint:
                max_rows = min(max_rows, max_rows_hint)
            invoice_month = self._extract_year_month_hint(effective_instruction)
            invoice_query = self._is_invoice_plan_question(effective_instruction)
            page_size = 100 if invoice_month else 200
            per_menu: list[dict[str, Any]] = []
            all_charts = []
            any_success = False

            # 如果用户提到"今年/本年"，明确为当前年份，帮助过滤器稳定命中
            year_hint = date.today().year
            enriched_instruction = instruction
            if any(x in instruction for x in ("今年", "本年", "当年")) and str(year_hint) not in instruction:
                enriched_instruction = f"{instruction}（今年={year_hint}）"
            # 如果提到了"X月"但未明确年份，默认当前年份（避免 LLM 被历史样本年份误导）
            if invoice_month:
                y, m = invoice_month
                start, end = self._month_range(y, m)
                date_hint = str(params.get("date_field_hint") or "")
                if invoice_query:
                    if "预计" in date_hint:
                        invoice_mode, preferred_date_field, _ = ("planned", "预计开票", "预计开票")
                    elif ("开票" in date_hint) and ("预计" not in date_hint):
                        invoice_mode, preferred_date_field, _ = ("issued", "开票", "已开票")
                    else:
                        invoice_mode, preferred_date_field, _ = detect_invoice_date_preference(enriched_instruction)
                    if str(y) not in enriched_instruction:
                        enriched_instruction = (
                            f"{enriched_instruction}（默认年月={y}-{m:02d}；时间范围={start}~{end}；"
                            f"优先字段={preferred_date_field}日期）"
                        )
                elif str(y) not in enriched_instruction:
                    # 非开票语义：仅补充时间范围，不注入"预计开票"偏置字段。
                    enriched_instruction = f"{enriched_instruction}（默认年月={y}-{m:02d}；时间范围={start}~{end}）"

            for kw, menu in resolved:
                menu_name = menu.get("menuName", "")
                form_id = menu.get("formId") or ""
                menu_id = menu.get("id") or ""
                menu_type = (menu.get("menuType") or "").upper()
                is_todo_menu = menu_type in self.TODO_MENU_TYPES

                # 不可查询的菜单类型直接跳过，避免走表单接口导致整次失败
                if menu_type in ("GROUP",):
                    per_menu.append({
                        "keyword": kw,
                        "menu": menu_name,
                        "menu_type": menu_type,
                        "skipped": "group_menu",
                    })
                    continue
                if menu_type in ("REPORT",):
                    per_menu.append({
                        "keyword": kw,
                        "menu": menu_name,
                        "menu_type": menu_type,
                        "skipped": "report_menu_not_supported_yet",
                    })
                    continue

                if (not form_id and not is_todo_menu) or not menu_id:
                    per_menu.append({
                        "keyword": kw,
                        "menu": menu_name,
                        "menu_type": menu_type,
                        "skipped": "no_form_id_or_menu_id",
                    })
                    continue

                logger.info("apaas_menu_found", keyword=kw, menu=menu_name, form_id=form_id, menu_type=menu_type)
                query_time_budget_sec = int(params.get("query_time_budget_sec") or 120)

                if is_todo_menu:
                    try:
                        if use_recent_todo_window:
                            raw_rows, total, truncated, partial_error = self._query_todo_data_limited(
                                client,
                                menu_id=menu_id,
                                page_size=min(200, max_rows),
                                max_rows=max_rows,
                                max_seconds=max(20, min(query_time_budget_sec, 180)),
                            )
                        else:
                            first = client.query_todo_data(menu_id=menu_id, page=1, page_size=min(100, max_rows))
                            total = int(first.get("total") or 0)
                            raw_rows = list(first.get("table") or [])
                            truncated = total > len(raw_rows) or len(raw_rows) >= max_rows
                            partial_error = ""
                    except Exception as e:
                        err_text = str(e)
                        err_code = "todo_query_failed"
                        if "TODO_API_UNAVAILABLE" in err_text:
                            err_code = "todo_api_unavailable"
                        per_menu.append({
                            "keyword": kw,
                            "menu": menu_name,
                            "menu_type": menu_type,
                            "menu_id": menu_id,
                            "error": f"{err_code}: {err_text}",
                        })
                        continue
                    readable_rows = self._convert_rows_generic(raw_rows)
                    normalized_todo_rows = self._normalize_todo_rows(readable_rows, menu_name)
                    if normalized_todo_rows:
                        readable_rows = normalized_todo_rows
                    readable_rows = self._inject_todo_detail_links(
                        rows=readable_rows,
                        system_url=str(config.get("url") or ""),
                        token=getattr(client, "token", "") or "",
                        app_id=str(client.app_id or ""),
                        menu_id=menu_id,
                        menu_name=menu_name,
                    )
                    fields_list = list(readable_rows[0].keys()) if readable_rows else []
                else:
                    try:
                        field_map = self._cache_get(self._field_map_cache, form_id, ttl_sec=3600)
                        if not field_map:
                            field_map = client.get_field_mapping(form_id)
                            self._cache_put(self._field_map_cache, form_id, field_map)
                    except Exception as e:
                        per_menu.append({
                            "keyword": kw,
                            "menu": menu_name,
                            "menu_type": menu_type,
                            "form_id": form_id,
                            "menu_id": menu_id,
                            "error": f"get_field_mapping_failed: {e}",
                        })
                        continue

                    try:
                        tab_hint = self._extract_tab_hint(instruction, menu_name)
                        raw_rows, total, truncated, partial_error = self._query_form_data_limited(
                            client,
                            form_id,
                            menu_id,
                            page_size=page_size,
                            max_rows=max_rows,
                            max_seconds=max(20, min(query_time_budget_sec, 180)),
                            tab_hint=tab_hint,
                        )
                        logger.info(
                            "apaas_data_fetched",
                            menu=menu_name,
                            total=total,
                            fetched=len(raw_rows),
                            truncated=truncated,
                            partial_error=partial_error or "",
                        )
                    except Exception as e:
                        per_menu.append({
                            "keyword": kw,
                            "menu": menu_name,
                            "menu_type": menu_type,
                            "form_id": form_id,
                            "menu_id": menu_id,
                            "error": f"query_failed: {e}",
                        })
                        continue

                    readable_rows = self._convert_rows(raw_rows, field_map)
                    fields_list = list(field_map.values())
                # 发票/预计开票类月度清单：优先用确定性规则过滤（日期范围 + 业务线），避免纯 LLM 过滤不稳定
                if use_recent_todo_window and recent_months:
                    filtered_rows, filter_desc = self._filter_rows_by_recent_months(readable_rows, recent_months)
                elif is_todo_menu:
                    filtered_rows = readable_rows
                    filter_desc = "无过滤条件，返回全部数据"
                elif invoice_month and invoice_query:
                    y, m = invoice_month
                    date_hint = str(params.get("date_field_hint") or "")
                    if "预计" in date_hint:
                        invoice_mode, prefer_field_contains, _ = ("planned", "预计开票", "预计开票")
                    elif ("开票" in date_hint) and ("预计" not in date_hint):
                        invoice_mode, prefer_field_contains, _ = ("issued", "开票", "已开票")
                    else:
                        invoice_mode, prefer_field_contains, _ = detect_invoice_date_preference(instruction)
                    filtered_rows, filter_desc = self._filter_invoice_plan_rows(
                        rows=readable_rows,
                        year=y,
                        month=m,
                        prefer_field_contains=prefer_field_contains,
                        business_line_hint="aPaaS" if ("aPaaS" in instruction or "业务线" in instruction) else "",
                        invoice_mode=invoice_mode,
                    )
                    # 语义守卫：避免"已开票/预计开票"口径偏移。
                    filtered_rows, guard_desc = self._apply_invoice_semantic_guard(
                        filtered_rows,
                        invoice_mode,
                        instruction=instruction,
                    )
                    if guard_desc:
                        filter_desc = f"{filter_desc}；{guard_desc}" if filter_desc else guard_desc
                else:
                    deterministic = self._apply_deterministic_filters(enriched_instruction, readable_rows)
                    if deterministic is not None:
                        filtered_rows = deterministic["rows"]
                        filter_desc = deterministic["description"]
                        if not filtered_rows and truncated and total > len(raw_rows):
                            expanded_max = min(max(max_rows * 3, total, 3000), 10000)
                            if expanded_max > len(raw_rows):
                                expanded_rows, expanded_total, expanded_truncated, expanded_err = self._query_form_data_limited(
                                    client,
                                    form_id,
                                    menu_id,
                                    page_size=page_size,
                                    max_rows=expanded_max,
                                    max_seconds=max(20, min(query_time_budget_sec, 180)),
                                    tab_hint=tab_hint,
                                )
                                if expanded_rows:
                                    raw_rows = expanded_rows
                                    total = expanded_total
                                    truncated = expanded_truncated
                                    partial_error = expanded_err
                                    readable_rows = self._convert_rows(raw_rows, field_map)
                                    deterministic2 = self._apply_deterministic_filters(enriched_instruction, readable_rows)
                                    if deterministic2 is not None:
                                        filtered_rows = deterministic2["rows"]
                                        filter_desc = deterministic2["description"]
                    else:
                        filter_result = await self._extract_and_apply_filter(
                            enriched_instruction, fields_list, readable_rows
                        )
                        filtered_rows = filter_result["rows"]
                        filter_desc = filter_result["description"]
                    # 客户存在性查询兜底：从用户明确点名的客户名做一次字段值模糊包含匹配。
                    if customer_hint:
                        entity_rows = self._filter_rows_by_entity_hint(filtered_rows, customer_hint)
                        if not entity_rows:
                            entity_rows = self._filter_rows_by_entity_hint(readable_rows, customer_hint)
                        if entity_rows:
                            filtered_rows = entity_rows
                            filter_desc = f"{filter_desc}；客户名包含 {customer_hint}" if filter_desc else f"客户名包含 {customer_hint}"
                        elif filter_desc:
                            filter_desc = f"{filter_desc}；客户名包含 {customer_hint}（未命中）"
                        else:
                            filter_desc = f"客户名包含 {customer_hint}（未命中）"

                charts = []
                if filtered_rows and not (is_todo_menu and is_todo_count_only_request(instruction)):
                    columns = [str(k) for k in filtered_rows[0].keys() if not str(k).startswith("__")]
                    # 按用户意图输出图表，不默认「对比」分析报表
                    chart_intent = ""
                    if any(k in instruction for k in ("排行", "排名", "top", "TOP")):
                        chart_intent = "排行"
                    elif "对比" in instruction:
                        chart_intent = "对比"
                    charts = auto_chart_from_data(menu_name, columns, filtered_rows[:50], chart_intent=chart_intent)
                    charts = self._attach_detail_links_to_charts(
                        charts,
                        rows=filtered_rows[:50],
                        system_url=str(config.get("url") or ""),
                        token=getattr(client, "token", "") or "",
                        app_id=str(client.app_id or ""),
                        form_id=form_id,
                        menu_id=menu_id,
                        menu_name=menu_name,
                    )
                    all_charts.extend(charts or [])

                per_menu.append({
                    "keyword": kw,
                    "menu": menu_name,
                    "menu_type": menu_type,
                    "form_id": form_id,
                    "menu_id": menu_id,
                    "total": total,
                    "fetched": len(raw_rows),
                    "truncated": truncated,
                    "partial_error": partial_error,
                    "filter": filter_desc,
                    "filtered_count": len(filtered_rows),
                    "fields": fields_list,
                    "rows": filtered_rows[: (200 if (invoice_month and self._wants_table_output(instruction)) else 50)],
                    "invoice_mode": (invoice_mode if (invoice_month and invoice_query) else ""),
                })
                any_success = True

            todo_api_unavailable_only = (
                bool(per_menu)
                and all(
                    isinstance(m, dict)
                    and (m.get("menu_type") or "").upper() in self.TODO_MENU_TYPES
                    and "todo_api_unavailable" in str(m.get("error") or "")
                    for m in per_menu
                )
            )

            if todo_api_unavailable_only:
                menu_names = [str(m.get("menu") or "").strip() for m in per_menu if str(m.get("menu") or "").strip()]
                menu_text = "、".join(menu_names[:5]) if menu_names else "待办菜单"
                return AgentResult(
                    success=False,
                    error_code="APAAS_TODO_API_UNAVAILABLE",
                    retryable=False,
                    error="当前 aPaaS 租户未开放待办接口（POST 不支持，GET 回落 HTML），无法通过 API 直接读取待办数据。",
                    summary=(
                        f"已命中菜单：{menu_text}，但该租户的待办接口未开放，当前无法用 API 查询。\n"
                        "建议：\n"
                        "1) 启用浏览器智能体抓取待办列表；\n"
                        "2) 或让 aPaaS 管理员开放待办查询 API 后再接入。"
                    ),
                    data={
                        "system_name": sys_name,
                        "requested_keywords": menu_keywords,
                        "menus": per_menu,
                        "suggestion": "use_browser_agent_for_todo",
                    },
                    metadata={"system_id": system_id, "todo_api_unavailable": True},
                )

            # 5. 生成总结：多菜单合并摘要（缺失项给出候选建议）
            if conditional_create_after_query and customer_hint:
                found_rows: list[dict[str, Any]] = []
                found_menu_name = ""
                for item in per_menu:
                    rows = item.get("rows") or []
                    hit = self._filter_rows_by_entity_hint(rows, customer_hint)
                    if hit:
                        found_rows = hit
                        found_menu_name = str(item.get("menu") or "")
                        break

                if found_rows:
                    lines = [
                        f"已在系统「{sys_name}」的菜单「{found_menu_name or '客户管理'}」中找到客户「{customer_hint}」。",
                        f"命中 {len(found_rows)} 条记录。",
                    ]
                    preview = []
                    for r in found_rows[:5]:
                        name = str(
                            r.get("客户全称")
                            or r.get("客户名称")
                            or r.get("客户简称")
                            or r.get("名称")
                            or ""
                        ).strip()
                        code = str(r.get("客户编号") or r.get("编号") or "").strip()
                        if name or code:
                            preview.append(f"- {name or '（未命名）'}{f'（{code}）' if code else ''}")
                    if preview:
                        lines += ["", "记录预览：", *preview]
                    return AgentResult(
                        success=True,
                        summary="\n".join(lines),
                        data={
                            "system_name": sys_name,
                            "customer_name": customer_hint,
                            "found": True,
                            "menus": per_menu,
                        },
                        charts=all_charts,
                        metadata={
                            "system_id": system_id,
                            "system_name": sys_name,
                            "conditional_create_after_query": True,
                            "customer_name": customer_hint,
                        },
                    )

                target_menu = next((m for _, m in resolved if m.get("formId") and m.get("id")), resolved[0][1] if resolved else {})
                target_menu_name = str(target_menu.get("menuName") or "客户管理")
                target_form_id = str(target_menu.get("formId") or "")
                target_menu_id = str(target_menu.get("id") or "")
                system_url = str(config.get("url") or "")
                apaas_token = getattr(client, "token", "")
                insert_url = ""
                if target_form_id and target_menu_id:
                    insert_url = build_apaas_sso_url(
                        system_url=system_url,
                        token=apaas_token,
                        app_id=client.app_id,
                        form_id=target_form_id,
                        menu_id=target_menu_id,
                        menu_name=target_menu_name,
                        module="insertPage",
                    )

                google_results: list[dict[str, Any]] = []
                google_error = ""
                if any(k in effective_instruction.lower() for k in ("google", "公开信息", "搜索", "检索")):
                    google_results, google_error = await self._google_cse_search_when_missing(
                        f"{customer_hint} 公司 公开信息",
                        trace_id=str((params or {}).get("_trace_id") or ""),
                    )

                lines = [
                    f"在系统「{sys_name}」的「{target_menu_name}」中未找到客户「{customer_hint}」。",
                ]
                if google_results:
                    lines += ["", "已调用 Google MCP 搜索到以下公开信息："]
                    for i, item in enumerate(google_results[:5], start=1):
                        title = item.get("title") or "（无标题）"
                        link = item.get("link") or ""
                        snippet = item.get("snippet") or ""
                        lines.append(f"{i}. [{title}]({link})")
                        if snippet:
                            lines.append(f"   - {snippet[:120]}")
                elif google_error:
                    lines += ["", f"Google MCP 未成功调用：{google_error}"]

                if insert_url:
                    lines += ["", f"👉 可直接录入： [打开「{target_menu_name}」新增页面]({insert_url})"]

                return AgentResult(
                    success=True,
                    summary="\n".join(lines),
                    data={
                        "system_name": sys_name,
                        "customer_name": customer_hint,
                        "found": False,
                        "google_results": google_results,
                        "google_error": google_error,
                        "insert_url": insert_url,
                        "menu_name": target_menu_name,
                        "menus": per_menu,
                    },
                    charts=all_charts,
                    metadata={
                        "system_id": system_id,
                        "system_name": sys_name,
                        "conditional_create_after_query": True,
                        "customer_name": customer_hint,
                    },
                )

            summary = await self._generate_multi_menu_summary(
                enriched_instruction,
                system_name=sys_name,
                per_menu=per_menu,
                missing_keywords=missing,
                suggestions=suggestions,
            )
            open_actions = self._build_open_actions_from_results(
                instruction=instruction,
                system_url=str(config.get("url") or ""),
                per_menu=per_menu,
            )

            # 如果全部失败，返回可执行的"下一步怎么定位菜单/口径"而不是硬失败
            if not any_success:
                return AgentResult(
                    success=False,
                    data={
                        "system_name": sys_name,
                        "requested_keywords": menu_keywords,
                        "resolved": [{"keyword": kw, "menuName": m.get("menuName", ""), "menuType": m.get("menuType", "")} for kw, m in resolved],
                        "missing_keywords": missing,
                        "suggestions": suggestions,
                        "menus": per_menu,
                    },
                    summary=summary,
                    error="未能成功查询到任何可用表单数据（可能是权限不足、菜单类型不支持或表单配置异常）",
                )

            return AgentResult(
                success=True,
                data={
                    "system_name": sys_name,
                    "requested_keywords": menu_keywords,
                    "resolved": [{"keyword": kw, "menuName": m.get("menuName", ""), "menuType": m.get("menuType", "")} for kw, m in resolved],
                    "missing_keywords": missing,
                    "suggestions": suggestions,
                    "menus": per_menu,
                    "actions": open_actions,
                },
                summary=summary,
                charts=all_charts,
                metadata={
                    "system_id": system_id,
                    "system_name": sys_name,
                    "requested_keywords": menu_keywords,
                    "resolved_count": len(resolved),
                    "missing_count": len(missing),
                    "matched_skill": matched_skill.get("id", "") if matched_skill else "",
                    "crud_intent": crud_intent,
                },
            )

        except Exception as e:
            logger.error("apaas_agent_error", error=str(e), system_id=system_id)
            return AgentResult(success=False, error=f"aPaaS 查询失败: {e}")

    def _is_howto_query(self, instruction: str) -> bool:
        return is_howto_query(instruction)

    def _extract_max_rows_from_text(self, instruction: str) -> int | None:
        return extract_max_rows_from_text(instruction)

    @staticmethod
    def _extract_tab_hint(instruction: str, menu_name: str = "") -> str:
        return extract_tab_hint(instruction, menu_name)

    @staticmethod
    def _choose_existing_field(rows: list[dict[str, Any]], candidates: list[str]) -> str:
        return choose_existing_field(rows, candidates)

    @classmethod
    def _apply_deterministic_filters(
            cls,
            instruction: str,
            rows: list[dict[str, Any]],
        ) -> dict[str, Any] | None:
        return apply_deterministic_filters(instruction, rows, stage_terms=cls.STAGE_TERMS)

    @staticmethod
    def _wants_table_output(instruction: str) -> bool:
        return wants_table_output(instruction)

    @staticmethod
    def _extract_year_month_hint(instruction: str) -> tuple[int, int] | None:
        """提取用户提到的年月；若只写"2月"，默认当前年份。"""
        t = (instruction or "").strip().replace(" ", "")
        if not t:
            return None

        def _shift_month(base_year: int, base_month: int, delta: int) -> tuple[int, int]:
            m = base_month + delta
            y = base_year
            while m <= 0:
                m += 12
                y -= 1
            while m > 12:
                m -= 12
                y += 1
            return y, m

        today = date.today()
        # 相对月份表达：本月/上月/下月/这个月/当月
        if any(x in t for x in ("本月", "这个月", "当月")):
            return today.year, today.month
        if any(x in t for x in ("上月", "上个月")):
            return _shift_month(today.year, today.month, -1)
        if any(x in t for x in ("下月", "下个月")):
            return _shift_month(today.year, today.month, 1)

        # 2026年2月 / 26年2月
        m = re.search(r"(\d{2,4})年(\d{1,2})月", t)
        if m:
            y = int(m.group(1))
            if y < 100:
                y = 2000 + y
            mon = int(m.group(2))
            if 1 <= mon <= 12:
                return (y, mon)

        # 2026-02 / 2026/02
        m = re.search(r"(\d{4})[-/](\d{1,2})", t)
        if m:
            y = int(m.group(1))
            mon = int(m.group(2))
            if 1 <= mon <= 12:
                return (y, mon)

        # 仅 "2月/02月/二月"：默认今年
        m = re.search(r"(\d{1,2})月", t)
        if m:
            mon = int(m.group(1))
            if 1 <= mon <= 12:
                return (date.today().year, mon)

        return None

    @staticmethod
    def _month_range(year: int, month: int) -> tuple[str, str]:
        return month_range(year, month)

    @staticmethod
    def _is_invoice_plan_question(instruction: str) -> bool:
        return is_invoice_plan_question(instruction)

    @staticmethod
    def _parse_date_any(val: Any) -> datetime | None:
        return parse_date_any(val)

    @classmethod
    def _filter_invoice_plan_rows(
            cls,
            rows: list[dict[str, Any]],
            year: int,
            month: int,
            prefer_field_contains: str = "预计开票",
            business_line_hint: str = "",
            invoice_mode: str = "planned",
        ) -> tuple[list[dict[str, Any]], str]:
        return filter_invoice_plan_rows(rows, year, month, prefer_field_contains, business_line_hint, invoice_mode)

    @staticmethod
    def _apply_invoice_semantic_guard(
        rows: list[dict[str, Any]],
        invoice_mode: str,
        instruction: str = "",
    ) -> tuple[list[dict[str, Any]], str]:
        if not rows:
            return rows, ""

        guarded: list[dict[str, Any]] = []
        removed = 0
        mode = str(invoice_mode or "").strip().lower()
        text = str(instruction or "")
        planned_pending_markers = ("待开票", "未开票", "未开发票", "计划开票")
        strict_planned = any(x in text for x in planned_pending_markers)
        for r in rows:
            status_blob = " ".join(
                [
                    str(r.get("付款状态") or ""),
                    str(r.get("开票状态") or ""),
                    str(r.get("发票状态") or ""),
                    str(r.get("状态") or ""),
                ]
            )
            if mode == "issued":
                if ("已开票" in status_blob) and ("未开票" not in status_blob) and ("待开票" not in status_blob):
                    guarded.append(r)
                else:
                    removed += 1
            elif mode == "planned":
                # “预计开票”通常是日期口径（该月预计开票清单），默认不过滤开票状态；
                # 仅当用户明确要求“待开票/未开票”时，才做状态收敛。
                if not strict_planned:
                    guarded.append(r)
                elif any(x in status_blob for x in ("预计开票", "待开票", "未开票", "计划开票")):
                    guarded.append(r)
                else:
                    # 没有状态字段时不过滤，避免误伤有效数据
                    if not status_blob.strip():
                        guarded.append(r)
                    else:
                        removed += 1
            else:
                guarded.append(r)

        if removed <= 0:
            return guarded, "语义守卫=通过"
        return guarded, f"语义守卫=剔除{removed}条口径不一致记录"

    # ----------------------------
    # Menu keyword extraction/match
    # ----------------------------

    @staticmethod
    def _split_keywords(keywords: list[str]) -> list[str]:
        return split_keywords(keywords)

    @staticmethod
    def _guess_menu_keywords_from_instruction(instruction: str) -> list[str]:
        return guess_menu_keywords_from_instruction(instruction)

    async def _extract_menu_keywords_llm(self, instruction: str) -> list[str]:
        return await extract_menu_keyword_llm(instruction)

    @staticmethod
    def _extract_explicit_menu_hint(instruction: str) -> str:
        return extract_explicit_menu_hint(instruction)

    @staticmethod
    def _extract_direct_menu_reply(instruction: str, menus: list[dict[str, Any]]) -> str:
        return extract_direct_menu_reply(instruction, menus)

    @staticmethod
    def _iter_menus(menus: list) -> list[dict[str, Any]]:
        return iter_menus(menus)

    @classmethod
    def _resolve_menus_from_keywords(
        cls,
        all_menus: list,
        keywords: list[str],
        preferred_menu_names: list[str] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], list[str], dict[str, list[str]]]:
        return resolve_menus_from_keywords(all_menus, keywords, preferred_menu_names)

    @staticmethod
    def _preflight_check(
        *,
        scoped_menus: list[dict[str, Any]],
        resolved: list[tuple[str, dict[str, Any]]],
        menu_keywords: list[str],
    ) -> tuple[bool, str]:
        return preflight_check(scoped_menus=scoped_menus, resolved=resolved, menu_keywords=menu_keywords)

    @staticmethod
    def _query_form_data_limited(
            client,
            form_id: str,
            menu_id: str,
            page_size: int = 200,
            max_rows: int = 10000,
            search_conditions: dict | None = None,
            max_seconds: int = 120,
            tab_hint: str = "",
        ) -> tuple[list[dict[str, Any]], int, bool, str]:
        return query_form_data_limited(client, form_id, menu_id, page_size, max_rows, search_conditions, max_seconds, tab_hint)

    @staticmethod
    def _query_todo_data_limited(
            client,
            menu_id: str,
            page_size: int = 200,
            max_rows: int = 2000,
            max_seconds: int = 45,
        ) -> tuple[list[dict[str, Any]], int, bool, str]:
        started = time.time()
        first = client.query_todo_data(menu_id=menu_id, page=1, page_size=page_size)
        total = int(first.get("total") or 0)
        rows = list(first.get("table") or [])
        target = min(total, max_rows)
        partial_error = ""
        page = 2
        while len(rows) < target:
            if time.time() - started > max_seconds:
                partial_error = f"time_budget_exceeded:{max_seconds}s"
                break
            try:
                page_data = client.query_todo_data(menu_id=menu_id, page=page, page_size=page_size)
                page_rows = list(page_data.get("table") or [])
                if not page_rows:
                    break
                rows.extend(page_rows)
                page += 1
            except Exception as e:  # noqa: BLE001
                partial_error = f"page{page}_failed: {e}"
                break
        truncated = total > max_rows or bool(partial_error)
        return rows[:max_rows], total, truncated, partial_error

    @staticmethod
    def _filter_rows_by_recent_months(rows: list[dict[str, Any]], months: int) -> tuple[list[dict[str, Any]], str]:
        return filter_rows_by_recent_months(rows, months)

    async def _generate_multi_menu_summary(
            self,
            instruction: str,
            system_name: str,
            per_menu: list[dict[str, Any]],
            missing_keywords: list[str],
            suggestions: dict[str, list[str]],
        ) -> str:
        return await generate_multi_menu_summary(instruction, system_name, per_menu, missing_keywords, suggestions)

    @classmethod
    def _build_todo_menu_summary(
            cls,
            instruction: str,
            system_name: str,
            per_menu: list[dict[str, Any]],
            missing_keywords: list[str],
            suggestions: dict[str, list[str]],
        ) -> str:
        return build_todo_menu_summary(instruction, system_name, per_menu, missing_keywords, suggestions)

    @classmethod
    def _build_invoice_plan_table_summary(
            cls,
            instruction: str,
            system_name: str,
            per_menu: list[dict[str, Any]],
        ) -> str:
        return build_invoice_plan_table_summary(instruction, system_name, per_menu)

    @staticmethod
    def _pick_invoice_columns(rows: list[dict[str, Any]]) -> list[str]:
        return pick_invoice_columns(rows)

    @staticmethod
    def _to_markdown_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
        return to_markdown_table(rows, columns)

    def _convert_rows(self, raw_rows: list, field_map: dict) -> list[dict]:
        return convert_rows(raw_rows, field_map)

    @staticmethod
    def _attach_detail_links_to_charts(
        charts: list[Any],
        *,
        rows: list[dict[str, Any]],
        system_url: str,
        token: str,
        app_id: str,
        form_id: str,
        menu_id: str,
        menu_name: str,
    ) -> list[Any]:
        """为 bar/line 图追加「分类值 -> 详情页URL」映射，供前端点柱子后打开详情 iframe。"""
        if not charts or not rows:
            return charts
        if not (system_url and token and app_id and form_id):
            return charts

        for chart in charts:
            try:
                if getattr(chart, "chart_type", "") not in ("bar", "line"):
                    continue
                data = getattr(chart, "data", None)
                if not isinstance(data, dict):
                    continue
                categories = data.get("categories")
                if not isinstance(categories, list) or not categories:
                    continue
                category_set = {str(x).strip() for x in categories if str(x).strip()}
                if not category_set:
                    continue

                detail_url_by_category: dict[str, str] = {}
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    document_id = str(row.get("__documentId") or row.get("documentId") or "").strip()
                    if not document_id:
                        continue
                    for _, value in row.items():
                        val = str(value or "").strip()
                        if not val or val not in category_set or val in detail_url_by_category:
                            continue
                        detail_url = build_apaas_sso_url(
                            system_url=system_url,
                            token=token,
                            app_id=app_id,
                            form_id=form_id,
                            menu_id=menu_id,
                            menu_name=menu_name,
                            module="pageDetail",
                            document_id=document_id,
                        )
                        if detail_url:
                            detail_url_by_category[val] = detail_url

                if detail_url_by_category:
                    data["detail_url_by_category"] = detail_url_by_category
                    data["detail_click_enabled"] = True
                    chart.data = data
            except Exception:
                continue
        return charts

    def _convert_rows_generic(self, raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return convert_rows_generic(raw_rows)

    @staticmethod
    def _pick_first(row: dict[str, Any], keys: list[str]) -> Any:
        return pick_first(row, keys)

    def _normalize_todo_rows(self, rows: list[dict[str, Any]], menu_name: str) -> list[dict[str, Any]]:
        return normalize_todo_rows(rows, menu_name)

    @staticmethod
    def _inject_todo_detail_links(
        *,
        rows: list[dict[str, Any]],
        system_url: str,
        token: str,
        app_id: str,
        menu_id: str,
        menu_name: str,
    ) -> list[dict[str, Any]]:
        """为待办行补齐详情链接（优先保留原始链接）。"""
        if not rows:
            return rows
        if not (system_url and token and app_id):
            return rows
        for row in rows:
            if not isinstance(row, dict):
                continue
            cur_link = str(row.get("链接") or "").strip()
            if cur_link.startswith("http://") or cur_link.startswith("https://"):
                continue
            document_id = str(row.get("__documentId") or row.get("documentId") or "").strip()
            form_id = str(row.get("__formId") or row.get("formId") or "").strip()
            target_menu_id = str(row.get("__menuId") or menu_id or "").strip()
            if not (document_id and form_id):
                continue
            detail_url = build_apaas_sso_url(
                system_url=system_url,
                token=token,
                app_id=app_id,
                form_id=form_id,
                menu_id=target_menu_id,
                menu_name=menu_name,
                module="pageDetail",
                document_id=document_id,
            )
            if detail_url:
                row["链接"] = detail_url
        return rows

    @classmethod
    def _is_open_document_request(cls, instruction: str) -> bool:
        return is_open_document_request(instruction)

    @staticmethod
    def _extract_open_record_hint(instruction: str) -> str:
        return extract_open_record_hint(instruction)

    @classmethod
    def _extract_open_index_hint(cls, instruction: str) -> int | None:
        return extract_open_index_hint(instruction)

    @classmethod
    def _to_abs_http_url(cls, raw_url: str, *, system_url: str) -> str:
        return to_abs_http_url(raw_url, system_url=system_url)

    @classmethod
    def _pick_row_open_url(cls, row: dict[str, Any], *, system_url: str) -> str:
        return pick_row_open_url(row, system_url=system_url)

    @classmethod
    def _build_open_actions_from_results(
            cls,
            *,
            instruction: str,
            system_url: str,
            per_menu: list[dict[str, Any]],
            allow_fallback: bool = True,
        ) -> list[dict[str, Any]]:
        return build_open_actions_from_results(instruction=instruction, system_url=system_url, per_menu=per_menu, allow_fallback=allow_fallback)

    @staticmethod
    def _extract_previous_apaas_menus(
            context: dict[str, Any],
            *,
            system_id: str | None = None,
        ) -> list[dict[str, Any]]:
        return extract_previous_apaas_menus(context, system_id=system_id)

    @staticmethod
    def _convert_value(val: Any) -> Any:
        return convert_value(val)

    async def _extract_and_apply_filter(
            self, instruction: str, fields: list[str], rows: list[dict]
        ) -> dict:
        return await extract_and_apply_filter(instruction, fields, rows)

    @staticmethod
    def _apply_single_filter(
            rows: list[dict], field: str, op: str, value: Any
        ) -> list[dict]:
        return apply_single_filter(rows, field, op, value)

    @staticmethod
    def _match_system(
        instruction: str, systems: dict[str, dict[str, Any]]
    ) -> tuple[str, dict[str, Any]]:
        """根据用户指令中的关键词匹配最合适的 aPaaS 系统。

        匹配逻辑：用系统 ID、名称、描述与用户指令做关键词交集，
        得分最高的胜出；无匹配时返回第一个。
        """
        instruction_lower = instruction.lower()
        best_id = ""
        best_score = -1

        for sid, cfg in systems.items():
            score = 0
            # 匹配系统 ID
            if sid.lower() in instruction_lower:
                score += 10
            # 匹配名称中的关键词
            name = cfg.get("description", "") or cfg.get("name", sid)
            for token in re.split(r"[，、\s/\-]+", name):
                if len(token) >= 2 and token.lower() in instruction_lower:
                    score += 5
            # 匹配 name 字段（配置里的 name 来自 APaaSSystemConfig.name 经 _get_apaas_systems 不传，但 description 有）
            # 这里再额外检查一下完整 name
            full_name = ""
            try:
                from marsagent.config.datasource_config import datasource_config
                sys_cfg = datasource_config.get_apaas_system(sid)
                if sys_cfg:
                    full_name = sys_cfg.name
            except Exception:
                pass
            if full_name:
                if full_name in instruction:
                    score += 20
                for token in re.split(r"[，、\s/\-]+", full_name):
                    if len(token) >= 2 and token.lower() in instruction_lower:
                        score += 5

            if score > best_score:
                best_score = score
                best_id = sid

        if best_score <= 0:
            # 没有匹配，取第一个
            best_id = list(systems.keys())[0]

        logger.info(
            "apaas_system_matched",
            system_id=best_id,
            score=best_score,
            instruction_preview=instruction[:50],
        )
        return best_id, systems[best_id]

    @staticmethod
    def _pick_system_by_menu_keywords(
        systems: dict[str, dict[str, Any]],
        menu_keywords: list[str],
        instruction: str = "",
    ) -> tuple[str, dict[str, Any]] | None:
        """按菜单关键词在系统白名单中命中优先选系统，避免跨系统误判。"""
        kws = [str(k or "").strip() for k in (menu_keywords or []) if str(k or "").strip()]
        if not systems or not kws:
            return None

        text = (instruction or "").strip()
        best_sid = ""
        best_score = -1.0
        for sid, cfg in systems.items():
            score = 0.0
            allowed = cfg.get("allowed_menus") or []
            menu_names = [
                str(m.get("menuName") or m.get("name") or "").strip()
                for m in allowed
                if isinstance(m, dict)
            ]
            menu_names = [n for n in menu_names if n]

            for kw in kws:
                for n in menu_names:
                    if kw == n:
                        score += 12.0
                    elif kw in n or n in kw:
                        score += 6.0

            if "业务线" in text:
                name_blob = f"{sid} {cfg.get('name', '')} {cfg.get('description', '')}"
                if "业务线" in name_blob:
                    score += 3.0

            score += min(len(menu_names), 60) / 100.0
            if score > best_score:
                best_score = score
                best_sid = sid

        if best_sid and best_score > 0:
            return best_sid, systems[best_sid]
        return None

    @staticmethod
    def _pick_system_by_explicit_mention(
        systems: dict[str, dict[str, Any]],
        instruction: str,
    ) -> tuple[str, dict[str, Any]] | None:
        """用户在自然语言中点名系统（ID/名称）时优先命中。"""
        text = (instruction or "").strip()
        if not text:
            return None
        low = text.lower()

        for sid, cfg in systems.items():
            if sid and sid.lower() in low:
                return sid, cfg

        for sid, cfg in systems.items():
            name = str(cfg.get("name") or "").strip()
            desc = str(cfg.get("description") or "").strip()
            if name and name in text:
                return sid, cfg
            if desc and len(desc) >= 2 and desc in text:
                return sid, cfg
        return None

    async def _extract_menu_keyword(self, instruction: str) -> str:
        """从用户指令中提取菜单关键词。"""
        llm = get_llm(temperature=0.0)
        resp = await llm.ainvoke([HumanMessage(content=(
            f"从以下用户指令中提取要查询的 aPaaS 系统菜单/表单名称关键词（如'项目收入管理'、'合同管理'、'工单'等）。\n"
            f"只返回关键词，不要其他文字。\n\n"
            f"用户指令: {instruction}"
        ))])
        keyword = resp.content.strip().strip('"').strip("'")
        if len(keyword) > 15:
            keyword = keyword[:15]
        return keyword

    def _flatten_menu_names(self, menus: list, depth: int = 0) -> list[str]:
        return flatten_menu_names(menus, depth)

    async def _generate_summary(
            self,
            instruction: str,
            menu_name: str,
            total: int,
            rows: list,
            field_map: dict,
            filter_desc: str = "",
            system_name: str = "",
        ) -> str:
        return await generate_summary(instruction, menu_name, total, rows, field_map, filter_desc, system_name)

    async def health_check(self) -> bool:
        """
        健康检查：验证运行依赖可用（配置是否齐全不作为健康失败）。
        """
        try:
            _load_apaas_client_cls()
            return True
        except Exception:
            return False

    # ── Skill 匹配 ──

    _CRUD_INTENT_MAP: dict[str, list[str]] = {
        "create": ["新增", "创建", "添加", "新建", "录入", "填写", "提交新", "create", "add", "insert"],
        "update": ["修改", "更新", "编辑", "变更", "调整", "改成", "改为", "update", "edit", "modify"],
        "delete": ["删除", "移除", "清除", "作废", "delete", "remove"],
        "approve": ["审批", "同意", "通过", "批准", "approve"],
        "reject": ["驳回", "拒绝", "退回", "reject"],
        "query": ["查询", "查看", "列出", "搜索", "统计", "分析", "汇总", "导出", "查一下", "帮我查", "看看", "有哪些", "query", "list", "search"],
    }

    @classmethod
    def _extract_effective_user_request(cls, instruction: str) -> str:
        """从拼接后的技能测试/提示文本中提取真实用户请求。"""
        raw = str(instruction or "").strip()
        if not raw:
            return ""

        # ── 先剥离 _inject_skill_context 拼接的尾部块，避免 skill 描述污染关键词提取 ──
        skill_ctx_markers = (
            "\n[技能执行上下文]",
            "\n[数据源使用说明]",
            "\n请优先按上述技能手册和示例执行",
        )
        for marker in skill_ctx_markers:
            idx = raw.find(marker)
            if idx > 0:
                raw = raw[:idx].strip()
                break

        # 优先取"最后一次用户请求/输入/问题"单行，避免命中系统提示中的示例文本。
        marker_patterns = [
            r"(?:^|\n)\s*用户请求[:：]\s*(.+)",
            r"(?:^|\n)\s*用户输入[:：]\s*(.+)",
            r"(?:^|\n)\s*用户问题[:：]\s*(.+)",
            r"(?:^|\n)\s*用户[:：]\s*(.+)",
        ]
        for pat in marker_patterns:
            matches = re.findall(pat, raw)
            if matches:
                candidate = str(matches[-1]).strip()
                if candidate:
                    # 只取当前行内容，避免把后续系统段落拼进来。
                    candidate = candidate.splitlines()[0].strip()
                    if candidate:
                        return candidate

        # 兜底：若存在"用户请求："但格式非常规，截取其后第一段。
        m = re.search(r"用户请求[:：]\s*(.+)", raw, flags=re.S)
        if m:
            tail = str(m.group(1) or "").strip()
            if tail:
                chunk = re.split(r"\n\s*\n|(?:^|\n)\s*(?:系统提示|人设与语气|可用能力|操作手册)[:：]", tail, maxsplit=1)[0]
                chunk = chunk.strip()
                if chunk:
                    return chunk.splitlines()[0].strip()

        return raw

    async def _llm_extract_fields(
        self,
        instruction: str,
        field_names: list[str],
    ) -> dict[str, str]:
        """用 LLM 从自然语言指令中提取字段名→值的映射。"""
        if not field_names:
            return {}
        fields_text = "、".join(field_names[:20])
        llm = get_llm()
        try:
            resp = await llm.ainvoke([
                SystemMessage(content=(
                    "你是一个字段提取助手。用户要新增或修改一条记录，请从用户描述中提取字段值。\n"
                    "只返回 JSON 对象，key 是字段名，value 是用户提供的值。\n"
                    "如果某个字段用户没有提到，不要猜测，直接跳过。\n"
                    "只返回 JSON，不要任何解释。"
                )),
                HumanMessage(content=(
                    f"可用字段：{fields_text}\n\n"
                    f"用户描述：{instruction}\n\n"
                    f"请提取字段值（JSON）："
                )),
            ])
            text = resp.content.strip()
            # 提取 JSON 块
            if "```" in text:
                import re as _re
                m = _re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, _re.DOTALL)
                if m:
                    text = m.group(1)
            result = json.loads(text)
            if isinstance(result, dict):
                # 只保留在 field_names 中存在的字段
                valid = {k: str(v) for k, v in result.items() if k in field_names and v}
                return valid
        except Exception as e:
            logger.warning("llm_extract_fields_failed", error=str(e))
        return {}

    @classmethod
    def _extract_search_hint(
        cls,
        instruction: str,
        field_names: list[str],
    ) -> tuple[str, str]:
        """从指令中提取搜索字段和搜索值，用于定位 update/delete 的目标记录。

        返回 (field_name, search_value)，未识别到返回 ("", "")。
        """
        text = instruction.strip()
        if not text:
            return "", ""

        # 常见的定位模式：
        # "把项目名称为XXX的..." / "项目名称是XXX" / "项目名称=XXX"
        # "删除XXX这条记录" / "更新XXX的客户"
        import re as _re

        # 模式1: "字段名为/是/=值" 的显式定位
        for fname in sorted(field_names, key=len, reverse=True):
            if len(fname) < 2:
                continue
            patterns = [
                _re.compile(rf"{_re.escape(fname)}\s*[为是=：:]\s*[「「]?(.+?)[」」]?\s*(?:的|这条|这个|记录|，|,|$)"),
                _re.compile(rf"{_re.escape(fname)}\s*包含\s*[「「]?(.+?)[」」]?\s*(?:的|这条|这个|记录|，|,|$)"),
            ]
            for pat in patterns:
                m = pat.search(text)
                if m:
                    val = m.group(1).strip().rstrip("。.、")
                    if val and len(val) <= 100:
                        return fname, val

        # 模式2: "把XXX的字段改为YYY" - 用第一个名词性字段做搜索
        name_fields = [f for f in field_names if any(k in f for k in ("名称", "标题", "编号", "编码", "名字"))]
        if name_fields:
            # 尝试提取引号内容
            m = _re.search(r"[「「\"'](.+?)[」」\"']", text)
            if m:
                return name_fields[0], m.group(1).strip()

        return "", ""

    @classmethod
    def _detect_crud_intent(cls, instruction: str) -> str:
        """从用户指令中检测 CRUD 意图，返回 create/update/delete/approve/reject/query。"""
        raw = cls._extract_effective_user_request(instruction)
        text = raw.replace(" ", "")
        if not text:
            return "query"
        # 查询优先兜底：统计/汇总/近N个月/多少 等场景不应误判为写操作。
        query_markers = (
            "统计", "汇总", "分析", "多少", "几个", "几条", "近", "最近",
            "查询", "查看", "查一下", "帮我查", "列表", "列出",
            "有没有", "是否有", "有无", "有哪些", "看看", "搜索",
            "导出", "预计开票", "预计收款", "开票的", "收款的",
        )
        write_markers = ("新增", "创建", "添加", "新建", "录入", "填写", "更新", "修改", "删除", "驳回", "审批", "同意")
        conditional_markers = ("没有的话", "没有就", "没有则", "如果没有", "若没有", "查不到就", "不存在就", "不存在的话")
        # "先查有没有，若没有再新增/录入" 这类句式应优先视为查询流程，而非直接写入。
        if any(k in text for k in conditional_markers) and any(k in text for k in query_markers):
            return "query"
        has_query = any(k in text for k in query_markers)
        has_write = any(k in text for k in write_markers)
        if has_query and not has_write:
            return "query"
        # 即使同时出现查询词和写操作词，若查询意图更明确（如"查一下...有哪些"），仍优先 query
        strong_query = ("查一下", "帮我查", "有哪些", "查看", "查询", "搜索", "看看", "列出")
        if any(k in text for k in strong_query) and not any(k in text for k in ("新增", "创建", "添加", "新建", "录入", "删除", "移除")):
            return "query"
        # 按优先级检测：写操作优先于读操作
        for intent in ("approve", "reject", "delete", "create", "update", "query"):
            keywords = cls._CRUD_INTENT_MAP.get(intent, [])
            for kw in keywords:
                if kw in text:
                    return intent
        return "query"

    @classmethod
    def _is_conditional_create_after_query(cls, instruction: str) -> bool:
        text = cls._extract_effective_user_request(instruction).replace(" ", "")
        if not text:
            return False
        has_query = any(k in text for k in ("有没有", "是否有", "有无", "查一下", "查询", "搜索", "检索"))
        has_condition = any(k in text for k in ("没有的话", "没有就", "没有则", "如果没有", "若没有", "查不到就", "不存在就", "不存在的话"))
        # 仅把"明确录入/新增"视为创建后续动作，避免普通"打开详情页"被误判为新增流程。
        has_create_or_open = any(k in text for k in ("新增", "创建", "录入", "新建", "录入页", "录入页面", "新增页", "打开录入页", "打开新增页"))
        return has_query and has_condition and has_create_or_open

    @classmethod
    def _extract_customer_name_hint(cls, instruction: str) -> str:
        text = cls._extract_effective_user_request(instruction)
        if not text:
            return ""
        patterns = [
            r"(?:有没有|是否有|有无)\s*([^，。,.；;]{2,40}?)(?:这个客户|该客户|客户|公司)",
            r"(?:查一下|查下|查询)\s*([^，。,.；;]{2,40}?)(?:这个客户|该客户|客户|公司)",
        ]
        for p in patterns:
            m = re.search(p, text)
            if m:
                name = str(m.group(1) or "").strip().strip("\"'「」")
                name = re.sub(r"(中|里)$", "", name).strip()
                if name and len(name) <= 40:
                    return name
        return ""

    @staticmethod
    def _filter_rows_by_entity_hint(rows: list[dict[str, Any]], entity_hint: str) -> list[dict[str, Any]]:
        if not entity_hint:
            return rows
        out: list[dict[str, Any]] = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            if any(entity_hint in str(v) for v in row.values()):
                out.append(row)
        return out

    @staticmethod
    async def _google_cse_search_when_missing(query: str, trace_id: str = "") -> tuple[list[dict[str, Any]], str]:
        try:
            from marsagent.tools.mcp_client import mcp_client
        except Exception as e:
            return [], f"Google MCP 不可用: {e}"

        service = None
        for s in mcp_client.list_services():
            transport = str(getattr(s, "transport", "") or "").lower()
            sid = str(getattr(s, "id", "") or "").lower()
            if transport == "google_cse" or sid == "google-cse":
                service = s
                break
        if service is None:
            return [], "未配置 Google CSE MCP 服务"

        try:
            result = await mcp_client.call_tool(
                service.id,
                "google_cse_search",
                {"query": query, "num": 5},
                trace_id=str(trace_id or ""),
            )
            payload = json.loads(str(result.get("content") or "{}"))
            items = payload.get("results") if isinstance(payload, dict) else []
            if not isinstance(items, list):
                return [], "Google 返回结果格式异常"
            cleaned = []
            for item in items[:5]:
                if not isinstance(item, dict):
                    continue
                cleaned.append(
                    {
                        "title": str(item.get("title") or "").strip(),
                        "link": str(item.get("link") or "").strip(),
                        "snippet": str(item.get("snippet") or "").strip(),
                    }
                )
            return cleaned, ""
        except Exception as e:
            return [], f"Google 搜索失败: {e}"

    @classmethod
    def _match_skill_from_instruction(
        cls,
        instruction: str,
        scoped_menus: list[dict[str, Any]],
        system_name: str,
        instance_config: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """根据用户意图 + 菜单范围匹配最合适的 skill。"""
        skills = build_apaas_skills(system_name, scoped_menus)
        if not skills:
            return None

        # 按实例配置过滤
        bound_skills = (instance_config or {}).get("bound_skills")
        if bound_skills and isinstance(bound_skills, list):
            bound_set = set(str(s).strip() for s in bound_skills if str(s).strip())
            if bound_set:
                exact_ids = {x for x in bound_set if ":" not in x}
                name_rules = {x.split(":", 1)[1].strip() for x in bound_set if x.startswith("name:")}
                category_rules = {x.split(":", 1)[1].strip().lower() for x in bound_set if x.startswith("category:")}
                suffix_rules = {x.split(":", 1)[1].strip().lower() for x in bound_set if x.startswith("suffix:")}

                def _allowed(skill: dict[str, Any]) -> bool:
                    sid = str(skill.get("id") or "").strip()
                    if sid and sid in exact_ids:
                        return True
                    sname = str(skill.get("name") or "").strip()
                    if sname and sname in name_rules:
                        return True
                    scat = str(skill.get("category") or "").strip().lower()
                    if scat and scat in category_rules:
                        return True
                    sid_low = sid.lower()
                    if sid_low and any(sid_low.endswith(f"_{sf}") or sid_low == sf for sf in suffix_rules):
                        return True
                    return False

                skills = [s for s in skills if _allowed(s)]
        if not skills:
            return None

        text = cls._extract_effective_user_request(instruction).replace(" ", "")
        recent_months = extract_recent_months_hint(text)
        if recent_months and ("工单" in text or "待办" in text):
            for s in skills:
                sid = str(s.get("id") or "").lower()
                sname = str(s.get("name") or "")
                if sid.endswith("_todo_recent_month_stats") or sname == "近N个月工单统计":
                    return s

        intent = cls._detect_crud_intent(instruction)
        selected, explain = select_skill_with_policy(skills=skills, intent=intent, user_text=text)
        if selected is None:
            return None
        selected = dict(selected)
        selected["_routing_explain"] = explain
        return selected
