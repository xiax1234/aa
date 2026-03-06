"""低代码搭建技能库与 CRM 对话蓝图生成。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


LOWCODE_KB_CANDIDATES = (
    Path("/Users/mars/低代码/lowcode-kb"),
    Path(__file__).resolve().parents[2] / "docs" / "lowcode-kb",
)


def detect_lowcode_kb_root() -> str:
    """返回可用的低代码知识库根目录。"""
    for candidate in LOWCODE_KB_CANDIDATES:
        if candidate.exists():
            return str(candidate)
    return ""


def lowcode_learning_tasks() -> list[dict[str, str]]:
    """低代码学习任务拆解。"""
    kb_root = detect_lowcode_kb_root() or "docs/lowcode-kb"
    return [
        {
            "id": "learn-01",
            "title": "完成平台初始化与租户治理",
            "goal": "掌握租户、应用、角色、权限的最小可用配置链路。",
            "deliverable": "一份可复用的初始化清单与参数模板。",
            "source": f"{kb_root}/topics/03-平台初始化与租户治理SOP.md",
        },
        {
            "id": "learn-02",
            "title": "掌握应用构建十步法",
            "goal": "能独立完成一个业务应用从模型到发布的全流程。",
            "deliverable": "十步法执行记录与关键截图。",
            "source": f"{kb_root}/topics/04-应用构建十步法（配置交付）.md",
        },
        {
            "id": "learn-03",
            "title": "表单/流程/数据模型设计规范",
            "goal": "统一字段编码、流程节点命名、数据字典约束规范。",
            "deliverable": "《模型+表单+流程》三合一设计规范。",
            "source": f"{kb_root}/topics/05-表单流程数据模型设计规范.md",
        },
        {
            "id": "learn-04",
            "title": "掌握 OpenAPI 集成基线",
            "goal": "具备外部系统对接、幂等与鉴权设计能力。",
            "deliverable": "接口对接清单与错误码策略。",
            "source": f"{kb_root}/topics/09-OpenAPI与外部系统集成.md",
        },
    ]


def lowcode_development_tasks() -> list[dict[str, str]]:
    """低代码落地开发任务拆解。"""
    return [
        {
            "id": "dev-01",
            "title": "定义 CRM 域模型",
            "goal": "完成客户、联系人、商机、跟进记录、合同五大对象及关系。",
            "acceptance": "模型字段编码稳定、主外键关系明确、字典项可复用。",
        },
        {
            "id": "dev-02",
            "title": "构建 CRM 核心表单与列表",
            "goal": "交付客户台账、商机漏斗、合同执行三个主视图。",
            "acceptance": "支持筛选、排序、分页、导出，字段口径一致。",
        },
        {
            "id": "dev-03",
            "title": "配置销售流程",
            "goal": "交付线索->商机->合同->回款主流程，含审批与驳回分支。",
            "acceptance": "发起、审批、退回、终止四条链路通过验收。",
        },
        {
            "id": "dev-04",
            "title": "权限与角色治理",
            "goal": "实现销售、销售经理、财务、管理员的菜单与数据权限隔离。",
            "acceptance": "不同角色登录后视图与数据可见范围正确。",
        },
        {
            "id": "dev-05",
            "title": "发布前自检与回归",
            "goal": "建立自动化回归场景并沉淀验收报告模板。",
            "acceptance": "关键用例通过率>=95%，失败项有追踪与修复闭环。",
        },
    ]


def build_lowcode_crm_skills() -> list[dict[str, Any]]:
    """返回可挂载到智能体实例的低代码 CRM skills。"""
    return [
        {
            "id": "lowcode_crm_requirement_refine",
            "name": "低代码需求澄清",
            "description": "将自然语言需求转为低代码可执行需求单，补齐对象、流程、角色、指标口径。",
            "category": "lowcode_build",
            "operations": ["analyze", "clarify"],
        },
        {
            "id": "lowcode_crm_domain_model_design",
            "name": "CRM 数据模型设计",
            "description": "输出客户/联系人/商机/合同/回款等对象模型、字段编码、关联关系与字典约束。",
            "category": "lowcode_build",
            "operations": ["design"],
        },
        {
            "id": "lowcode_crm_form_list_design",
            "name": "CRM 表单与列表构建",
            "description": "生成表单布局、列表视图、筛选器和操作按钮设计。",
            "category": "lowcode_build",
            "operations": ["design", "configure"],
        },
        {
            "id": "lowcode_crm_workflow_design",
            "name": "CRM 流程编排",
            "description": "配置线索到回款流程，定义审批节点、驳回、终止和通知规则。",
            "category": "lowcode_build",
            "operations": ["design", "configure"],
        },
        {
            "id": "lowcode_crm_permission_governance",
            "name": "CRM 权限治理",
            "description": "为销售、经理、财务、管理员输出菜单权限和数据权限策略。",
            "category": "lowcode_build",
            "operations": ["configure", "govern"],
        },
        {
            "id": "lowcode_crm_self_test",
            "name": "CRM 自检与回归测试",
            "description": "输出场景化测试用例、验收标准、缺陷追踪模板与迭代建议。",
            "category": "lowcode_build",
            "operations": ["test", "validate", "iterate"],
        },
    ]


def _extract_month_text(text: str) -> str:
    raw = (text or "").strip()
    m = re.search(r"(20\d{2})[-/年](\d{1,2})", raw)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    m2 = re.search(r"(\d{1,2})月", raw)
    if m2:
        return f"当年-{int(m2.group(1)):02d}"
    return "本月"


def build_crm_blueprint(user_message: str) -> dict[str, Any]:
    """根据用户消息生成 CRM 搭建蓝图。"""
    month_hint = _extract_month_text(user_message)
    modules = [
        "客户管理",
        "联系人管理",
        "商机管理",
        "合同管理",
        "回款管理",
        "销售目标与看板",
    ]
    entities = [
        {"name": "crm_customer", "title": "客户", "key_fields": ["customer_code", "customer_name", "industry", "owner_user", "region"]},
        {"name": "crm_contact", "title": "联系人", "key_fields": ["contact_name", "mobile", "email", "customer_id"]},
        {"name": "crm_opportunity", "title": "商机", "key_fields": ["opportunity_name", "customer_id", "amount", "stage", "expected_sign_date"]},
        {"name": "crm_contract", "title": "合同", "key_fields": ["contract_no", "opportunity_id", "contract_amount", "sign_date", "invoice_plan_date"]},
        {"name": "crm_receivable", "title": "回款", "key_fields": ["contract_id", "receivable_amount", "expected_receipt_date", "receipt_status"]},
        {"name": "crm_activity", "title": "跟进记录", "key_fields": ["customer_id", "activity_type", "activity_time", "next_action"]},
    ]
    workflows = [
        {
            "name": "商机立项审批",
            "path": ["销售发起", "销售经理审批", "可选财务会签", "通过/驳回"],
            "slas": {"经理审批": "24h", "财务会签": "24h"},
        },
        {
            "name": "合同审批",
            "path": ["销售发起", "销售经理审批", "法务审批", "财务审批", "归档"],
            "slas": {"经理审批": "24h", "法务审批": "48h", "财务审批": "24h"},
        },
    ]
    ai_prompts = [
        "请根据当前模型字段自动生成客户录入表单布局（分组：基础信息/商务信息/风险信息）。",
        "请为商机阶段(stage)生成标准字典与阶段推进校验规则。",
        "请生成销售漏斗看板：按阶段汇总商机金额，按月展示转化率趋势。",
        "请对本月合同开票计划数据给出异常项（逾期、缺负责人、金额为空）。",
    ]
    validation = [
        "客户->联系人->商机->合同->回款全链路可新增并联动查询。",
        "不同角色登录后仅看到授权菜单与授权数据。",
        "审批退回后数据状态回滚正确，历史记录可追溯。",
        f"按 {month_hint} 过滤“预计开票”时，结果与明细行一致且可导出。",
    ]
    return {
        "project": {"name": "低代码 CRM 示例系统", "scope": "销售全流程", "month_focus": month_hint},
        "modules": modules,
        "entities": entities,
        "workflows": workflows,
        "roles": ["销售", "销售经理", "财务", "管理员"],
        "ai_assist_prompts": ai_prompts,
        "validation_checklist": validation,
    }


def render_crm_blueprint_markdown(blueprint: dict[str, Any]) -> str:
    """把 CRM 蓝图渲染为对话可读 Markdown。"""
    project = blueprint.get("project") or {}
    modules = blueprint.get("modules") or []
    entities = blueprint.get("entities") or []
    workflows = blueprint.get("workflows") or []
    roles = blueprint.get("roles") or []
    ai_prompts = blueprint.get("ai_assist_prompts") or []
    checks = blueprint.get("validation_checklist") or []

    lines: list[str] = []
    lines.append(f"## {project.get('name', '低代码 CRM 蓝图')}")
    lines.append(f"- 范围：{project.get('scope', 'CRM')}")
    lines.append(f"- 时间焦点：{project.get('month_focus', '本月')}")
    lines.append("")
    lines.append("### 1. 模块")
    for m in modules:
        lines.append(f"- {m}")
    lines.append("")
    lines.append("### 2. 数据模型")
    for ent in entities:
        fields = ", ".join(ent.get("key_fields") or [])
        lines.append(f"- `{ent.get('name')}`（{ent.get('title')}）：{fields}")
    lines.append("")
    lines.append("### 3. 流程")
    for wf in workflows:
        path = " -> ".join(wf.get("path") or [])
        lines.append(f"- {wf.get('name')}: {path}")
    lines.append("")
    lines.append("### 4. 角色")
    lines.append("- " + "、".join(roles))
    lines.append("")
    lines.append("### 5. 平台 AI 辅助提示词")
    for p in ai_prompts:
        lines.append(f"- {p}")
    lines.append("")
    lines.append("### 6. 自检清单")
    for c in checks:
        lines.append(f"- {c}")
    return "\n".join(lines).strip()

