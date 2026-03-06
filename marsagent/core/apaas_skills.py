"""aPaaS 菜单到对话技能的映射。"""

from __future__ import annotations

from typing import Any

from marsagent.core.routing_policy import normalize_skill_constraints

TODO_MENU_TYPES: frozenset[str] = frozenset({"TODO", "TO_CHECK", "MY_SUBMIT", "MY_PARTICIPATE", "TODO_MANAGE"})
_TODO_MENU_TYPES = TODO_MENU_TYPES  # 内部兼容别名
_FORM_MENU_TYPES = {"MODEL", "FORM", "QUOTE"}
_PROCESS_KEYWORDS = ("流程", "审批", "待办", "待阅")


def _norm_text(value: str) -> str:
    return "".join(str(value or "").strip().lower().split())


def _menu_scope(menus: list[dict[str, Any]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in menus or []:
        menu_id = str(m.get("id") or "").strip()
        if not menu_id or menu_id in seen:
            continue
        seen.add(menu_id)
        out.append(
            {
                "id": menu_id,
                "name": str(m.get("menuName") or "").strip(),
                "path": str(m.get("path") or "").strip(),
                "menu_type": str(m.get("menuType") or "").strip().upper(),
            }
        )
    return out


def _skill_id(system_name: str, suffix: str) -> str:
    raw = _norm_text(system_name)
    return f"apaas_{raw or 'system'}_{suffix}"


def _build_todo_skills(system_name: str, menus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    todo_menus: list[dict[str, Any]] = []
    for m in menus:
        menu_type = str(m.get("menuType") or "").strip().upper()
        path = str(m.get("path") or "")
        name = str(m.get("menuName") or "")
        if menu_type in _TODO_MENU_TYPES or any(k in f"{path}{name}" for k in ("待办", "待阅", "待审", "流程", "工单")):
            todo_menus.append(m)
    if not todo_menus:
        return []
    scope = _menu_scope(todo_menus)
    openapi_7713 = {
        "section": "7.7.13",
        "method": "GET",
        "path": "/xdap-open/open/process/v1/query/appTodoList",
        "domain_type": "应用后端服务domain",
    }
    openapi_7714 = {
        "section": "7.7.14",
        "method": "GET",
        "path": "/xdap-open/open/process/v1/query/appMyParticipateList",
        "domain_type": "应用后端服务domain",
    }
    openapi_7715 = {
        "section": "7.7.15",
        "method": "GET",
        "path": "/xdap-open/open/process/v1/query/processInfo",
        "domain_type": "应用后端服务domain",
    }
    openapi_7717 = {
        "section": "7.7.17",
        "method": "GET",
        "path": "/xdap-app/process/open/v1/query/allTodoList",
        "domain_type": "平台后端服务domain",
    }
    return [
        {
            "id": _skill_id(system_name, "todo_list"),
            "name": "待办清单查询",
            "description": f"在「{system_name}」的待办相关菜单中查询待办列表，支持状态、关键词、分页。",
            "category": "todo",
            "operations": ["query"],
            "openapi_refs": [openapi_7713],
            "required_fields": ["menuId", "page", "pageSize"],
            "default_query": {"page": 1, "pageSize": 20, "orderType": "DEAC"},
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "todo_recent_month_stats"),
            "name": "近N个月工单统计",
            "description": f"在「{system_name}」按近N个月时间窗口统计工单/待办数量与分布（默认近3个月）。",
            "category": "todo",
            "operations": ["query", "analyze", "time_window"],
            "openapi_refs": [openapi_7713],
            "default_query": {"months": 3, "time_field_hint": "提交时间/创建时间"},
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "todo_stats"),
            "name": "待办统计分析",
            "description": f"在「{system_name}」基于待办数据做状态分布、团队分布、逾期统计。",
            "category": "todo",
            "operations": ["query", "analyze"],
            "openapi_refs": [openapi_7713],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "todo_detail"),
            "name": "待办详情参数获取",
            "description": f"在「{system_name}」获取单条待办的流程参数（processId/taskId/nodeId/documentId/formId）用于审批动作。",
            "category": "todo",
            "operations": ["query", "detail"],
            "openapi_refs": [openapi_7715],
            "required_fields": ["taskId"],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "todo_participated_list"),
            "name": "已办流程查询",
            "description": f"在「{system_name}」查询当前用户已办流程（已完成/已终止/已拒绝）。",
            "category": "todo",
            "operations": ["query"],
            "openapi_refs": [openapi_7714],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "todo_all_tenant_list"),
            "name": "全租户待办汇总",
            "description": f"在「{system_name}」按租户级查询用户全部待办（平台级接口，通常需更高权限）。",
            "category": "todo",
            "operations": ["query", "analyze"],
            "openapi_refs": [openapi_7717],
            "required_fields": ["tenantId", "userAccount"],
            "scope_menus": scope,
        },
    ]


