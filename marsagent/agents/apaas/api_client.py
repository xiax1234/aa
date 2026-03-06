"""aPaaS REST API 查询与过滤工具。"""

from __future__ import annotations

import json
import re
import time
from datetime import date
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.config.llm_config import get_llm
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

STAGE_TERMS = ("forecast", "upside", "pipeline", "nurturing", "预测", "高概率", "管道", "培育")


def inject_obo_headers(client: Any, *, mars_user_id: str, mars_user_login: str) -> None:
    """为 APaaSClient 注入 OBO 头。"""
    if not mars_user_id and not mars_user_login:
        return
    old_get_headers = getattr(client, "_get_headers", None)
    old_get_open_headers = getattr(client, "_get_open_headers", None)
    if not callable(old_get_headers):
        return

    def _with_obo(base_headers: dict[str, Any]) -> dict[str, Any]:
        headers = dict(base_headers or {})
        if mars_user_id:
            headers["X-User-Id"] = mars_user_id
        if mars_user_login:
            headers["X-User-Login"] = mars_user_login
        return headers

    def _patched_headers():
        return _with_obo(old_get_headers())

    def _patched_open_headers():
        if callable(old_get_open_headers):
            return _with_obo(old_get_open_headers())
        return _patched_headers()

    setattr(client, "_get_headers", _patched_headers)
    setattr(client, "_get_open_headers", _patched_open_headers)


def preflight_permission_check(
    *,
    binding: dict[str, Any] | None,
    resolved_menus: list[tuple[str, dict[str, Any]]],
    operation: str,
) -> tuple[bool, str]:
    """基于绑定信息执行最小权限预检。"""
    if not binding:
        return False, "当前用户尚未绑定 aPaaS 身份，请先完成绑定后再执行。"
    if not bool(binding.get("is_active", True)):
        return False, "当前用户的 aPaaS 绑定已停用。"

    allowed_ops = {str(x).strip().lower() for x in (binding.get("allowed_operations") or []) if str(x).strip()}
    if allowed_ops and str(operation or "query").lower() not in allowed_ops:
        return False, f"当前用户没有 {operation} 操作权限。"

    allowed_menu_ids = {str(x).strip() for x in (binding.get("allowed_menu_ids") or []) if str(x).strip()}
    if allowed_menu_ids and resolved_menus:
        for _, m in resolved_menus:
            mid = str(m.get("id") or "").strip()
            if mid and mid not in allowed_menu_ids:
                return False, f"当前用户无菜单权限：{m.get('menuName') or mid}"
    return True, ""


def query_form_data_limited(
    client: Any,
    form_id: str,
    menu_id: str,
    page_size: int = 200,
    max_rows: int = 10000,
    search_conditions: dict[str, Any] | None = None,
    max_seconds: int = 120,
    tab_hint: str = "",
) -> tuple[list[dict[str, Any]], int, bool, str]:
    """限量分页查询，避免 query_all_form_data 拉全量导致慢/爆量。"""
    started = time.time()
    try:
        tab_id = client.get_tab_id(form_id, tab_hint=tab_hint)
    except TypeError:
        tab_id = client.get_tab_id(form_id)

    first = None
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            first = client.query_form_data(form_id, menu_id, tab_id, 1, page_size, search_conditions)
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(0.6 * (attempt + 1))
    if first is None:
        raise RuntimeError(f"query_first_page_failed: {last_err}")

    total = int(first.get("total") or 0)
    rows = list(first.get("table") or [])

    truncated = False
    partial_error = ""
    if total > len(rows) and len(rows) < min(total, max_rows):
        target = min(total, max_rows)
        total_pages = (target + page_size - 1) // page_size
        for page in range(2, total_pages + 1):
            if time.time() - started > max_seconds:
                partial_error = f"time_budget_exceeded:{max_seconds}s"
                break
            try:
                page_data = client.query_form_data(form_id, menu_id, tab_id, page, page_size, search_conditions)
                rows.extend(page_data.get("table") or [])
            except Exception as e:  # noqa: BLE001
                partial_error = f"page{page}_failed: {e}"
                break
            if len(rows) >= target:
                break

    if total > max_rows:
        truncated = True
    if partial_error:
        truncated = True

    return rows[:max_rows], total, truncated, partial_error


