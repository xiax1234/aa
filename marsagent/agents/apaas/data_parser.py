"""aPaaS 数据解析、图表与摘要工具。"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from datetime import date, datetime
from typing import Any
from urllib.parse import urljoin, urlparse

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.config.llm_config import get_llm
from marsagent.core.apaas_skills import TODO_MENU_TYPES

OPEN_URL_KEYS = (
    "链接",
    "详情链接",
    "url",
    "link",
    "detailUrl",
    "detail_url",
    "pcUrl",
    "pc_url",
    "mobileUrl",
    "mobile_url",
    "formUrl",
    "单据链接",
    "详情地址",
    "跳转地址",
)


def build_apaas_page_url(
    *,
    system_url: str,
    app_id: str,
    form_id: str,
    menu_id: str,
    menu_name: str = "",
    tenant_id: str = "",
    module: str = "listPage",
    document_id: str = "",
) -> str:
    """构造 aPaaS 系统 iframe 嵌入 URL（支持单点登录）。

    根据得帆云官方文档，iframe 嵌入使用 callback/apaas/index.html 入口：
      {base_url}/app/callback/apaas/index.html?xdaptoken={token}&state={state_b64}

    state 是 JSON 经 encodeURIComponent 后再 base64 编码：
      state = btoa(encodeURIComponent(JSON.stringify({
        m1: {
          formId, currentMenu, module, appId, title, ...
        }
      })))

    module 取值：
      - listPage:   列表页面
      - insertPage: 新增页面
      - pageDetail: 详情页面（需要 documentId）

    注意：此函数生成不含 xdaptoken 的 URL 模板，token 由调用方拼接。
    返回 (callback_url, state_b64) 元组。
    """
    import base64
    import json
    import re as _re
    from urllib.parse import quote

    url = system_url.rstrip("/")

    # 解析 base_url
    m = _re.match(r"(https?://[^/]+)", url)
    if not m:
        return ""
    base = m.group(1)

    # 构造 state JSON
    state_obj: dict = {
        "formId": form_id,
        "module": module,
        "appId": app_id,
        "title": menu_name or "",
    }
    if menu_id:
        state_obj["currentMenu"] = menu_id
    if document_id:
        state_obj["documentId"] = document_id

    state = {"m1": state_obj}

    # 按文档: window.btoa(encodeURIComponent(JSON.stringify(state)))
    state_json = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    state_encoded = quote(state_json)
    state_b64 = base64.b64encode(state_encoded.encode()).decode()

    # callback 入口 URL
    callback_url = f"{base}/app/callback/apaas/index.html"

    return callback_url, state_b64


def build_apaas_sso_url(
    *,
    system_url: str,
    token: str,
    app_id: str,
    form_id: str,
    menu_id: str = "",
    menu_name: str = "",
    module: str = "listPage",
    document_id: str = "",
) -> str:
    """构造完整的 aPaaS iframe 嵌入 URL（含 token + state）。"""
    result = build_apaas_page_url(
        system_url=system_url,
        app_id=app_id,
        form_id=form_id,
        menu_id=menu_id,
        menu_name=menu_name,
        module=module,
        document_id=document_id,
    )
    if not result:
        return ""
    callback_url, state_b64 = result
    return f"{callback_url}?xdaptoken={token}&state={state_b64}"


def extract_prefill_fields(
    instruction: str,
    field_map: dict[str, str],
) -> dict[str, str]:
    """从用户自然语言指令中提取可预填的字段值。

    field_map: {uuid -> 中文字段名}
    返回: {中文字段名 -> 用户提供的值}

    策略：对每个字段名，检查指令中是否包含 "字段名：值" / "字段名=值" / "字段名是值" 等模式。
    同时对常见字段做特殊提取（项目名称、客户名称、合同金额等）。
    """
    import re as _re
    result: dict[str, str] = {}
    text = instruction.strip()
    field_names = list(field_map.values())

    # 按字段名长度降序匹配，避免短名称误匹配
    for fname in sorted(field_names, key=len, reverse=True):
        if not fname or len(fname) < 2:
            continue
        # 模式: "字段名：值" / "字段名:值" / "字段名=值" / "字段名是值" / "字段名为值"
        patterns = [
            _re.compile(rf"{_re.escape(fname)}\s*[：:=]\s*(.+?)(?=[，,；;\n]|$)"),
            _re.compile(rf"{_re.escape(fname)}\s*[是为]\s*(.+?)(?=[，,；;\n]|$)"),
        ]
        for pat in patterns:
            m = pat.search(text)
            if m:
                val = m.group(1).strip().rstrip("。.、")
                if val and len(val) <= 100:
                    result[fname] = val
                    break

    return result

def convert_value(val: Any) -> Any:
    """将 aPaaS 原始字段值转为可读格式。"""
    if val is None:
        return None
    if isinstance(val, dict):
        # 优先 label（选项类字段），其次 username（人员字段）
        return val.get("label") or val.get("username") or val.get("name") or None
    if isinstance(val, list):
        parts = []
        for v in val[:3]:
            if isinstance(v, dict):
                text = v.get("label") or v.get("username") or v.get("name")
                if text:
                    parts.append(text)
            else:
                parts.append(str(v))
        return ", ".join(parts) if parts else None
    return val

def convert_rows(raw_rows: list, field_map: dict) -> list[dict]:
    """将 UUID-keyed 原始行转为可读的中文字段名行。"""
    readable_rows = []
    for row in raw_rows:
        readable = {}
        for uuid, val in row.items():
            label = field_map.get(uuid)
            if not label:
                continue
            val = convert_value(val)
            if val is None:
                continue
            readable[label] = val
        # 保留记录级 documentId 供前端图表点击后打开详情页使用（隐藏字段，不用于展示）。
        doc_id = str(row.get("documentId") or row.get("id") or "").strip() if isinstance(row, dict) else ""
        if doc_id:
            readable["__documentId"] = doc_id
        if readable:
            readable_rows.append(readable)
    return readable_rows

def convert_rows_generic(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """通用行转换（待办类菜单通常不是 formId 字段映射结构）。"""
    out: list[dict[str, Any]] = []
    for row in raw_rows or []:
        if not isinstance(row, dict):
            continue
        item: dict[str, Any] = {}
        for k, v in row.items():
            key = str(k or "").strip()
            if not key:
                continue
            val = convert_value(v)
            if val is None:
                continue
            item[key] = val
        if item:
            out.append(item)
    return out

def normalize_todo_rows(rows: list[dict[str, Any]], menu_name: str) -> list[dict[str, Any]]:
    """待办记录标准化，降低不同租户字段差异带来的可读性问题。"""
    out: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        title = pick_first(
            row,
            ["标题", "任务标题", "流程标题", "事项标题", "title", "name", "businessTitle", "processTitle", "subject"],
        )
        status = pick_first(row, ["状态", "任务状态", "流程状态", "status", "nodeStatus", "approveStatus"])
        assignee = pick_first(
            row,
            ["当前处理人", "处理人", "待办人", "审批人", "assignee", "owner", "处理用户", "username", "approver", "handler"],
        )
        created_at = pick_first(
            row,
            ["创建时间", "发起时间", "提交时间", "createTime", "createdAt", "startTime", "gmtCreate", "create_time"],
        )
        updated_at = pick_first(
            row,
            ["更新时间", "处理时间", "完成时间", "updateTime", "updatedAt", "finishTime", "gmtModified", "update_time"],
        )
        link = pick_first(
            row,
            [
                "链接",
                "详情链接",
                "url",
                "link",
                "detailUrl",
                "detail_url",
                "pcUrl",
                "pc_url",
                "mobileUrl",
                "mobile_url",
                "formUrl",
            ],
        )
        document_id = pick_first(row, ["documentId", "document_id", "docId", "id", "rowId"])
        form_id = pick_first(row, ["formId", "form_id", "schemaId"])
        menu_id = pick_first(row, ["menuId", "menu_id", "currentMenu"])

        normalized = {
            "标题": title or "",
            "状态": status or "",
            "处理人": assignee or "",
            "创建时间": created_at or "",
            "更新时间": updated_at or "",
            "菜单": menu_name,
            "链接": link or "",
        }
        # 保留隐藏字段，供后续构造详情 URL 与点击打开
        if document_id:
            normalized["__documentId"] = str(document_id)
        if form_id:
            normalized["__formId"] = str(form_id)
        if menu_id:
            normalized["__menuId"] = str(menu_id)
        # 清理全空行
        if any(str(v).strip() for v in normalized.values()):
            out.append(normalized)
    return out


def is_todo_count_only_request(instruction: str) -> bool:
    text = str(instruction or "")
    return (
        ("工单" in text or "待办" in text)
        and any(k in text for k in ("多少", "总数", "数量", "几个", "几条", "多少个"))
        and not any(k in text for k in ("按", "按照", "分组", "处理人", "负责人", "团队", "占比", "排行", "图", "趋势", "分析"))
    )

def pick_first(row: dict[str, Any], keys: list[str]) -> Any:
    for k in keys:
        if k in row and row.get(k) not in (None, ""):
            return row.get(k)
    return None

def parse_date_any(val: Any) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, (int, float)):
        raw = int(val)
        # 8-digit yyyymmdd
        if 10_000_000 <= raw <= 99_991_231:
            try:
                y = raw // 10000
                mon = (raw // 100) % 100
                d = raw % 100
                return datetime(y, mon, d)
            except Exception:
                pass
        # 6-digit yyyymm
        if 100_000 <= raw <= 999_912:
            try:
                y = raw // 100
                mon = raw % 100
                return datetime(y, mon, 1)
            except Exception:
                pass

        # unix timestamp heuristic (s / ms)
        ts = raw
        if ts > 10_000_000_000:
            ts = ts // 1000
        # avoid treating tiny numbers (e.g. rates) as timestamps
        if ts < 1_000_000_000:
            return None
        try:
            return datetime.fromtimestamp(ts)
        except Exception:
            return None
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        # grab first date-like token
        m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
        if m:
            try:
                y, mon, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return datetime(y, mon, d)
            except Exception:
                return None
        try:
            # ISO-like
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    return None

def extract_year_month_hint(instruction: str) -> tuple[int, int] | None:
    """提取用户提到的年月；若只写“2月”，默认当前年份。"""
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

    # 仅 “2月/02月/二月”：默认今年
    m = re.search(r"(\d{1,2})月", t)
    if m:
        mon = int(m.group(1))
        if 1 <= mon <= 12:
            return (date.today().year, mon)

    return None

def extract_recent_months_hint(instruction: str) -> int | None:
    """提取“近N个月/最近N个月”里的 N。"""
    t = (instruction or "").strip().replace(" ", "")
    if not t:
        return None

    cn_map = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    m = re.search(r"(近|最近)(\d{1,2})个?月", t)
    if m:
        n = int(m.group(2))
        return max(1, min(n, 24))

    m = re.search(r"(近|最近)([一二两三四五六七八九十])个?月", t)
    if m:
        n = cn_map.get(m.group(2))
        if n:
            return n
    return None


def _shift_month_start(base: date, delta_months: int) -> datetime:
    y, m = base.year, base.month
    m += delta_months
    while m <= 0:
        y -= 1
        m += 12
    while m > 12:
        y += 1
        m -= 12
    return datetime(y, m, 1, 0, 0, 0)


def filter_rows_by_recent_months(rows: list[dict[str, Any]], months: int) -> tuple[list[dict[str, Any]], str]:
    """按“近N个月”口径过滤记录，优先使用提交/创建时间字段。"""
    if not rows:
        return [], "近N个月过滤：无数据"
    n = max(1, min(int(months or 0), 24))

    candidates = ["提交时间", "创建时间", "发起时间", "更新时间", "createTime", "createdAt", "submitTime", "updateTime", "updatedAt"]
    cols: list[str] = []
    for r in rows[:50]:
        for c in r.keys():
            cc = str(c)
            if cc not in cols:
                cols.append(cc)

    scored: list[tuple[str, int]] = []
    for c in cols:
        name_score = 0
        if "提交" in c:
            name_score += 80
        if "创建" in c:
            name_score += 60
        if "发起" in c:
            name_score += 40
        if "更新" in c:
            name_score += 20
        if "时间" in c or "日期" in c:
            name_score += 20
        valid = 0
        for r in rows[:50]:
            dt = parse_date_any(r.get(c))
            if dt and 2000 <= dt.year <= 2100:
                valid += 1
        if valid <= 0:
            continue
        scored.append((c, name_score + valid * 4))

    picked = ""
    if scored:
        scored.sort(key=lambda x: x[1], reverse=True)
        picked = scored[0][0]
    else:
        for c in candidates:
            if c in cols:
                picked = c
                break

    if not picked:
        return rows, f"近{n}个月过滤：未识别到可用日期字段，返回原始数据"

    today = date.today()
    end_dt = datetime(today.year, today.month, today.day, 23, 59, 59)
    start_dt = _shift_month_start(today, -(n - 1))
    filtered: list[dict[str, Any]] = []
    for r in rows:
        dt = parse_date_any(r.get(picked))
        if not dt:
            continue
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        if start_dt <= dt <= end_dt:
            filtered.append(r)

    desc = f"近{n}个月过滤：字段={picked}；范围={start_dt.date()}~{end_dt.date()}；命中={len(filtered)}"
    return filtered, desc

def month_range(year: int, month: int) -> tuple[str, str]:
    last_day = calendar.monthrange(year, month)[1]
    start = f"{year:04d}-{month:02d}-01"
    end = f"{year:04d}-{month:02d}-{last_day:02d}"
    return start, end

def is_invoice_plan_question(instruction: str) -> bool:
    t = (instruction or "").strip().replace(" ", "")
    if not t:
        return False
    has_invoice = any(x in t for x in ("预计开票", "开票", "发票"))
    has_month = ("月" in t)
    return has_invoice and has_month


def detect_invoice_date_preference(instruction: str) -> tuple[str, str, str]:
    """识别开票日期偏好：返回 (mode, prefer_field_contains, label)。

    mode:
    - issued: 明确“已开票”
    - planned: 明确“预计开票”或未明确时的默认
    """
    t = (instruction or "").strip().replace(" ", "")
    if not t:
        return ("planned", "预计开票", "预计开票")

    issued_markers = ("已开票", "已经开票", "已开发票", "开票完成", "已开票的")
    planned_markers = ("预计开票", "预期开票", "待开票", "未开票", "计划开票")
    has_issued = any(x in t for x in issued_markers)
    has_planned = any(x in t for x in planned_markers)

    if has_issued and not has_planned:
        return ("issued", "开票", "已开票")
    return ("planned", "预计开票", "预计开票")

def filter_invoice_plan_rows(
    rows: list[dict[str, Any]],
    year: int,
    month: int,
    prefer_field_contains: str = "预计开票",
    business_line_hint: str = "",
    invoice_mode: str = "planned",
) -> tuple[list[dict[str, Any]], str]:
    start_s, end_s = month_range(year, month)
    start_dt = datetime(year, month, 1)
    end_dt = datetime(year, month, calendar.monthrange(year, month)[1], 23, 59, 59)

    if not rows:
        return [], f"时间范围={start_s}~{end_s}（无数据）"

    # 选择日期字段：
    # - 不能只用第 1 行 keys（很多表单字段是按行稀疏返回的）
    # - 优先 “预计开票 + 日期/时间”，其次 “开票/预计 + 日期/时间”
    # - 结合值的可解析性（避免把 执行力/完成率 等数值字段误判为时间戳）
    sample_rows = rows[:30]
    cols: list[str] = []
    for r in sample_rows:
        for c in (r or {}).keys():
            if c not in cols:
                cols.append(c)

    def _name_score(col: str) -> int:
        c = col or ""
        # hard negative keywords
        if any(x in c for x in ("执行力", "完成率", "达成率", "占比", "比例", "百分比")):
            return -1000
        score = 0
        if prefer_field_contains and prefer_field_contains in c:
            score += 100
        if "预计" in c:
            score += 30
        if "开票" in c:
            score += 40
        if "日期" in c:
            score += 30
        if "时间" in c:
            score += 20
        if "计划" in c:
            score += 10
        if invoice_mode == "issued" and "预计开票" in c:
            # 已开票查询时，避免误选“预计开票日期”
            score -= 120
        # soft negative: "率" 经常是百分比字段
        if "率" in c or "%" in c:
            score -= 40
        # avoid money columns
        if any(x in c for x in ("金额", "费用", "税")):
            score -= 10
        return score

    col_stats: list[tuple[str, int, int, int]] = []  # (col, comp, valid_date, in_range)
    for c in cols:
        base = _name_score(c)
        if base <= -900:
            continue

        valid_date = 0
        in_range = 0
        for r in sample_rows:
            dt = parse_date_any((r or {}).get(c))
            if not dt:
                continue
            # sanity: drop unix epoch mis-parses (e.g. 0.5 -> 1970)
            if dt.year < 2000 or dt.year > 2100:
                continue
            valid_date += 1
            if start_dt <= dt <= end_dt:
                in_range += 1
        # composite score: name dominates; value stats help break ties
        comp = base + valid_date * 3 + in_range * 6
        col_stats.append((c, comp, valid_date, in_range))

    picked = ""
    best_score = -10_000
    # 用户明确问“预计开票”时，优先在“预计开票”字段里选，避免误选“更新时间”等通用日期字段
    preferred = [x for x in col_stats if prefer_field_contains and prefer_field_contains in x[0] and x[2] > 0]
    candidates = preferred if preferred else col_stats
    for c, comp, _, _ in candidates:
        if comp > best_score:
            best_score = comp
            picked = c

    # 业务线字段（可选）
    bl_col = ""
    if business_line_hint:
        for c in cols:
            if "业务线" in c:
                bl_col = c
                break

    out: list[dict[str, Any]] = []
    status_cols = [c for c in cols if ("状态" in c or "开票" in c)]
    for r in rows:
        if bl_col and business_line_hint:
            v = str(r.get(bl_col, "") or "")
            if business_line_hint.lower() not in v.lower():
                continue

        dt = parse_date_any(r.get(picked)) if picked else None
        if not dt:
            continue
        if start_dt <= dt <= end_dt:
            if invoice_mode == "issued":
                # 已开票口径：显式排除“未开票/已申请/待开票”等记录
                status_blob = " ".join(str(r.get(c, "") or "") for c in status_cols)
                if status_blob:
                    if ("已开票" not in status_blob) or any(x in status_blob for x in ("未开票", "待开票", "已申请")):
                        continue
            out.append(r)

    desc = f"字段={picked or '（未识别）'}；时间范围={start_s}~{end_s}；命中={len(out)}；口径={invoice_mode}"
    if bl_col and business_line_hint:
        desc += f"；{bl_col}包含{business_line_hint}"
    return out, desc

def pick_invoice_columns(rows: list[dict[str, Any]]) -> list[str]:
    if not rows:
        return []
    all_cols = list(rows[0].keys())
    prefer = (
        "所属业务线", "业务线",
        "项目", "项目名称",
        "客户", "客户名称",
        "合同", "合同编码", "合同编号",
        "预计开票", "预计开票日期", "开票日期",
        "阶段金额", "收入金额", "金额", "含税金额", "不含税金额",
        "收款", "回款",
        "状态", "阶段", "负责人",
    )
    picked: list[str] = []
    for p in prefer:
        for c in all_cols:
            if c in picked:
                continue
            if p in c:
                picked.append(c)
                break
        if len(picked) >= 8:
            break
    if not picked:
        picked = all_cols[:8]
    return picked

def to_markdown_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    if not rows or not columns:
        return "（无）"

    def esc(v: Any) -> str:
        s = str(v if v is not None else "")
        s = s.replace("\n", " ").replace("|", "\\|")
        return s

    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join(["---"] * len(columns)) + " |"
    body = []
    for r in rows:
        body.append("| " + " | ".join(esc(r.get(c, "")) for c in columns) + " |")
    return "\n".join([header, sep, *body])


def _collect_columns(rows: list[dict[str, Any]], sample_size: int = 200) -> list[str]:
    cols: list[str] = []
    for r in rows[:sample_size]:
        if not isinstance(r, dict):
            continue
        for c in r.keys():
            key = str(c or "")
            if not key or key.startswith("__"):
                continue
            if key not in cols:
                cols.append(key)
    return cols


def _choose_column(
    columns: list[str],
    preferred_terms: tuple[str, ...],
    *,
    banned_terms: tuple[str, ...] = (),
) -> str:
    for term in preferred_terms:
        for c in columns:
            if term in c and not any(b in c for b in banned_terms):
                return c
    return ""


def _parse_number_any(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return None
    s = s.replace(",", "").replace("，", "")
    s = re.sub(r"[^\d.\-]", "", s)
    if s in ("", "-", ".", "-."):
        return None
    try:
        return float(s)
    except Exception:
        return None


def _format_amount(val: float) -> str:
    return f"{val:,.2f}"


def _build_counter_table(counter: Counter[str], key_name: str, val_name: str, top_n: int = 5) -> str:
    if not counter:
        return "（无）"
    rows = [{key_name: k, val_name: v} for k, v in counter.most_common(top_n)]
    return to_markdown_table(rows, [key_name, val_name])


def _rank_with_amount(
    rows: list[dict[str, Any]],
    *,
    dim_col: str,
    amount_col: str,
    top_n: int = 5,
) -> str:
    if not dim_col:
        return "（无）"
    amount_by_key: dict[str, float] = {}
    count_by_key: Counter[str] = Counter()
    for r in rows:
        key = str(r.get(dim_col, "") or "").strip()
        if not key:
            continue
        count_by_key[key] += 1
        if amount_col:
            n = _parse_number_any(r.get(amount_col))
            if n is not None:
                amount_by_key[key] = amount_by_key.get(key, 0.0) + n
    if not count_by_key:
        return "（无）"
    if amount_col and amount_by_key:
        ranked = sorted(amount_by_key.items(), key=lambda x: x[1], reverse=True)[:top_n]
        rows_out = []
        for k, total_amt in ranked:
            rows_out.append({"维度": k, "金额合计": _format_amount(total_amt), "条数": int(count_by_key.get(k, 0))})
        return to_markdown_table(rows_out, ["维度", "金额合计", "条数"])
    rows_out = [{"维度": k, "条数": v} for k, v in count_by_key.most_common(top_n)]
    return to_markdown_table(rows_out, ["维度", "条数"])

def wants_table_output(instruction: str) -> bool:
    t = (instruction or "").strip().replace(" ", "")
    if not t:
        return False
    return any(x in t for x in ("表格", "表格输出", "列出", "清单", "导出", "表格给我", "表格输出出来"))

def extract_max_rows_from_text(instruction: str) -> int | None:
    """从自然语言里提取“最多/前 N 条”等限制，用于加速查询。"""
    t = (instruction or "").strip().lower().replace(" ", "")
    if not t:
        return None

    # 示例：前50条 / 最多100行 / limit200 / 100条以内
    m = re.search(r"(前|最多|至多|不超过|limit)(\d{1,5})(条|行|条记录|行记录)?", t)
    if not m:
        m = re.search(r"(\d{1,5})(条|行)(以内|以下)", t)
    if not m:
        return None

    try:
        if m.group(1).isdigit():
            n = int(m.group(1))
        else:
            n = int(m.group(2))
    except Exception:
        return None

    if n <= 0:
        return None
    return max(10, min(n, 5000))

def is_howto_query(instruction: str) -> bool:
    """识别「如何查询/怎么查」说明类请求，避免误触发真实大查询。"""
    t = (instruction or "").strip().replace(" ", "")
    if not t:
        return False
    if ("如何" in t or "怎么" in t or "如何做" in t or "怎么做" in t) and ("查询" in t or "查看" in t):
        # 明确“帮我查/查一下/统计/分析”等属于“要结果”，不走 howto
        negative = ("帮我查", "查一下", "查询一下", "统计", "分析", "对比", "汇总", "今年收入", "今年收款", "哪些商机", "有哪些商机")
        if any(n in t for n in negative):
            return False
        return True
    return False

def is_open_document_request(instruction: str) -> bool:
    text = (instruction or "").strip()
    if not text:
        return False
    open_words = ("打开", "进入", "跳转", "查看")
    target_words = ("单据", "详情", "详情页", "页面", "记录")
    return any(w in text for w in open_words) and any(w in text for w in target_words)

def extract_open_record_hint(instruction: str) -> str:
    text = (instruction or "").strip()
    if not text:
        return ""
    patterns = [
        r"(?:打开|进入|查看)\s*([^\n，。,；;]{2,80}?)(?:的)?(?:单据|详情|详情页|页面)",
        r"(?:把|将)\s*([^\n，。,；;]{2,80}?)(?:打开|展开)",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            return m.group(1).strip(" “\"”'‘’")
    return ""

def extract_open_index_hint(instruction: str) -> int | None:
    text = (instruction or "").strip().replace(" ", "")
    if not text:
        return None
    mapping = {"第一条": 1, "第1条": 1, "第二条": 2, "第2条": 2, "第三条": 3, "第3条": 3}
    for k, v in mapping.items():
        if k in text:
            return v
    m = re.search(r"第(\d{1,3})条", text)
    if not m:
        return None
    idx = int(m.group(1))
    return idx if idx > 0 else None

def to_abs_http_url(raw_url: str, *, system_url: str) -> str:
    candidate = (raw_url or "").strip()
    if not candidate:
        return ""
    if candidate.startswith("//"):
        candidate = "https:" + candidate
    parsed = urlparse(candidate)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return candidate
    if candidate.startswith("/"):
        base = (system_url or "").strip()
        if not base:
            return ""
        try:
            parsed_base = urlparse(base)
            origin = f"{parsed_base.scheme}://{parsed_base.netloc}" if parsed_base.scheme and parsed_base.netloc else base
            return urljoin(origin.rstrip("/") + "/", candidate.lstrip("/"))
        except Exception:
            return ""
    return ""

def pick_row_open_url(row: dict[str, Any], *, system_url: str) -> str:
    for key in OPEN_URL_KEYS:
        value = row.get(key)
        if value in (None, ""):
            continue
        abs_url = to_abs_http_url(str(value), system_url=system_url)
        if abs_url:
            return abs_url
    return ""

def build_open_actions_from_results(
    *,
    instruction: str,
    system_url: str,
    per_menu: list[dict[str, Any]],
    allow_fallback: bool = True,
) -> list[dict[str, Any]]:
    if not is_open_document_request(instruction):
        return []
    record_hint = extract_open_record_hint(instruction)
    index_hint = extract_open_index_hint(instruction)
    candidates: list[tuple[str, str, str]] = []
    fallback_menu_url = to_abs_http_url(system_url, system_url=system_url)

    for menu_item in per_menu or []:
        menu_name = str(menu_item.get("menu") or menu_item.get("keyword") or "目标菜单")
        rows = [r for r in (menu_item.get("rows") or []) if isinstance(r, dict)]
        for row in rows:
            open_url = pick_row_open_url(row, system_url=system_url)
            if not open_url:
                continue
            record_name = str(
                row.get("商机名称")
                or row.get("项目名称")
                or row.get("标题")
                or row.get("名称")
                or row.get("客户名称")
                or ""
            ).strip()
            candidates.append((open_url, record_name, menu_name))

    # 1) 先按单据名称命中
    if record_hint:
        for open_url, record_name, menu_name in candidates:
            if record_name and record_hint in record_name:
                return [{
                    "type": "open_url",
                    "url": open_url,
                    "title": f"打开{record_name}详情",
                    "label": f"打开单据：{record_name}",
                    "menu": menu_name,
                    "auto_open": True,
                }]

    # 2) 再按“第 N 条”
    if index_hint and len(candidates) >= index_hint:
        open_url, record_name, menu_name = candidates[index_hint - 1]
        label = f"打开单据：第{index_hint}条"
        if record_name:
            label = f"打开单据：{record_name}"
        return [{
            "type": "open_url",
            "url": open_url,
            "title": f"打开{menu_name}详情",
            "label": label,
            "menu": menu_name,
            "auto_open": True,
        }]

    # 3) 只有一个可打开链接时直接打开
    if len(candidates) == 1:
        open_url, record_name, menu_name = candidates[0]
        label = f"打开单据：{record_name}" if record_name else f"打开{menu_name}详情"
        return [{
            "type": "open_url",
            "url": open_url,
            "title": label,
            "label": label,
            "menu": menu_name,
            "auto_open": True,
        }]

    # 4) 没拿到记录级链接，退化为打开系统入口页（至少能在对话中一键跳转）
    if allow_fallback and fallback_menu_url:
        return [{
            "type": "open_url",
            "url": fallback_menu_url,
            "title": "打开aPaaS系统",
            "label": "打开系统页（未定位到记录级链接）",
            "auto_open": True,
        }]
    return []

def extract_previous_apaas_menus(
    context: dict[str, Any],
    *,
    system_id: str | None = None,
) -> list[dict[str, Any]]:
    prev = (context or {}).get("previous_query_data")
    if not isinstance(prev, dict):
        return []
    chosen: list[dict[str, Any]] = []
    for payload in prev.values():
        if not isinstance(payload, dict):
            continue
        if payload.get("agent_name") != "apaas_agent":
            continue
        meta = payload.get("metadata") or {}
        if system_id and meta.get("system_id") and meta.get("system_id") != system_id:
            continue
        data = payload.get("data") or {}
        menus = data.get("menus") if isinstance(data, dict) else None
        if isinstance(menus, list) and menus:
            chosen = menus
    return chosen

async def generate_multi_menu_summary(
    instruction: str,
    system_name: str,
    per_menu: list[dict[str, Any]],
    missing_keywords: list[str],
    suggestions: dict[str, list[str]],
) -> str:
    """将多个菜单的数据分析合并输出，且把“找不到菜单”的情况转为可执行建议。"""
    # 特判：月度“预计开票/开票”问题统一走确定性输出，避免 LLM 把 total/fetched 误当过滤结果。
    if is_invoice_plan_question(instruction):
        return build_invoice_plan_table_summary(
            instruction=instruction,
            system_name=system_name,
            per_menu=per_menu,
        )
    todo_related = bool(per_menu) and all(
        (m.get("menu_type") or "").upper() in TODO_MENU_TYPES
        for m in per_menu
        if isinstance(m, dict) and not m.get("skipped")
    )
    if todo_related:
        return build_todo_menu_summary(
            instruction=instruction,
            system_name=system_name,
            per_menu=per_menu,
            missing_keywords=missing_keywords,
            suggestions=suggestions,
        )

    sys_label = f"「{system_name}」" if system_name else "aPaaS"

    blocks = []
    for m in per_menu:
        menu_name = m.get("menu") or ""
        if m.get("skipped"):
            blocks.append(f"- {menu_name or m.get('keyword')}: 跳过（{m.get('skipped')}）")
            continue
        blocks.append(
            f"- {menu_name}：总量 {m.get('total')}，本次拉取 {m.get('fetched')}（truncated={m.get('truncated')}），过滤后 {m.get('filtered_count')}。过滤条件: {m.get('filter') or '（无）'}"
        )

    missing_text = ""
    if missing_keywords:
        parts = []
        for kw in missing_keywords:
            cands = suggestions.get(kw) or []
            if cands:
                parts.append(f"{kw} -> 候选: {', '.join(cands[:3])}")
            else:
                parts.append(f"{kw} -> 无候选")
        missing_text = "未精确匹配的菜单关键词:\n" + "\n".join(f"- {p}" for p in parts) + "\n\n"

    # 给 LLM 的样本（每个菜单最多 5 行）
    sample_lines = []
    for m in per_menu:
        rows = m.get("rows") or []
        if not rows:
            continue
        sample_lines.append(f"菜单: {m.get('menu')}（展示最多5行）")
        for i, row in enumerate(rows[:5], start=1):
            kv = ", ".join([f"{k}:{v}" for k, v in row.items()])
            sample_lines.append(f"  [{i}] {kv}")
    sample_text = "\n".join(sample_lines) if sample_lines else "（无数据样本）"

    llm = get_llm()
    resp = await llm.ainvoke([
        SystemMessage(content=(
            f"你是数据分析助手。数据来源系统名称是 {sys_label}。"
            "请按用户请求给出分析结论、关键指标/趋势，并给出下一步建议。"
            "如果部分菜单未找到，请给出基于候选菜单的可执行方案（不要只说“未找到”）。"
        )),
        HumanMessage(content=(
            f"用户请求: {instruction}\n\n"
            f"系统: {sys_label}\n"
            f"已解析菜单与数据摘要:\n" + "\n".join(blocks) + "\n\n"
            f"{missing_text}"
            f"数据样本:\n{sample_text}\n\n"
            "请输出:\n"
            "1) 结论摘要（面向业务）\n"
            "2) 关键发现（条目）\n"
            "3) 数据口径/假设（如果有使用候选菜单或截断）\n"
            "4) 下一步建议（如何进一步补齐“商机/项目收入管理”等）\n"
        )),
    ])
    return resp.content

def build_todo_menu_summary(
    instruction: str,
    system_name: str,
    per_menu: list[dict[str, Any]],
    missing_keywords: list[str],
    suggestions: dict[str, list[str]],
) -> str:
    sys_label = f"「{system_name}」" if system_name else "aPaaS"
    menu_rows: list[dict[str, Any]] = []
    all_rows: list[dict[str, Any]] = []
    status_counter: Counter[str] = Counter()
    assignee_counter: Counter[str] = Counter()
    sample_rows: list[dict[str, Any]] = []

    for menu in per_menu:
        menu_name = str(menu.get("menu") or menu.get("keyword") or "未知菜单")
        rows = [r for r in (menu.get("rows") or []) if isinstance(r, dict)]
        # 待办统计优先用接口返回的 total，与系统实际条数一致；无 total 时用已拉取行数
        count = int(menu.get("total") or menu.get("filtered_count") or len(rows) or 0)
        menu_rows.append({"菜单": menu_name, "记录数": count})
        for row in rows:
            status = str(row.get("状态") or "").strip() or "未标注"
            assignee = str(row.get("处理人") or "").strip() or "未分配"
            status_counter[status] += 1
            assignee_counter[assignee] += 1
            all_rows.append(row)
            if len(sample_rows) < 10:
                sample_rows.append(row)

    total_count = sum(int(r.get("记录数") or 0) for r in menu_rows)
    count_only = is_todo_count_only_request(instruction)

    if count_only:
        lines = [
            f"{sys_label} 工单统计结果",
            "",
            f"当前工单总数：{total_count}",
            "",
            "菜单命中统计：",
            to_markdown_table(menu_rows, ["菜单", "记录数"]) if menu_rows else "（未命中可查询菜单）",
            "",
            "说明：以上为当前已接入并可访问菜单范围内的确定性计数结果。",
        ]
        if missing_keywords:
            lines.extend(["", "未精确匹配菜单关键词："])
            for kw in missing_keywords:
                cands = suggestions.get(kw) or []
                if cands:
                    lines.append(f"- {kw} -> 候选: {', '.join(cands[:3])}")
                else:
                    lines.append(f"- {kw} -> 无候选")
        return "\n".join(lines)

    lines = [
        f"{sys_label} 待办查询结果",
        "",
        f"总记录数：{total_count}",
        "",
        "菜单命中统计：",
        to_markdown_table(menu_rows, ["菜单", "记录数"]) if menu_rows else "（未命中可查询菜单）",
        "",
        "状态分布：",
    ]

    if status_counter:
        lines.append(
            to_markdown_table(
                [{"状态": k, "数量": v} for k, v in status_counter.most_common()],
                ["状态", "数量"],
            )
        )
    else:
        lines.append("（无状态数据）")

    include_assignee_detail = any(k in (instruction or "") for k in ("处理人", "负责人", "团队", "归属团队", "人员"))
    lines.extend(["", "处理人分布："])
    if assignee_counter:
        top_n = 10 if include_assignee_detail else 5
        lines.append(
            to_markdown_table(
                [{"处理人": k, "数量": v} for k, v in assignee_counter.most_common(top_n)],
                ["处理人", "数量"],
            )
        )
    else:
        lines.append("（无处理人数据）")

    lines.extend(["", "样例明细（最多10条）："])
    if sample_rows:
        sample_display: list[dict[str, Any]] = []
        for row in sample_rows:
            title = str(row.get("标题") or "").strip()
            link = str(row.get("链接") or "").strip()
            title_cell = title
            if link and (link.startswith("http://") or link.startswith("https://")):
                title_cell = f"[{title or '查看详情'}]({link})"
            sample_display.append(
                {
                    "菜单": row.get("菜单") or "",
                    "标题": title_cell,
                    "状态": row.get("状态") or "",
                    "处理人": row.get("处理人") or "",
                    "创建时间": row.get("创建时间") or "",
                    "更新时间": row.get("更新时间") or "",
                }
            )
        lines.append(
            to_markdown_table(
                sample_display,
                ["菜单", "标题", "状态", "处理人", "创建时间", "更新时间"],
            )
        )
    else:
        lines.append("（当前查询无明细记录）")

    if missing_keywords:
        lines.extend(["", "未精确匹配菜单关键词："])
        for kw in missing_keywords:
            cands = suggestions.get(kw) or []
            if cands:
                lines.append(f"- {kw} -> 候选: {', '.join(cands[:3])}")
            else:
                lines.append(f"- {kw} -> 无候选")

    lines.extend(["", "说明：以上为确定性统计结果，仅基于当前已接入并可访问的待办菜单数据。"])
    return "\n".join(lines)

def build_invoice_plan_table_summary(
    instruction: str,
    system_name: str,
    per_menu: list[dict[str, Any]],
) -> str:
    sys_label = f"「{system_name}」" if system_name else "aPaaS"
    ym = extract_year_month_hint(instruction)
    ym_text = f"{ym[0]}-{ym[1]:02d}" if ym else "（未识别月份）"
    _, _, invoice_label = detect_invoice_date_preference(instruction)

    # 找到第一个有数据的菜单
    chosen = None
    for m in per_menu:
        if m.get("rows"):
            chosen = m
            break

    if not chosen:
        lines = [
            f"{sys_label} {invoice_label}清单（{ym_text}）",
            "",
            "未能在已解析菜单中拿到可用数据。请检查：",
            "- 是否有权限访问「项目收入管理」等收入/开票相关菜单",
            "- 该菜单是否为 REPORT 类型（当前不支持）",
            "- 表单配置是否正常（能否在网页端打开列表页）",
            "",
            "本次菜单执行概况：",
        ]
        for m in per_menu:
            if m.get("skipped"):
                lines.append(f"- {m.get('menu') or m.get('keyword')}: 跳过（{m.get('skipped')}）")
            else:
                lines.append(
                    f"- {m.get('menu')}: total={m.get('total')} fetched={m.get('fetched')} "
                    f"filtered={m.get('filtered_count')} filter={m.get('filter')}"
                )
        return "\n".join(lines)

    rows = chosen.get("rows") or []
    mode_hint = str(chosen.get("invoice_mode") or "").strip().lower()
    if mode_hint == "issued":
        invoice_label = "已开票"
    elif mode_hint == "planned":
        invoice_label = "预计开票"

    cols_all = _collect_columns(rows)
    status_col = _choose_column(cols_all, ("付款状态", "开票状态", "发票状态", "状态"))
    biz_col = _choose_column(cols_all, ("所属业务线", "业务线", "归属业务线"))
    customer_col = _choose_column(
        cols_all,
        ("客户名称", "客户", "甲方"),
        banned_terms=("客户经理", "客户id", "客户ID", "客户编号"),
    )
    project_col = _choose_column(
        cols_all,
        ("项目名称", "项目", "商机名称", "合同名称"),
        banned_terms=("项目编号", "项目编码", "项目ID", "项目id"),
    )
    owner_col = _choose_column(
        cols_all,
        ("负责人", "客户经理", "销售", "归属团队", "团队", "AC归属团队", "部门", "owner"),
        banned_terms=("负责人ID", "负责人id", "编号", "ID"),
    )
    date_col = _choose_column(
        cols_all,
        ("预计开票日期", "开票日期", "预计开票", "收款日期", "日期"),
        banned_terms=("更新时间", "创建时间", "提交时间"),
    )

    amount_col = ""
    amount_candidates = [
        c for c in cols_all
        if any(k in c for k in ("阶段金额", "开票金额", "收入金额", "收款金额", "回款金额", "金额", "含税", "不含税"))
        and not any(k in c for k in ("税率", "金额占比", "比例", "完成率", "执行力"))
    ]
    best_score = -1
    for c in amount_candidates:
        base = 0
        if "阶段金额" in c:
            base += 100
        if "开票金额" in c:
            base += 90
        if "收入金额" in c:
            base += 80
        if "收款金额" in c or "回款金额" in c:
            base += 70
        if "金额" in c:
            base += 40
        valid = 0
        non_zero = 0
        for r in rows[:80]:
            n = _parse_number_any((r or {}).get(c))
            if n is None:
                continue
            valid += 1
            if abs(n) > 1e-9:
                non_zero += 1
        score = base + valid * 3 + non_zero
        if score > best_score and valid > 0:
            best_score = score
            amount_col = c

    amount_vals: list[float] = []
    amount_non_positive = 0
    if amount_col:
        for r in rows:
            n = _parse_number_any((r or {}).get(amount_col))
            if n is None:
                continue
            amount_vals.append(n)
            if n <= 0:
                amount_non_positive += 1

    status_counter: Counter[str] = Counter()
    biz_counter: Counter[str] = Counter()
    owner_counter: Counter[str] = Counter()
    if status_col:
        for r in rows:
            v = str((r or {}).get(status_col, "") or "").strip()
            if v:
                status_counter[v] += 1
    if biz_col:
        for r in rows:
            v = str((r or {}).get(biz_col, "") or "").strip()
            if v:
                biz_counter[v] += 1
    if owner_col:
        for r in rows:
            v = str((r or {}).get(owner_col, "") or "").strip()
            if v:
                owner_counter[v] += 1

    date_vals = []
    if date_col:
        for r in rows:
            d = parse_date_any((r or {}).get(date_col))
            if d:
                date_vals.append(d)

    anomalies: list[str] = []
    if amount_col:
        missing_amount = len(rows) - len(amount_vals)
        if missing_amount > 0:
            anomalies.append(f"{missing_amount} 条 `{amount_col}` 为空或不可解析")
        if amount_non_positive > 0:
            anomalies.append(f"{amount_non_positive} 条 `{amount_col}` <= 0（可能含红冲/作废记录）")
    if customer_col:
        missing_customer = sum(1 for r in rows if not str((r or {}).get(customer_col, "") or "").strip())
        if missing_customer > 0:
            anomalies.append(f"{missing_customer} 条 `{customer_col}` 为空")
    if status_counter:
        abnormal_status_count = 0
        for k, v in status_counter.items():
            if any(x in k for x in ("已申请", "驳回", "作废", "红冲", "异常", "失败")):
                abnormal_status_count += v
        if abnormal_status_count > 0:
            anomalies.append(f"{abnormal_status_count} 条处于异常/待处理状态（已申请/驳回/作废等）")

    cols = pick_invoice_columns(rows)
    md_table = to_markdown_table(rows[:100], cols)
    lines = [
        f"{sys_label} {invoice_label}清单（{ym_text}）",
        "",
        f"数据来源菜单：`{chosen.get('menu')}`",
        f"过滤条件：{chosen.get('filter')}",
        f"命中条数：{chosen.get('filtered_count')}",
    ]
    lines.extend(
        [
            "",
            "关键指标：",
            f"- 记录数：{len(rows)}",
            f"- 日期字段：{date_col or '（未识别）'}",
            (
                f"- 日期范围：{min(date_vals).strftime('%Y-%m-%d')} ~ {max(date_vals).strftime('%Y-%m-%d')}"
                if date_vals
                else "- 日期范围：（无可解析日期）"
            ),
            (
                f"- 金额汇总（`{amount_col}`）：{_format_amount(sum(amount_vals))}（均值 {_format_amount(sum(amount_vals) / len(amount_vals))}）"
                if amount_vals
                else "- 金额汇总：（未识别到可计算金额字段）"
            ),
        ]
    )
    lines.extend(
        [
            "",
            "状态分布：",
            _build_counter_table(status_counter, "状态", "数量", top_n=8),
            "",
            "业务线分布：",
            _build_counter_table(biz_counter, "业务线", "数量", top_n=8),
            "",
            "客户维度（Top5）：",
            _rank_with_amount(rows, dim_col=customer_col, amount_col=amount_col, top_n=5),
            "",
            "项目维度（Top5）：",
            _rank_with_amount(rows, dim_col=project_col, amount_col=amount_col, top_n=5),
            "",
            "负责人/团队维度（Top5）：",
            _build_counter_table(owner_counter, "负责人/团队", "数量", top_n=5),
            "",
            "异常与风险提示：",
        ]
    )
    if anomalies:
        lines.extend([f"- {x}" for x in anomalies])
    else:
        lines.append("- 暂未发现明显异常")
    lines.extend(
        [
        "",
        "表格（最多展示前 100 条）：",
        md_table,
        ]
    )
    if int(chosen.get("filtered_count") or 0) > 100:
        lines += [
            "",
            "如果你要我把全部结果导出为 CSV，请回复：`导出CSV`（我会生成可下载文件）。",
        ]
    return "\n".join(lines)

async def generate_summary(
    instruction: str,
    menu_name: str,
    total: int,
    rows: list,
    field_map: dict,
    filter_desc: str = "",
    system_name: str = "",
) -> str:
    """生成数据分析摘要。"""
    fields = list(field_map.values())[:20]
    filtered_count = len(rows)

    # 构建表格化的数据样本（而不是 JSON），更利于 LLM 理解
    sample_lines = []
    for i, row in enumerate(rows[:10]):
        parts = []
        for k, v in row.items():
            parts.append(f"{k}: {v}")
        sample_lines.append(f"  [{i+1}] {', '.join(parts)}")
    sample_text = "\n".join(sample_lines) if sample_lines else "（无数据）"

    filter_info = ""
    if filter_desc:
        filter_info = f"过滤条件: {filter_desc}\n"

    sys_label = f"「{system_name}」" if system_name else "aPaaS"
    llm = get_llm()
    resp = await llm.ainvoke([
        SystemMessage(content=(
            f"你是数据分析助手。数据来源系统名称是 {sys_label}，请在回复中使用这个名称。"
            f"不要使用其他系统名称（如 aPaaS-R&D）。"
        )),
        HumanMessage(content=(
            f"用户请求: {instruction}\n\n"
            f"数据来源: {sys_label} 系统 →「{menu_name}」表单\n"
            f"表单总数据: {total} 条\n"
            f"{filter_info}"
            f"过滤后: {filtered_count} 条\n"
            f"字段: {', '.join(fields)}\n"
            f"数据明细（前10条）:\n{sample_text}\n\n"
            f"请分析数据并给出简洁的总结和关键发现。"
            f"注意：过滤后的 {filtered_count} 条才是符合条件的数据，不要用总数 {total} 来回答。"
        )),
    ])
    return resp.content
