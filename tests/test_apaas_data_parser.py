from datetime import date

from marsagent.agents.apaas.data_parser import (
    build_invoice_plan_table_summary,
    convert_value,
    detect_invoice_date_preference,
    extract_max_rows_from_text,
    extract_year_month_hint,
    filter_invoice_plan_rows,
    is_howto_query,
    is_invoice_plan_question,
    month_range,
    parse_date_any,
    to_markdown_table,
    wants_table_output,
)


def test_extract_year_month_hint_explicit() -> None:
    assert extract_year_month_hint("2026年2月") == (2026, 2)


def test_extract_year_month_hint_relative() -> None:
    result = extract_year_month_hint("本月数据")
    assert result is not None
    assert result[1] == date.today().month


def test_extract_year_month_hint_none() -> None:
    assert extract_year_month_hint("查一下商机") is None


def test_month_range_feb() -> None:
    start, end = month_range(2026, 2)
    assert start == "2026-02-01"
    assert end == "2026-02-28"


def test_is_invoice_plan_question_yes() -> None:
    assert is_invoice_plan_question("2月预计开票清单") is True


def test_is_invoice_plan_question_no() -> None:
    assert is_invoice_plan_question("查一下商机") is False


def test_detect_invoice_date_preference_issued() -> None:
    mode, prefer, label = detect_invoice_date_preference("请查本月已开票明细")
    assert mode == "issued"
    assert prefer == "开票"
    assert label == "已开票"


def test_detect_invoice_date_preference_planned() -> None:
    mode, prefer, label = detect_invoice_date_preference("请查本月预计开票明细")
    assert mode == "planned"
    assert prefer == "预计开票"
    assert label == "预计开票"


def test_filter_invoice_plan_rows_issued_should_keep_only_issued_status() -> None:
    rows = [
        {"付款状态": "未开票", "预计开票日期": "2026-02-10", "所属业务线": "aPaaS业务线"},
        {"付款状态": "已开票", "预计开票日期": "2026-02-10", "所属业务线": "aPaaS业务线"},
        {"付款状态": "已收款", "预计开票日期": "2026-02-10", "所属业务线": "aPaaS业务线"},
    ]
    filtered, desc = filter_invoice_plan_rows(
        rows=rows,
        year=2026,
        month=2,
        prefer_field_contains="开票",
        business_line_hint="aPaaS",
        invoice_mode="issued",
    )
    assert len(filtered) == 1
    assert filtered[0]["付款状态"] == "已开票"
    assert "口径=issued" in desc


def test_parse_date_any_string() -> None:
    dt = parse_date_any("2026-02-18")
    assert dt is not None
    assert dt.year == 2026


def test_parse_date_any_timestamp_ms() -> None:
    dt = parse_date_any(1767225600000)
    assert dt is not None
    assert dt.year >= 2025


def test_parse_date_any_none() -> None:
    assert parse_date_any(None) is None
    assert parse_date_any("") is None


def test_to_markdown_table_basic() -> None:
    rows = [{"名称": "A", "数量": 10}]
    result = to_markdown_table(rows, ["名称", "数量"])
    assert "| 名称 | 数量 |" in result
    assert "| A | 10 |" in result


def test_to_markdown_table_empty() -> None:
    assert to_markdown_table([], ["a"]) == "（无）"


def test_convert_value_dict_label() -> None:
    assert convert_value({"label": "已完成"}) == "已完成"


def test_convert_value_list() -> None:
    result = convert_value([{"label": "A"}, {"label": "B"}])
    assert "A" in result and "B" in result


def test_convert_value_none() -> None:
    assert convert_value(None) is None


def test_extract_max_rows_from_text_found() -> None:
    assert extract_max_rows_from_text("前50条") == 50


def test_extract_max_rows_from_text_none() -> None:
    assert extract_max_rows_from_text("查一下数据") is None


def test_wants_table_output_yes() -> None:
    assert wants_table_output("请用表格输出") is True


def test_wants_table_output_no() -> None:
    assert wants_table_output("分析一下") is False


def test_is_howto_query_yes() -> None:
    assert is_howto_query("如何查询商机数据") is True


def test_is_howto_query_no() -> None:
    assert is_howto_query("帮我查一下商机") is False


def test_build_invoice_plan_table_summary_contains_multi_dimensions() -> None:
    per_menu = [
        {
            "menu": "项目收入管理",
            "rows": [
                {
                    "所属业务线": "aPaaS业务线",
                    "客户名称": "客户A",
                    "项目名称": "项目甲",
                    "预计开票日期": "2026-02-10",
                    "付款状态": "未开票",
                    "阶段金额": "1000",
                    "负责人": "张三",
                },
                {
                    "所属业务线": "aPaaS业务线",
                    "客户名称": "客户B",
                    "项目名称": "项目乙",
                    "预计开票日期": "2026-02-12",
                    "付款状态": "已开票",
                    "阶段金额": "2000",
                    "负责人": "李四",
                },
                {
                    "所属业务线": "aPaaS业务线",
                    "客户名称": "客户A",
                    "项目名称": "项目甲",
                    "预计开票日期": "2026-02-15",
                    "付款状态": "已申请",
                    "阶段金额": "0",
                    "负责人": "张三",
                },
            ],
            "filter": "字段=预计开票日期；时间范围=2026-02-01~2026-02-28；命中=3；口径=planned",
            "filtered_count": 3,
            "invoice_mode": "planned",
        }
    ]
    out = build_invoice_plan_table_summary(
        instruction="帮我查一下项目收入管理中aPaaS业务线的2月份预计开票的有哪些",
        system_name="aPaaS业务线",
        per_menu=per_menu,
    )
    assert "关键指标：" in out
    assert "状态分布：" in out
    assert "客户维度（Top5）：" in out
    assert "项目维度（Top5）：" in out
    assert "负责人/团队维度（Top5）：" in out
    assert "异常与风险提示：" in out
    assert "金额汇总（`阶段金额`）：3,000.00" in out


def test_build_invoice_plan_table_summary_no_amount_field() -> None:
    per_menu = [
        {
            "menu": "项目收入管理",
            "rows": [
                {"客户名称": "客户A", "预计开票日期": "2026-02-10", "付款状态": "未开票"},
                {"客户名称": "客户B", "预计开票日期": "2026-02-12", "付款状态": "已开票"},
            ],
            "filter": "字段=预计开票日期；时间范围=2026-02-01~2026-02-28；命中=2；口径=planned",
            "filtered_count": 2,
            "invoice_mode": "planned",
        }
    ]
    out = build_invoice_plan_table_summary(
        instruction="查2月预计开票",
        system_name="aPaaS业务线",
        per_menu=per_menu,
    )
    assert "金额汇总：（未识别到可计算金额字段）" in out