def _build_process_openapi_skills(system_name: str, menus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """基于文档 7.7.x 的流程 OpenAPI 归类出的技能。"""
    has_process_context = any(
        str(m.get("menuType") or "").strip().upper() in _TODO_MENU_TYPES
        or any(k in f"{m.get('path', '')}{m.get('menuName', '')}" for k in _PROCESS_KEYWORDS)
        for m in menus
    )
    if not has_process_context:
        return []
    scope = _menu_scope(menus)

    return [
        {
            "id": _skill_id(system_name, "process_launch"),
            "name": "流程发起与批量发起",
            "description": f"在「{system_name}」发起流程，支持单条与批量发起。",
            "category": "process_action",
            "operations": ["create", "batch_create"],
            "risk_level": "medium",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.7.1", "method": "POST", "path": "/xdap-open/open/process/v1/submit", "domain_type": "应用后端服务domain"},
                {"section": "7.7.2", "method": "POST", "path": "/xdap-open/open/process/v1/batch/pureLaunchProcess", "domain_type": "应用后端服务domain"},
                {"section": "7.7.23", "method": "POST", "path": "/xdap-open/open/process/v1/batchSubmit", "domain_type": "应用后端服务domain"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "process_approve_reject"),
            "name": "流程审批与驳回",
            "description": f"在「{system_name}」执行同意、拒绝、驳回、自定义按钮审批。",
            "category": "process_action",
            "operations": ["approve", "reject", "overrule", "custom_action"],
            "risk_level": "high",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.7.3", "method": "POST", "path": "/xdap-open/open/process/v1/approve", "domain_type": "应用后端服务domain"},
                {"section": "7.7.4", "method": "POST", "path": "/xdap-open/open/process/v1/reject", "domain_type": "应用后端服务domain"},
                {"section": "7.7.30", "method": "POST", "path": "/xdap-open/open/process/v1/overrule", "domain_type": "应用后端服务domain"},
                {"section": "7.7.27", "method": "POST", "path": "/xdap-open/open/process/v1/customFlow", "domain_type": "应用后端服务domain"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "process_control"),
            "name": "流程控制（撤回/挂起/激活/终止）",
            "description": f"在「{system_name}」执行撤回、挂起、激活、终止等流程控制操作。",
            "category": "process_control",
            "operations": ["withdraw", "suspend", "activate", "terminate", "abandon"],
            "risk_level": "high",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.7.6", "method": "GET", "path": "/xdap-open/open/process/v1//withdraw/selection", "domain_type": "应用后端服务domain"},
                {"section": "7.7.7", "method": "POST", "path": "/xdap-open/open/process/v1/withdraw", "domain_type": "应用后端服务domain"},
                {"section": "7.7.8", "method": "POST", "path": "/xdap-open/open/process/v1/singleSuspend", "domain_type": "应用后端服务domain"},
                {"section": "7.7.9", "method": "POST", "path": "/xdap-open/open/process/v1/singleActivity", "domain_type": "应用后端服务domain"},
                {"section": "7.7.5", "method": "POST", "path": "/xdap-open/open/process/v1/singleTerminate", "domain_type": "应用后端服务domain"},
                {"section": "7.7.22", "method": "POST", "path": "/xdap-open/open/process/v1/abandon", "domain_type": "应用后端服务domain"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "process_delegate_auth"),
            "name": "流程转办与授权",
            "description": f"在「{system_name}」执行流程转办、转交、授权及终止授权。",
            "category": "process_manage",
            "operations": ["forward", "reassign", "authorize", "terminate_auth"],
            "risk_level": "high",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.7.10", "method": "POST", "path": "/xdap-open/open/process/v1/add/procForward", "domain_type": "应用后端服务domain"},
                {"section": "7.7.11", "method": "GET", "path": "/xdap-open/open/process/v1/terminate/procForward", "domain_type": "应用后端服务domain"},
                {"section": "7.7.19", "method": "POST", "path": "/xdap-open/open/process/v1/add/procAuth", "domain_type": "应用后端服务domain"},
                {"section": "7.7.20", "method": "GET", "path": "/xdap-open/open/process/v1/terminate/procAuth", "domain_type": "应用后端服务domain"},
                {"section": "7.7.28", "method": "POST", "path": "/xdap-open/open/process/v1/reassign", "domain_type": "应用后端服务domain"},
                {"section": "7.7.31", "method": "POST", "path": "/xdap-open/open/process/v1/addOne", "domain_type": "应用后端服务domain"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "process_history_query"),
            "name": "流程历史与实例查询",
            "description": f"在「{system_name}」查询审批历史、我的发起、流程实例列表。",
            "category": "process_query",
            "operations": ["query", "history", "analyze"],
            "openapi_refs": [
                {"section": "7.7.16", "method": "POST", "path": "/xdap-open/open/process/v1/query/processHistory", "domain_type": "应用后端服务domain"},
                {"section": "7.7.18", "method": "GET", "path": "/xdap-app/process/api/query/allProcessList", "domain_type": "平台后端服务domain"},
                {"section": "7.7.21", "method": "GET", "path": "/xdap-open/open/process/v1/query/appMySubmitList", "domain_type": "应用后端服务domain"},
                {"section": "7.7.24", "method": "POST", "path": "/xdap-app/open/process/v1/query/tenantALLInstanceCheckList", "domain_type": "平台后端服务domain"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "process_checklist_read"),
            "name": "待阅与阅读状态管理",
            "description": f"在「{system_name}」查询待阅并更新已阅状态。",
            "category": "process_notice",
            "operations": ["query", "mark_read"],
            "openapi_refs": [
                {"section": "7.7.29", "method": "GET", "path": "/xdap-open/open/process/v1/query/appCheckList", "domain_type": "应用后端服务domain"},
                {"section": "7.7.25", "method": "GET", "path": "/xdap-open/open/process/v1/checkMsg", "domain_type": "应用后端服务domain"},
                {"section": "7.7.26", "method": "GET", "path": "/xdap-open/open/process/v1/updateReadStatus", "domain_type": "应用后端服务domain"},
            ],
            "scope_menus": scope,
        },
    ]


def _build_form_crud_skills(system_name: str, menus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    form_menus: list[dict[str, Any]] = []
    for m in menus:
        menu_type = str(m.get("menuType") or "").strip().upper()
        form_id = str(m.get("formId") or "").strip()
        if form_id or menu_type in _FORM_MENU_TYPES:
            form_menus.append(m)
    if not form_menus:
        return []
    scope = _menu_scope(form_menus)
    return [
        {
            "id": _skill_id(system_name, "form_query"),
            "name": "表单条件查询",
            "description": f"在「{system_name}」已接入表单菜单内执行条件查询、排序、分页与明细展开。",
            "category": "form_crud",
            "operations": ["query"],
            "openapi_refs": [
                {"section": "7.6.1", "method": "GET", "path": "/xdap-open/open/business/v1/query/detailBusinessData"},
                {"section": "7.6.2", "method": "GET", "path": "/xdap-open/open/business/v1/query/detailTableBusinessData"},
                {"section": "7.6.3", "method": "POST", "path": "/xdap-open/open/business/v1/query/listPageBusinessData"},
                {"method": "POST", "path": "/xdap-app/business/v2/query/listPageBusinessData"},
                {"method": "GET", "path": "/xdap-app/form/query/listPageViewIdsByFormId"},
                {"method": "GET", "path": "/xdap-app/formConfig/query/listAllComponents"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "form_create"),
            "name": "表单新增记录",
            "description": f"在「{system_name}」指定表单菜单创建记录，缺关键字段时先追问补全。",
            "category": "form_crud",
            "operations": ["create"],
            "openapi_refs": [
                {"section": "7.6.4", "method": "POST", "path": "/xdap-open/open/business/v1/save/businessData"},
                {"method": "POST", "path": "/xdap-app/v2/form/save"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "form_update"),
            "name": "表单更新记录",
            "description": f"在「{system_name}」按主键或唯一条件更新表单记录，更新前先确认目标记录。",
            "category": "form_crud",
            "operations": ["update"],
            "openapi_refs": [
                {"section": "7.6.4", "method": "POST", "path": "/xdap-open/open/business/v1/save/businessData"},
                {"method": "POST", "path": "/xdap-app/v2/form/save"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "form_delete"),
            "name": "表单删除记录",
            "description": f"在「{system_name}」删除表单记录（高风险操作，需要二次确认）。",
            "category": "form_crud",
            "operations": ["delete"],
            "risk_level": "high",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.6.5", "method": "GET", "path": "/xdap-open/open/business/v1/delete/form"},
                {"method": "GET", "path": "/xdap-app/v2/form/delete"},
                {"method": "POST", "path": "/xdap-app/v2/form/batch/delete"},
            ],
            "scope_menus": scope,
        },
        {
            "id": _skill_id(system_name, "form_attachment_upload"),
            "name": "表单附件上传",
            "description": f"在「{system_name}」上传附件并返回可用于表单保存的附件标识。",
            "category": "form_crud",
            "operations": ["upload"],
            "openapi_refs": [
                {"section": "7.6.6", "method": "POST", "path": "/xdap-open/open/attachments/v1/simpleUploadFile"},
            ],
            "scope_menus": scope,
        },
    ]


def _build_platform_management_skills(system_name: str) -> list[dict[str, Any]]:
    """系统级 OpenAPI 技能（不依赖菜单）。"""
    return [
        {
            "id": _skill_id(system_name, "auth_token_manage"),
            "name": "访问凭证获取与刷新",
            "description": f"为「{system_name}」获取 OpenAPI 访问凭证并管理过期刷新。",
            "category": "auth",
            "operations": ["token_issue", "token_refresh"],
            "openapi_refs": [
                {"section": "7.2", "method": "POST", "path": "/xdap-open/token"},
            ],
            "scope_menus": [],
        },
        {
            "id": _skill_id(system_name, "user_sync_manage"),
            "name": "用户同步与启停管理",
            "description": f"在「{system_name}」执行平台/租户用户同步，批量启用禁用。",
            "category": "user_admin",
            "operations": ["sync", "enable", "disable"],
            "risk_level": "medium",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.3.1", "method": "POST", "path": "/xdap-admin/platform/synchronization/user"},
                {"section": "7.3.2", "method": "POST", "path": "/xdap-app/department/api/create/user"},
                {"section": "7.3.3", "method": "POST", "path": "/xdap-admin/platform/synchronization/users"},
                {"section": "7.3.4", "method": "POST", "path": "/xdap-app/department/batch/enable/users"},
                {"section": "7.3.5", "method": "POST", "path": "/xdap-app/department/batch/enable/usersByAccount"},
                {"section": "7.3.6", "method": "POST", "path": "/xdap-app/department/batch/disable/usersByAccount"},
            ],
            "scope_menus": [],
        },
        {
            "id": _skill_id(system_name, "department_sync_manage"),
            "name": "部门同步与启停管理",
            "description": f"在「{system_name}」同步租户部门，按部门或编码批量启停。",
            "category": "department_admin",
            "operations": ["sync", "enable", "disable"],
            "risk_level": "medium",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.4.1", "method": "POST", "path": "/xdap-app/department/api/create/department"},
                {"section": "7.4.2", "method": "POST", "path": "/xdap-app/department/batch/enable/departments"},
                {"section": "7.4.3", "method": "POST", "path": "/xdap-app/department/batch/disable/departments"},
                {"section": "7.4.4", "method": "POST", "path": "/xdap-app/department/batch/enable/departmentsByCode"},
                {"section": "7.4.5", "method": "POST", "path": "/xdap-app/department/batch/disable/departmentsByCode"},
            ],
            "scope_menus": [],
        },
        {
            "id": _skill_id(system_name, "role_member_manage"),
            "name": "角色成员与授权管理",
            "description": f"在「{system_name}」查询角色成员，批量增删成员与角色。",
            "category": "role_admin",
            "operations": ["query", "add", "delete", "authorize"],
            "risk_level": "high",
            "requires_confirmation": True,
            "openapi_refs": [
                {"section": "7.5.1", "method": "POST", "path": "/xdap-open/open/roles/v1/query/roleUsers"},
                {"section": "7.5.2", "method": "POST", "path": "/xdap-open/open/roles/v1/batchAdd/roleUsers"},
                {"section": "7.5.3", "method": "POST", "path": "/xdap-open/open/roles/v1/batchDelete/roleUsers"},
                {"section": "7.5.4", "method": "POST", "path": "/xdap-open/open/roles/v1/delete/roles"},
                {"section": "7.5.5", "method": "POST", "path": "/xdap-open/open/roles/v1/batchDelete/roleUsersWithCode"},
            ],
            "scope_menus": [],
        },
        {
            "id": _skill_id(system_name, "org_sync_connector"),
            "name": "组织用户同步连接器",
            "description": f"为「{system_name}」配置并执行飞书/企微/钉钉组织用户同步任务。",
            "category": "org_sync",
            "operations": ["configure", "sync", "diagnose"],
            "openapi_refs": [
                {"section": "8.1", "method": "guide", "path": "飞书组织用户同步"},
                {"section": "8.2", "method": "guide", "path": "企微组织用户同步"},
                {"section": "8.3", "method": "guide", "path": "钉钉组织用户同步"},
            ],
            "scope_menus": [],
        },
        {
            "id": _skill_id(system_name, "sso_integration"),
            "name": "单点登录集成",
            "description": f"为「{system_name}」配置非标准单点、第三方免登嵌入与帆软免登链接。",
            "category": "sso",
            "operations": ["configure", "issue_link", "diagnose"],
            "openapi_refs": [
                {"section": "9.1", "method": "guide", "path": "非标准单点集成"},
                {"section": "9.2", "method": "guide", "path": "第三方系统免登嵌入aPaaS iframe"},
                {"section": "9.3", "method": "guide", "path": "帆软免登链接嵌入"},
            ],
            "scope_menus": [],
        },
    ]


def build_apaas_skills(system_name: str, menus: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """按接入菜单生成可展示/可挂载到实例的 aPaaS skills。"""
    all_menus = [m for m in (menus or []) if isinstance(m, dict)]
    out = (
        _build_platform_management_skills(system_name)
        + _build_todo_skills(system_name, all_menus)
        + _build_process_openapi_skills(system_name, all_menus)
        + _build_form_crud_skills(system_name, all_menus)
    )
    seen: set[str] = set()
    dedup: list[dict[str, Any]] = []
    for s in out:
        name = str(s.get("name") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        dedup.append(normalize_skill_constraints(s))
    return dedup
