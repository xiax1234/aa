from __future__ import annotations

from marsagent.core.apaas_skills import build_apaas_skills


def test_build_apaas_skills_with_todo_and_form_menus() -> None:
    menus = [
        {"id": "t1", "menuName": "流程中心/我的待办", "menuType": "TODO", "formId": "", "path": "流程中心/我的待办"},
        {"id": "m1", "menuName": "项目收入管理", "menuType": "MODEL", "formId": "f1", "path": "基础数据/项目收入管理"},
    ]
    skills = build_apaas_skills("aPaaS业务线", menus)
    names = {str(s.get("name") or "") for s in skills}
    assert "访问凭证获取与刷新" in names
    assert "用户同步与启停管理" in names
    assert "部门同步与启停管理" in names
    assert "角色成员与授权管理" in names
    assert "组织用户同步连接器" in names
    assert "单点登录集成" in names
    assert "待办清单查询" in names
    assert "近N个月工单统计" in names
    assert "已办流程查询" in names
    assert "流程发起与批量发起" in names
    assert "流程审批与驳回" in names
    assert "流程控制（撤回/挂起/激活/终止）" in names
    assert "流程转办与授权" in names
    assert "流程历史与实例查询" in names
    assert "待阅与阅读状态管理" in names
    assert "表单条件查询" in names
    assert "表单删除记录" in names

    todo_list_skill = next(s for s in skills if s.get("name") == "待办清单查询")
    refs = todo_list_skill.get("openapi_refs") or []
    assert refs and refs[0].get("section") == "7.7.13"
    assert refs[0].get("path") == "/xdap-open/open/process/v1/query/appTodoList"

    delete_skill = next(s for s in skills if s.get("name") == "表单删除记录")
    assert delete_skill.get("requires_confirmation") is True
    assert delete_skill.get("risk_level") == "high"

    process_approve_skill = next(s for s in skills if s.get("name") == "流程审批与驳回")
    assert process_approve_skill.get("requires_confirmation") is True
    assert process_approve_skill.get("risk_level") == "high"
    prefs = process_approve_skill.get("openapi_refs") or []
    assert any(r.get("section") == "7.7.3" for r in prefs)
    assert any(r.get("section") == "7.7.4" for r in prefs)

    auth_skill = next(s for s in skills if s.get("name") == "访问凭证获取与刷新")
    arefs = auth_skill.get("openapi_refs") or []
    assert any(r.get("section") == "7.2" for r in arefs)


def test_build_apaas_skills_empty_when_no_qualified_menus() -> None:
    menus = [{"id": "g1", "menuName": "分组", "menuType": "GROUP", "formId": "", "path": "分组"}]
    skills = build_apaas_skills("系统A", menus)
    # 无菜单可查询时，仍应返回系统级 skills（认证/组织/SSO 等）
    names = {str(s.get("name") or "") for s in skills}
    assert "访问凭证获取与刷新" in names
    assert "单点登录集成" in names


def test_build_apaas_skills_includes_recent_ticket_skill_for_workorder_menu_name() -> None:
    menus = [{"id": "w1", "menuName": "工单", "menuType": "MODEL", "formId": "f_work", "path": "运维/工单"}]
    skills = build_apaas_skills("规模化敏捷", menus)
    names = {str(s.get("name") or "") for s in skills}
    assert "近N个月工单统计" in names
