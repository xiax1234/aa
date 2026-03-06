from __future__ import annotations

from datetime import date

from marsagent.agents.apaas_agent import APaaSAgent


def test_normalize_todo_rows_with_cn_keys() -> None:
    agent = APaaSAgent()
    rows = [
        {
            "任务标题": "合同审批-华北",
            "任务状态": "待处理",
            "当前处理人": "张三",
            "创建时间": "2026-02-15 09:00:00",
            "详情链接": "https://x/a/1",
        }
    ]
    norm = agent._normalize_todo_rows(rows, "流程中心/我的待办")
    assert len(norm) == 1
    item = norm[0]
    assert item["标题"] == "合同审批-华北"
    assert item["状态"] == "待处理"
    assert item["处理人"] == "张三"
    assert item["菜单"] == "流程中心/我的待办"
    assert item["链接"] == "https://x/a/1"


def test_normalize_todo_rows_with_en_keys() -> None:
    agent = APaaSAgent()
    rows = [
        {
            "title": "采购审批-上海",
            "status": "TODO",
            "assignee": "lisi",
            "createdAt": "2026-02-14T10:00:00",
            "detailUrl": "https://x/a/2",
        }
    ]
    norm = agent._normalize_todo_rows(rows, "流程中心/我的待办")
    assert len(norm) == 1
    item = norm[0]
    assert item["标题"] == "采购审批-上海"
    assert item["状态"] == "TODO"
    assert item["处理人"] == "lisi"
    assert item["菜单"] == "流程中心/我的待办"
    assert item["链接"] == "https://x/a/2"


def test_build_todo_menu_summary_with_deterministic_stats() -> None:
    summary = APaaSAgent._build_todo_menu_summary(
        instruction="请按状态和处理人统计我的待办",
        system_name="aPaaS业务线",
        per_menu=[
            {
                "menu": "我的待办",
                "menu_type": "TODO",
                "filtered_count": 3,
                "rows": [
                    {"菜单": "我的待办", "标题": "审批A", "状态": "待处理", "处理人": "张三", "创建时间": "2026-02-01", "更新时间": ""},
                    {"菜单": "我的待办", "标题": "审批B", "状态": "待处理", "处理人": "李四", "创建时间": "2026-02-02", "更新时间": ""},
                    {"菜单": "我的待办", "标题": "审批C", "状态": "已完成", "处理人": "张三", "创建时间": "2026-02-03", "更新时间": ""},
                ],
            }
        ],
        missing_keywords=[],
        suggestions={},
    )
    assert "总记录数：3" in summary
    assert "状态分布" in summary
    assert "待处理" in summary
    assert "处理人分布" in summary
    assert "张三" in summary
    assert "样例明细" in summary


def test_build_todo_menu_summary_handles_empty_rows() -> None:
    summary = APaaSAgent._build_todo_menu_summary(
        instruction="查看我的待办",
        system_name="aPaaS业务线",
        per_menu=[{"menu": "我的待办", "menu_type": "TODO", "filtered_count": 0, "rows": []}],
        missing_keywords=[],
        suggestions={},
    )
    assert "总记录数：0" in summary
    assert "当前查询无明细记录" in summary


def test_build_todo_menu_summary_count_only_query() -> None:
    summary = APaaSAgent._build_todo_menu_summary(
        instruction="查一下目前有多少个工单",
        system_name="aPaaS业务线",
        per_menu=[
            {
                "menu": "工单",
                "menu_type": "TODO",
                "filtered_count": 5,
                "rows": [
                    {"菜单": "工单", "标题": "A", "状态": "待处理", "处理人": "张三"},
                    {"菜单": "工单", "标题": "B", "状态": "已完成", "处理人": "李四"},
                ],
            }
        ],
        missing_keywords=[],
        suggestions={},
    )
    assert "当前工单总数：5" in summary
    assert "菜单命中统计" in summary
    assert "处理人分布" not in summary
    assert "样例明细" not in summary


def test_build_open_actions_from_results_prefers_record_name_match() -> None:
    actions = APaaSAgent._build_open_actions_from_results(
        instruction="请帮我打开约策德乐（上海）医药有限公司的单据详情",
        system_url="https://apaas.example.com/app/demo/",
        per_menu=[
            {
                "menu": "客户主数据",
                "rows": [
                    {"客户名称": "招商局投资发展有限公司", "链接": "https://apaas.example.com/doc/1"},
                    {"客户名称": "约策德乐（上海）医药有限公司", "链接": "https://apaas.example.com/doc/2"},
                ],
            }
        ],
    )
    assert len(actions) == 1
    assert actions[0]["type"] == "open_url"
    assert actions[0]["url"] == "https://apaas.example.com/doc/2"
    assert actions[0]["auto_open"] is True


def test_build_open_actions_from_results_falls_back_to_system_url() -> None:
    actions = APaaSAgent._build_open_actions_from_results(
        instruction="打开这条单据详情",
        system_url="https://apaas.example.com/app/demo/",
        per_menu=[{"menu": "客户主数据", "rows": [{"客户名称": "A公司"}]}],
    )
    assert len(actions) == 1
    assert actions[0]["type"] == "open_url"
    assert actions[0]["url"] == "https://apaas.example.com/app/demo/"


def test_extract_previous_apaas_menus_filters_by_system() -> None:
    menus = APaaSAgent._extract_previous_apaas_menus(
        {
            "previous_query_data": {
                "step0": {
                    "agent_name": "apaas_agent",
                    "data": {"menus": [{"menu": "商机管理"}]},
                    "metadata": {"system_id": "sys_a"},
                },
                "step1": {
                    "agent_name": "db_agent",
                    "data": {"rows": []},
                    "metadata": {},
                },
            }
        },
        system_id="sys_a",
    )
    assert menus == [{"menu": "商机管理"}]


def test_apply_deterministic_filters_forecast_and_business_line() -> None:
    rows = [
        {"所属业务线": "aPaaS业务线", "商机分类": "Forecast", "商机编号": "S1"},
        {"所属业务线": "iPaaS业务线", "商机分类": "Forecast", "商机编号": "S2"},
        {"所属业务线": "aPaaS业务线", "商机分类": "Pipeline", "商机编号": "S3"},
    ]
    result = APaaSAgent._apply_deterministic_filters("过滤aPaaS业务线的Forecast商机", rows)
    assert result is not None
    assert len(result["rows"]) == 1
    assert result["rows"][0]["商机编号"] == "S1"


def test_extract_tab_hint_for_ticket_views() -> None:
    assert APaaSAgent._extract_tab_hint("查询支持工单数量") == "支持工单"
    assert APaaSAgent._extract_tab_hint("看看问题工单明细") == "问题工单"
    assert APaaSAgent._extract_tab_hint("查询一下目前有多少个工单") == "工单"


def test_filter_rows_by_recent_months_prefers_submit_time() -> None:
    today = date.today()
    this_month = f"{today.year}-{today.month:02d}-05"
    old = f"{today.year-1}-01-01"
    rows = [
        {"标题": "A", "提交时间": this_month, "创建时间": this_month},
        {"标题": "B", "提交时间": old, "创建时间": old},
    ]
    filtered, desc = APaaSAgent._filter_rows_by_recent_months(rows, 3)
    assert len(filtered) == 1
    assert filtered[0]["标题"] == "A"
    assert "近3个月过滤" in desc