def choose_existing_field(rows: list[dict[str, Any]], candidates: list[str]) -> str:
    if not rows:
        return ""
    keys: set[str] = set()
    for r in rows[:30]:
        keys.update(str(k) for k in r.keys())
    for c in candidates:
        if c in keys:
            return c
    for c in candidates:
        for k in keys:
            if c in str(k):
                return str(k)
    return ""


def apply_single_filter(rows: list[dict[str, Any]], field: str, op: str, value: Any) -> list[dict[str, Any]]:
    """对行列表应用单个过滤条件。"""
    result: list[dict[str, Any]] = []
    for row in rows:
        cell = row.get(field)
        if cell is None:
            continue
        cell_str = str(cell)
        val_str = str(value)
        try:
            if op == "eq":
                if cell_str == val_str:
                    result.append(row)
            elif op == "contains":
                if val_str in cell_str:
                    result.append(row)
            elif op == "startswith":
                if cell_str.startswith(val_str):
                    result.append(row)
            elif op in ("gte", ">="):
                if cell_str >= val_str:
                    result.append(row)
            elif op in ("lte", "<="):
                if cell_str <= val_str:
                    result.append(row)
            elif op in ("gt", ">"):
                if cell_str > val_str:
                    result.append(row)
            elif op in ("lt", "<"):
                if cell_str < val_str:
                    result.append(row)
            else:
                result.append(row)
        except (TypeError, ValueError):
            continue
    return result


def apply_deterministic_filters(instruction: str, rows: list[dict[str, Any]], stage_terms: tuple[str, ...] = STAGE_TERMS) -> dict[str, Any] | None:
    """对高频口径做确定性过滤，降低 LLM 过滤漂移。"""
    if not rows:
        return None
    low = (instruction or "").lower()
    filtered = rows
    filters_desc: list[str] = []
    applied = False

    biz_field = choose_existing_field(filtered, ["所属业务线", "业务线", "归属业务线"])
    biz_value = ""
    if "apaas业务线" in low or ("apaas" in low and "业务线" in low):
        biz_value = "aPaaS业务线"
    elif "ipaas业务线" in low or ("ipaas" in low and "业务线" in low):
        biz_value = "iPaaS业务线"
    if biz_field and biz_value:
        filtered = apply_single_filter(filtered, biz_field, "contains", biz_value)
        filters_desc.append(f"{biz_field} 包含 {biz_value}")
        applied = True

    stage_field = choose_existing_field(filtered or rows, ["商机分类", "项目阶段", "阶段", "销售阶段", "商机阶段"])
    stage_hits = [t for t in stage_terms if t in low]
    if stage_hits and stage_field:
        norm_terms: list[str] = []
        for t in stage_hits:
            if t == "预测":
                norm_terms.append("forecast")
            elif t == "高概率":
                norm_terms.append("upside")
            elif t == "管道":
                norm_terms.append("pipeline")
            elif t == "培育":
                norm_terms.append("nurturing")
            else:
                norm_terms.append(t)
        wanted = [x for x in dict.fromkeys(norm_terms) if x]
        if wanted:
            tmp: list[dict[str, Any]] = []
            for r in filtered:
                val = str(r.get(stage_field, "")).lower()
                if any(w in val for w in wanted):
                    tmp.append(r)
            filtered = tmp
            filters_desc.append(f"{stage_field} 包含 {'/'.join(wanted)}")
            applied = True

    ticket_field = choose_existing_field(filtered or rows, ["工单类型", "类型"])
    if ticket_field:
        if "问题工单" in low:
            filtered = apply_single_filter(filtered, ticket_field, "contains", "问题工单")
            filters_desc.append(f"{ticket_field} 包含 问题工单")
            applied = True
        elif "支持工单" in low:
            filtered = apply_single_filter(filtered, ticket_field, "contains", "支持工单")
            filters_desc.append(f"{ticket_field} 包含 支持工单")
            applied = True

    if not applied:
        return None
    return {"rows": filtered, "description": "；".join(filters_desc)}


