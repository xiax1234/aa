from __future__ import annotations

from marsagent.agents.apaas_agent import APaaSAgent


def test_match_skill_supports_global_name_rule(monkeypatch) -> None:
    skills = [
        {
            "id": "apaas_sysa_form_query",
            "name": "表单条件查询",
            "category": "form_crud",
            "operations": ["query"],
        },
        {
            "id": "apaas_sysa_todo_list",
            "name": "待办清单查询",
            "category": "todo",
            "operations": ["query"],
        },
    ]
    monkeypatch.setattr("marsagent.agents.apaas.agent.build_apaas_skills", lambda *_args, **_kwargs: skills)

    picked = APaaSAgent._match_skill_from_instruction(
        instruction="帮我查商机列表",
        scoped_menus=[],
        system_name="系统A",
        instance_config={"bound_skills": ["name:表单条件查询"]},
    )
    assert picked is not None
    assert picked.get("id") == "apaas_sysa_form_query"


def test_match_skill_supports_suffix_rule(monkeypatch) -> None:
    skills = [
        {
            "id": "apaas_sysb_form_query",
            "name": "表单条件查询",
            "category": "form_crud",
            "operations": ["query"],
        },
        {
            "id": "apaas_sysb_todo_list",
            "name": "待办清单查询",
            "category": "todo",
            "operations": ["query"],
        },
    ]
    monkeypatch.setattr("marsagent.agents.apaas.agent.build_apaas_skills", lambda *_args, **_kwargs: skills)

    picked = APaaSAgent._match_skill_from_instruction(
        instruction="帮我查待办",
        scoped_menus=[],
        system_name="系统B",
        instance_config={"bound_skills": ["suffix:todo_list"]},
    )
    assert picked is not None
    assert picked.get("id") == "apaas_sysb_todo_list"


def test_match_skill_prefers_recent_ticket_window_skill(monkeypatch) -> None:
    skills = [
        {
            "id": "apaas_sysc_todo_list",
            "name": "待办清单查询",
            "category": "todo",
            "operations": ["query"],
        },
        {
            "id": "apaas_sysc_todo_recent_month_stats",
            "name": "近N个月工单统计",
            "category": "todo",
            "operations": ["query", "analyze", "time_window"],
        },
    ]
    monkeypatch.setattr("marsagent.agents.apaas.agent.build_apaas_skills", lambda *_args, **_kwargs: skills)

    picked = APaaSAgent._match_skill_from_instruction(
        instruction="统计近三个月的工单",
        scoped_menus=[],
        system_name="系统C",
        instance_config=None,
    )
    assert picked is not None
    assert picked.get("id") == "apaas_sysc_todo_recent_month_stats"


def test_detect_crud_intent_uses_user_request_in_skill_test_prompt() -> None:
    instruction = (
        "【Skill 测试模式】仅用于调试，请严格优先按下方技能执行。\n\n"
        "技能名称: 近三个月工单统计\n\n"
        "操作手册:\n请勿新增记录，仅做统计分析。\n\n"
        "用户请求: 统计一下近三个月的工单"
    )
    intent = APaaSAgent._detect_crud_intent(instruction)
    assert intent == "query"


def test_detect_crud_intent_uses_fullwidth_colon_user_request() -> None:
    instruction = (
        "【Skill 测试模式】\n"
        "操作手册：允许新增与更新。\n"
        "用户请求：统计近三个月的工单"
    )
    intent = APaaSAgent._detect_crud_intent(instruction)
    assert intent == "query"


def test_detect_crud_intent_conditional_create_after_query_prefers_query() -> None:
    instruction = "查一下客户管理中有没有上海得帆这个客户，没有的话帮我搜索公开信息并打开录入页面"
    intent = APaaSAgent._detect_crud_intent(instruction)
    assert intent == "query"
    assert APaaSAgent._is_conditional_create_after_query(instruction) is True


def test_conditional_create_after_query_not_triggered_by_open_detail_only() -> None:
    instruction = "查一下客户管理中有没有上海得帆这个客户，没有的话打开详情页"
    assert APaaSAgent._is_conditional_create_after_query(instruction) is False


def test_extract_customer_name_hint() -> None:
    instruction = "查一下客户管理中有没有上海得帆这个客户，没有的话帮我搜索公开信息"
    assert APaaSAgent._extract_customer_name_hint(instruction) == "上海得帆"
