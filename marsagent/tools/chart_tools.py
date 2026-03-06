"""图表生成工具：将数据转为可视化图表配置。"""

from __future__ import annotations

import base64
import io
from typing import Any

from marsagent.models.schemas import ChartData
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


def create_bar_chart(
    title: str,
    categories: list[str],
    series: list[dict[str, Any]],
    x_label: str = "",
    y_label: str = "",
) -> ChartData:
    """创建柱状图配置。"""
    return ChartData(
        chart_type="bar",
        title=title,
        x_label=x_label,
        y_label=y_label,
        data={
            "categories": categories,
            "series": series,
        },
    )


def create_line_chart(
    title: str,
    categories: list[str],
    series: list[dict[str, Any]],
    x_label: str = "",
    y_label: str = "",
) -> ChartData:
    """创建折线图配置。"""
    return ChartData(
        chart_type="line",
        title=title,
        x_label=x_label,
        y_label=y_label,
        data={
            "categories": categories,
            "series": series,
        },
    )


def create_pie_chart(
    title: str,
    items: list[dict[str, Any]],
) -> ChartData:
    """创建饼图配置。"""
    return ChartData(
        chart_type="pie",
        title=title,
        data={"items": items},
    )


def create_table_chart(
    title: str,
    columns: list[str],
    rows: list[list[Any]],
) -> ChartData:
    """创建表格图。"""
    return ChartData(
        chart_type="table",
        title=title,
        data={
            "columns": columns,
            "rows": rows,
        },
    )


def create_scatter_chart(
    title: str,
    series: list[dict[str, Any]],
    x_label: str = "",
    y_label: str = "",
) -> ChartData:
    """创建散点图配置。"""
    return ChartData(
        chart_type="scatter",
        title=title,
        x_label=x_label,
        y_label=y_label,
        data={"series": series},
    )


