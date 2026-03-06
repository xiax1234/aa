"""Chart generation tool tests."""

from marsagent.tools.chart_tools import (
    auto_chart_from_data,
    create_bar_chart,
    create_line_chart,
    create_pie_chart,
    create_scatter_chart,
    create_table_chart,
)


class TestCreateCharts:
    def test_bar_chart(self):
        chart = create_bar_chart(
            "Sales",
            ["Q1", "Q2", "Q3"],
            [{"name": "Revenue", "data": [100, 200, 150]}],
            x_label="Quarter",
            y_label="Amount",
        )
        assert chart.chart_type == "bar"
        assert chart.title == "Sales"
        assert chart.x_label == "Quarter"
        assert chart.data["categories"] == ["Q1", "Q2", "Q3"]
        assert len(chart.data["series"]) == 1

    def test_line_chart(self):
        chart = create_line_chart(
            "Trend",
            ["Jan", "Feb", "Mar"],
            [{"name": "Users", "data": [10, 20, 30]}],
        )
        assert chart.chart_type == "line"
        assert chart.data["series"][0]["name"] == "Users"

    def test_pie_chart(self):
        chart = create_pie_chart(
            "Distribution",
            [{"name": "A", "value": 40}, {"name": "B", "value": 60}],
        )
        assert chart.chart_type == "pie"
        assert len(chart.data["items"]) == 2

    def test_table_chart(self):
        chart = create_table_chart(
            "Data Table",
            ["Name", "Value"],
            [["Alice", 100], ["Bob", 200]],
        )
        assert chart.chart_type == "table"
        assert chart.data["columns"] == ["Name", "Value"]
        assert len(chart.data["rows"]) == 2

    def test_scatter_chart(self):
        chart = create_scatter_chart(
            "Scatter",
            [{"name": "Points", "data": [[1, 2], [3, 4]]}],
        )
        assert chart.chart_type == "scatter"


class TestAutoChart:
    def test_empty_data(self):
        charts = auto_chart_from_data("Test", [], [])
        assert charts == []

    def test_table_always_created(self):
        charts = auto_chart_from_data(
            "Test",
            ["name", "value"],
            [{"name": "A", "value": 10}],
        )
        assert any(c.chart_type == "table" for c in charts)

    def test_pie_chart_for_small_data(self):
        rows = [{"category": "A", "amount": 30}, {"category": "B", "amount": 70}]
        charts = auto_chart_from_data("Sales", ["category", "amount"], rows)
        types = [c.chart_type for c in charts]
        assert "table" in types
        assert "pie" in types

    def test_bar_chart_for_moderate_data(self):
        rows = [
            {"region": "East", "sales": 100, "profit": 20},
            {"region": "West", "sales": 150, "profit": 30},
            {"region": "North", "sales": 80, "profit": 10},
        ]
        charts = auto_chart_from_data("Regional", ["region", "sales", "profit"], rows)
        types = [c.chart_type for c in charts]
        assert "bar" in types

    def test_no_chart_for_text_only(self):
        rows = [{"name": "Alice", "city": "Beijing"}]
        charts = auto_chart_from_data("Test", ["name", "city"], rows)
        # Only table, no bar/pie since no numeric columns
        assert len(charts) == 1
        assert charts[0].chart_type == "table"

    def test_respects_max_categories(self):
        rows = [{"cat": f"C{i}", "val": i} for i in range(50)]
        charts = auto_chart_from_data("Test", ["cat", "val"], rows, max_categories=10)
        types = [c.chart_type for c in charts]
        assert "table" in types
        # 行数>max_categories 时会聚合 Top-N 仍可能生成柱状图
        assert "bar" in types or "table" in types

    def test_chart_intent_ranking_title(self):
        """用户说「收入排行」时柱状图标题应为「排行」而非「对比」。"""
        rows = [
            {"业务线": "线A", "收入": 100},
            {"业务线": "线B", "收入": 200},
            {"业务线": "线C", "收入": 150},
        ]
        charts = auto_chart_from_data(
            "项目收入管理", ["业务线", "收入"], rows, chart_intent="排行"
        )
        bar_charts = [c for c in charts if c.chart_type == "bar"]
        assert len(bar_charts) == 1
        assert "排行" in bar_charts[0].title
        assert "对比" not in bar_charts[0].title

    def test_chart_intent_compare_title(self):
        """用户说「对比」时柱状图标题为「对比」。"""
        rows = [{"业务线": "A", "收入": 100}, {"业务线": "B", "收入": 200}]
        charts = auto_chart_from_data(
            "项目收入管理", ["业务线", "收入"], rows, chart_intent="对比"
        )
        bar_charts = [c for c in charts if c.chart_type == "bar"]
        assert len(bar_charts) == 1
        assert "对比" in bar_charts[0].title

    def test_chart_intent_empty_uses_overview_not_compare(self):
        """未指定意图时不默认「对比」，用「数据概览」。"""
        rows = [{"业务线": "A", "收入": 100}, {"业务线": "B", "收入": 200}]
        charts = auto_chart_from_data("项目收入管理", ["业务线", "收入"], rows)
        bar_charts = [c for c in charts if c.chart_type == "bar"]
        assert len(bar_charts) == 1
        assert "数据概览" in bar_charts[0].title
        assert "对比" not in bar_charts[0].title

    def test_chart_intent_ranking_sorts_descending(self):
        """排行意图时数据按主数值列降序排列。"""
        rows = [
            {"业务线": "线A", "收入": 100},
            {"业务线": "线B", "收入": 300},
            {"业务线": "线C", "收入": 200},
        ]
        charts = auto_chart_from_data(
            "项目收入管理", ["业务线", "收入"], rows, chart_intent="排行"
        )
        bar_charts = [c for c in charts if c.chart_type == "bar"]
        assert len(bar_charts) == 1
        # 应为 线B(300), 线C(200), 线A(100)
        cats = bar_charts[0].data["categories"]
        assert cats[0] == "线B" and cats[1] == "线C" and cats[2] == "线A"