def extract_tab_hint(instruction: str, menu_name: str = "") -> str:
    text = f"{instruction or ''} {menu_name or ''}".lower()
    if "问题工单" in text:
        return "问题工单"
    if "支持工单" in text:
        return "支持工单"
    if "个人看板" in text:
        return "个人看板"
    if ("多少" in text or "总数" in text or "数量" in text) and "工单" in text:
        return "工单"
    if ("目前" in text or "当前" in text) and "工单" in text:
        return "工单"
    if "工单" in text:
        return "工单"
    return ""


async def extract_and_apply_filter(instruction: str, fields: list[str], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """用 LLM 从用户指令中提取过滤条件，然后在客户端过滤数据。"""
    if not rows:
        return {"rows": [], "description": "无数据"}

    sample_lines = []
    for i, row in enumerate(rows[:3]):
        parts = ", ".join(f"{k}: {v}" for k, v in list(row.items())[:10])
        sample_lines.append(f"  行{i+1}: {parts}")
    sample_str = "\n".join(sample_lines)

    today = date.today()
    today_str = today.isoformat()
    current_year = today.year

    enriched_instruction = instruction
    if re.search(r"(?<!\d)(\d{1,2})月", instruction) and not re.search(r"\d{4}年", instruction):
        enriched_instruction = re.sub(
            r"(?<!\d)(\d{1,2})月",
            f"{current_year}年\\1月",
            instruction,
        )

    date_fields = [f for f in fields if "日期" in f or "时间" in f]

    llm = get_llm(temperature=0.0)
    resp = await llm.ainvoke([
        SystemMessage(content=(
            "你是一个数据过滤条件提取器。从用户指令中提取需要过滤的条件。\n"
            f"当前日期: {today_str}。\n"
            "输出 JSON 格式，包含 filters 数组和 description 文字描述。\n"
            "每个 filter: {\"field\": \"字段名\", \"op\": \"操作符\", \"value\": \"值\"}\n"
            "支持的操作符: eq(等于), contains(包含), startswith(前缀), gte(>=), lte(<=), gt(>), lt(<)\n"
            "对于日期范围过滤，请用两个 filter（gte 和 lte），value 格式与数据样本中的日期格式保持一致。\n"
            "日期字段选择规则：当用户明确提到「已开票」时优先选择「开票日期」；"
            "当用户提到「预计开票/待开票」时优先选择「预计开票日期」。\n"
            "如果用户没有指定过滤条件（比如只是查看全部数据），返回空 filters 数组。\n"
            "只输出 JSON，不要其他文字。"
        )),
        HumanMessage(content=(
            f"用户指令: {enriched_instruction}\n\n"
            f"可用字段: {', '.join(fields[:25])}\n"
            f"其中日期类字段: {', '.join(date_fields)}\n"
            f"数据样本:\n{sample_str}"
        )),
    ])

    filter_text = resp.content.strip()
    filter_text = re.sub(r"^```(?:json)?\s*", "", filter_text)
    filter_text = re.sub(r"\s*```$", "", filter_text)

    try:
        filter_config = json.loads(filter_text)
    except json.JSONDecodeError:
        logger.warning("apaas_filter_parse_failed", raw=filter_text[:200])
        return {"rows": rows, "description": "未提取到过滤条件，返回全部数据"}

    filters = filter_config.get("filters", [])
    description = filter_config.get("description", "")

    if not filters:
        return {"rows": rows, "description": description or "无过滤条件，返回全部数据"}

    target_year = str(current_year)
    for f in filters:
        val = str(f.get("value", ""))
        corrected_val = re.sub(
            r"(\d{4})(-\d{2}-\d{2})",
            lambda m: target_year + m.group(2) if m.group(1) != target_year else m.group(0),
            val,
        )
        if corrected_val != val:
            logger.info("apaas_filter_year_corrected", field=f.get("field"), old=val, new=corrected_val)
            f["value"] = corrected_val

    filtered = rows
    for f in filters:
        field = f.get("field", "")
        op = f.get("op", "eq")
        value = f.get("value", "")
        filtered = apply_single_filter(filtered, field, op, value)

    return {"rows": filtered, "description": description}


# ────────────────────────────────────────────────────────
# CUD 操作封装
# ────────────────────────────────────────────────────────

def resolve_field_values(
    field_map: dict[str, str],
    user_data: dict[str, Any],
) -> dict[str, Any]:
    """将用户提供的「中文字段名: 值」映射为「field_uuid: 值」。

    field_map: {uuid: display_name} — 来自 client.get_field_mapping()
    user_data: {display_name: value} — 用户输入

    返回 {uuid: value}，未匹配的字段会被跳过并记录日志。
    """
    reverse: dict[str, str] = {}
    for uid, name in field_map.items():
        norm = name.strip()
        reverse[norm] = uid
        # 也存一份去空格小写版本做模糊兜底
        reverse[norm.lower().replace(" ", "")] = uid

    resolved: dict[str, Any] = {}
    skipped: list[str] = []
    for key, val in user_data.items():
        norm_key = key.strip()
        uid = reverse.get(norm_key) or reverse.get(norm_key.lower().replace(" ", ""))
        if uid:
            resolved[uid] = val
        else:
            skipped.append(key)

    if skipped:
        logger.warning("apaas_field_resolve_skipped", skipped=skipped)

    return resolved


def create_form_data(
    client: Any,
    form_id: str,
    field_map: dict[str, str],
    user_data: dict[str, Any],
    table_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """新增一条表单记录。

    Args:
        client: 已登录的 APaaSClient 实例
        form_id: 目标表单 ID
        field_map: {uuid: display_name}
        user_data: {display_name: value} 用户提供的字段值
        table_data: 子表数据（可选）

    Returns:
        {"success": True, "record": <saved_data>}
        或 {"success": False, "error": "..."}
    """
    resolved = resolve_field_values(field_map, user_data)
    if not resolved:
        return {"success": False, "error": "未能匹配到任何有效字段，请检查字段名称"}

    try:
        result = client.save_form_data(
            form_id=form_id,
            data=resolved,
            document_id="",
            row_id="",
            table_data=table_data or {},
        )
        return {"success": True, "record": result}
    except Exception as e:
        logger.error("apaas_create_failed", form_id=form_id, error=str(e))
        return {"success": False, "error": f"新增记录失败: {e}"}


def update_form_data(
    client: Any,
    form_id: str,
    document_id: str,
    row_id: str,
    field_map: dict[str, str],
    user_data: dict[str, Any],
    table_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """更新一条已有表单记录。

    Args:
        client: 已登录的 APaaSClient 实例
        form_id: 目标表单 ID
        document_id: 要更新的记录 documentId
        row_id: 要更新的记录 rowId
        field_map: {uuid: display_name}
        user_data: {display_name: value} 要修改的字段值
        table_data: 子表数据（可选）

    Returns:
        {"success": True, "record": <saved_data>}
        或 {"success": False, "error": "..."}
    """
    if not document_id or not row_id:
        return {"success": False, "error": "更新操作需要提供 document_id 和 row_id"}

    resolved = resolve_field_values(field_map, user_data)
    if not resolved:
        return {"success": False, "error": "未能匹配到任何有效字段，请检查字段名称"}

    try:
        result = client.save_form_data(
            form_id=form_id,
            data=resolved,
            document_id=document_id,
            row_id=row_id,
            table_data=table_data or {},
        )
        return {"success": True, "record": result}
    except Exception as e:
        logger.error("apaas_update_failed", form_id=form_id, doc=document_id, error=str(e))
        return {"success": False, "error": f"更新记录失败: {e}"}


def delete_form_data(
    client: Any,
    form_id: str,
    document_ids: list[str],
) -> dict[str, Any]:
    """删除一条或多条表单记录。

    Args:
        client: 已登录的 APaaSClient 实例
        form_id: 目标表单 ID
        document_ids: 要删除的记录 documentId 列表

    Returns:
        {"success": True, "deleted_count": N}
        或 {"success": False, "error": "..."}
    """
    if not document_ids:
        return {"success": False, "error": "未指定要删除的记录"}

    try:
        if len(document_ids) == 1:
            client.delete_record(form_id=form_id, document_id=document_ids[0])
        else:
            client.batch_delete_records(form_id=form_id, document_ids=document_ids)
        return {"success": True, "deleted_count": len(document_ids)}
    except Exception as e:
        logger.error("apaas_delete_failed", form_id=form_id, count=len(document_ids), error=str(e))
        return {"success": False, "error": f"删除记录失败: {e}"}


def find_record_by_keyword(
    client: Any,
    form_id: str,
    menu_id: str,
    field_map: dict[str, str],
    search_field: str,
    search_value: str,
    tab_hint: str = "",
    max_rows: int = 100,
) -> list[dict[str, Any]]:
    """根据关键字段值查找记录，用于 update/delete 前定位目标记录。

    Args:
        client: 已登录的 APaaSClient 实例
        form_id: 表单 ID
        menu_id: 菜单 ID
        field_map: {uuid: display_name}
        search_field: 搜索字段的中文名
        search_value: 搜索值
        tab_hint: tab 提示
        max_rows: 最大返回行数

    Returns:
        匹配的记录列表，每条包含 documentId、rowId 和字段值
    """
    # 先拉数据再客户端过滤（aPaaS search_conditions 不一定支持所有字段）
    rows, total, _, _ = query_form_data_limited(
        client, form_id, menu_id,
        page_size=200, max_rows=max_rows,
        tab_hint=tab_hint,
    )

    # 找到 search_field 对应的 uuid
    reverse = {name.strip(): uid for uid, name in field_map.items()}
    field_uid = reverse.get(search_field.strip(), "")

    matches = []
    for row in rows:
        # 同时检查 uuid key 和中文 key
        val = str(row.get(field_uid, "") or row.get(search_field, "") or "")
        if search_value in val:
            matches.append(row)

    return matches


def _pick_first(row: dict[str, Any], keys: list[str]) -> str:
    for k in keys:
        v = row.get(k)
        if v not in (None, ""):
            return str(v)
    return ""


def extract_todo_action_ids(row: dict[str, Any]) -> dict[str, str]:
    """从待办行中提取审批动作所需关键 ID。"""
    if not isinstance(row, dict):
        return {}
    return {
        "task_id": _pick_first(row, ["taskId", "task_id", "todoTaskId", "id", "rowId"]),
        "process_id": _pick_first(row, ["processId", "process_id", "processInstanceId", "instanceId", "procInstId"]),
        "node_id": _pick_first(row, ["nodeId", "node_id", "activityId"]),
        "document_id": _pick_first(row, ["documentId", "document_id", "docId"]),
        "form_id": _pick_first(row, ["formId", "form_id"]),
        "title": _pick_first(row, ["title", "name", "businessTitle", "processTitle", "subject", "标题", "任务标题"]),
    }


def parse_todo_action_args(instruction: str) -> dict[str, Any]:
    """解析待办审批参数：批量标记、前N条、原因/备注。"""
    text = str(instruction or "").strip()
    low = text.lower()
    is_batch = any(x in text for x in ("批量", "全部", "全都", "一键", "统一处理"))

    m_n = re.search(r"前\s*(\d{1,2})\s*条", text)
    top_n = int(m_n.group(1)) if m_n else 0
    if top_n > 50:
        top_n = 50

    reason = ""
    for p in (
        r"(?:原因|理由|备注|评语|意见)\s*[：:]\s*([^\n\r]{1,200})",
        r"(?:驳回|拒绝)[^\n\r]{0,12}(?:因为|原因是)\s*([^\n\r]{1,200})",
    ):
        m = re.search(p, text)
        if m:
            reason = str(m.group(1) or "").strip()
            break
    if not reason and "reject" in low:
        reason = "驳回"
    return {"is_batch": is_batch, "top_n": top_n, "reason": reason}


def select_todo_target_rows(rows: list[dict[str, Any]], instruction: str) -> list[dict[str, Any]]:
    """根据指令从待办列表中选择单条/批量目标行。"""
    if not rows:
        return []
    text = str(instruction or "").strip()
    args = parse_todo_action_args(text)
    idx = 0
    m_idx = re.search(r"第\s*(\d{1,2})\s*条", text)
    if m_idx:
        idx = int(m_idx.group(1))
    if idx > 0:
        if 1 <= idx <= len(rows):
            return [rows[idx - 1]]
        return []

    if args["is_batch"]:
        n = args["top_n"] or min(len(rows), 20)
        return rows[:n]

    quoted = re.findall(r"[“\"'「](.+?)[”\"'」]", text)
    for q in quoted:
        qv = str(q).strip()
        if not qv:
            continue
        matched = [r for r in rows if any(qv in str(v) for v in r.values())]
        if matched:
            return matched[:20]

    if len(rows) == 1:
        return [rows[0]]
    return []


def approve_todo_rows(
    client: Any,
    rows: list[dict[str, Any]],
    *,
    comment: str = "同意",
) -> dict[str, Any]:
    """对待办行执行同意审批（支持批量，逐条执行）。"""
    success_items: list[dict[str, Any]] = []
    failed_items: list[dict[str, Any]] = []
    for r in rows:
        ids = extract_todo_action_ids(r)
        try:
            result = client.approve_process_task(
                process_id=ids.get("process_id", ""),
                task_id=ids.get("task_id", ""),
                node_id=ids.get("node_id", ""),
                document_id=ids.get("document_id", ""),
                form_id=ids.get("form_id", ""),
                comment=comment or "同意",
            )
            success_items.append({"title": ids.get("title", ""), "task_id": ids.get("task_id", ""), "result": result})
        except Exception as e:  # noqa: BLE001
            failed_items.append({"title": ids.get("title", ""), "task_id": ids.get("task_id", ""), "error": str(e)})
    return {
        "success": len(failed_items) == 0,
        "total": len(rows),
        "success_count": len(success_items),
        "failed_count": len(failed_items),
        "items_success": success_items,
        "items_failed": failed_items,
    }


def reject_todo_rows(
    client: Any,
    rows: list[dict[str, Any]],
    *,
    reason: str = "驳回",
) -> dict[str, Any]:
    """对待办行执行驳回审批（支持批量，逐条执行）。"""
    success_items: list[dict[str, Any]] = []
    failed_items: list[dict[str, Any]] = []
    for r in rows:
        ids = extract_todo_action_ids(r)
        try:
            result = client.reject_process_task(
                process_id=ids.get("process_id", ""),
                task_id=ids.get("task_id", ""),
                node_id=ids.get("node_id", ""),
                document_id=ids.get("document_id", ""),
                form_id=ids.get("form_id", ""),
                reason=reason or "驳回",
            )
            success_items.append({"title": ids.get("title", ""), "task_id": ids.get("task_id", ""), "result": result})
        except Exception as e:  # noqa: BLE001
            failed_items.append({"title": ids.get("title", ""), "task_id": ids.get("task_id", ""), "error": str(e)})
    return {
        "success": len(failed_items) == 0,
        "total": len(rows),
        "success_count": len(success_items),
        "failed_count": len(failed_items),
        "items_success": success_items,
        "items_failed": failed_items,
    }