def _try_parse_number(val: Any) -> float | None:
    """尝试将值解析为数字，支持字符串形式的数字、带逗号/百分号等。"""
    if isinstance(val, (int, float)):
        return float(val)
    if not isinstance(val, str):
        return None
    s = val.strip().replace(",", "").replace("，", "")
    if s.endswith("%"):
        try:
            return float(s[:-1])
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def _detect_numeric_cols(
    columns: list[str],
    rows: list[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """多行采样检测数值列和文本列，比只看第一行更准确。"""
    sample = rows[:min(20, len(rows))]
    numeric_cols = []
    text_cols = []
    for col in columns:
        num_count = 0
        non_empty = 0
        for row in sample:
            val = row.get(col)
            if val is None or val == "":
                continue
            non_empty += 1
            if _try_parse_number(val) is not None:
                num_count += 1
        # 超过 60% 非空值是数字 → 数值列
        if non_empty > 0 and num_count / non_empty >= 0.6:
            numeric_cols.append(col)
        else:
            text_cols.append(col)
    return numeric_cols, text_cols


def _safe_num(val: Any) -> float:
    """安全取数值，解析失败返回 0。"""
    n = _try_parse_number(val)
    return n if n is not None else 0.0


def _pick_best_category_col(text_cols: list[str], rows: list[dict[str, Any]]) -> str:
    """从文本列中选最适合做分类轴的列（唯一值数量适中的优先）。"""
    if len(text_cols) == 1:
        return text_cols[0]
    best = text_cols[0]
    best_score = 0
    for col in text_cols:
        unique = len({str(row.get(col, "")) for row in rows})
        # 唯一值在 2~30 之间最适合做分类轴
        score = min(unique, 30) if 2 <= unique <= 100 else 0
        if score > best_score:
            best_score = score
            best = col
    return best


def auto_chart_from_data(
    title: str,
    columns: list[str],
    rows: list[dict[str, Any]],
    max_categories: int = 50,
    chart_intent: str = "",
) -> list[ChartData]:
    """根据数据自动推断并生成合适的图表。

    chart_intent: 用户意图，用于柱状图标题与排序，不默认输出「对比」分析报表。
    含「排行」「排名」→ 标题「排行」且按主数值降序；含「对比」→「对比」；否则→「数据概览」。
    """
    charts: list[ChartData] = []

    if not rows or not columns:
        return charts

    # 始终添加表格
    table_rows = [[row.get(c, "") for c in columns] for row in rows[:100]]
    charts.append(create_table_chart(title, columns, table_rows))

    # 多行采样检测数值列
    numeric_cols, text_cols = _detect_numeric_cols(columns, rows)

    if not numeric_cols or not text_cols:
        return charts

    category_col = _pick_best_category_col(text_cols, rows)

    # ── 行数过多时按分类列聚合 Top-N ──
    display_rows = rows
    aggregated = False
    if len(rows) > max_categories:
        # 按 category_col 分组求和
        agg: dict[str, dict[str, float]] = {}
        for row in rows:
            key = str(row.get(category_col, "未填写") or "未填写")
            if key not in agg:
                agg[key] = {col: 0.0 for col in numeric_cols}
            for col in numeric_cols:
                agg[key][col] += _safe_num(row.get(col))

        # 按第一个数值列降序取 Top-N
        primary = numeric_cols[0]
        sorted_keys = sorted(agg.keys(), key=lambda k: agg[k][primary], reverse=True)
        top_keys = sorted_keys[:max_categories]

        display_rows = []
        for key in top_keys:
            r = {category_col: key, **agg[key]}
            display_rows.append(r)
        aggregated = True

    # 用户要「排行/排名」且未聚合时，按主数值列降序排序
    want_ranking = "排行" in chart_intent or "排名" in chart_intent
    if want_ranking and not aggregated and len(display_rows) > 1:
        primary = numeric_cols[0]
        display_rows = sorted(display_rows, key=lambda r: _safe_num(r.get(primary)), reverse=True)

    categories = [str(row.get(category_col, "") or "未填写") for row in display_rows]
    suffix = f"（Top {max_categories}汇总）" if aggregated else ""

    # 柱状图标题：按意图，不默认「对比」
    if want_ranking:
        bar_title_suffix = "排行"
    elif "对比" in chart_intent:
        bar_title_suffix = "对比"
    else:
        bar_title_suffix = "数据概览"

    # ── 饼图：≤15 行 + ≤3 个数值列 ──
    if len(display_rows) <= 15 and len(numeric_cols) <= 3:
        for nc in numeric_cols[:1]:  # 饼图只取主数值列
            items = [
                {"name": str(row.get(category_col, "") or "未填写"), "value": _safe_num(row.get(nc))}
                for row in display_rows
            ]
            # 过滤掉全 0 的
            if any(item["value"] != 0 for item in items):
                pie_title = f"{title} - {nc}分布" if len(numeric_cols) > 1 else f"{title} - 分布"
                charts.append(create_pie_chart(pie_title, items))

    # ── 柱状图（标题随意图，不再强制「对比」）──
    series_bar = [
        {
            "name": col,
            "data": [_safe_num(row.get(col)) for row in display_rows],
        }
        for col in numeric_cols
    ]
    if (not aggregated) and any(any(v != 0 for v in s["data"]) for s in series_bar):
        charts.append(create_bar_chart(f"{title} - {bar_title_suffix}{suffix}", categories, series_bar))

    # ── 折线图：多行（>5）+ 有时间序列特征时额外生成 ──
    if len(display_rows) > 5:
        # 简单判断分类列是否有时间特征
        sample_cats = categories[:5]
        looks_like_time = any(
            any(kw in str(c) for kw in ("月", "季", "年", "周", "Q", "月份", "-", "/", "2024", "2025", "2026"))
            for c in sample_cats
        )
        if looks_like_time:
            series_line = [
                {
                    "name": col,
                    "data": [_safe_num(row.get(col)) for row in display_rows],
                }
                for col in numeric_cols
            ]
            charts.append(create_line_chart(f"{title} - 趋势{suffix}", categories, series_line))

    return charts


def render_chart_to_image(chart: ChartData) -> str | None:
    """使用 Matplotlib 将图表渲染为图片（base64 编码）。"""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.rcParams["font.sans-serif"] = ["SimHei", "Arial Unicode MS", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        fig, ax = plt.subplots(figsize=(10, 6))

        if chart.chart_type == "bar":
            categories = chart.data.get("categories", [])
            for s in chart.data.get("series", []):
                ax.bar(categories, s["data"], label=s.get("name", ""))
            ax.legend()

        elif chart.chart_type == "line":
            categories = chart.data.get("categories", [])
            for s in chart.data.get("series", []):
                ax.plot(categories, s["data"], label=s.get("name", ""), marker="o")
            ax.legend()

        elif chart.chart_type == "pie":
            items = chart.data.get("items", [])
            labels = [i["name"] for i in items]
            values = [i["value"] for i in items]
            ax.pie(values, labels=labels, autopct="%1.1f%%")

        ax.set_title(chart.title)
        if chart.x_label:
            ax.set_xlabel(chart.x_label)
        if chart.y_label:
            ax.set_ylabel(chart.y_label)

        plt.tight_layout()

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=100)
        plt.close(fig)
        buf.seek(0)
        return base64.b64encode(buf.read()).decode()

    except Exception as e:
        logger.warning("chart_render_failed", error=str(e))
        return None
