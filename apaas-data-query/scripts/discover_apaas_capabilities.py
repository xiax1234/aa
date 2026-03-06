#!/usr/bin/env python3
"""
aPaaS 能力发现脚本：用指定地址和账号登录，依次探测各类 API 是否可用，
输出「能力清单」供 agent 路由与参数生成使用。

用法:
    python discover_apaas_capabilities.py \\
        --url "https://apaas-dev8.dfy.definesys.cn/app/dragonfly/crm/" \\
        --account 17621440039 \\
        --password definesys2019
    或设置环境变量 APAAS_URL, APAAS_ACCOUNT, APAAS_PASSWORD 后直接运行。

依赖: 同 query_apaas.py (requests, pycryptodome)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# 确保可导入 query_apaas
sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_apaas import APaaSClient


# 能力清单（你想到的 + 常见低代码/流程补充）
# 每项: (中文名, 英文key, 探测方式: "client_method" | "get" | "post", 路径或方法名, 可选额外参数)
CAPABILITIES = [
    # ---------- 已有客户端实现 ----------
    ("菜单目录查询(v2)", "menu_v2", "client_method", "get_menus", {"use_v2": True}),
    ("菜单目录查询(旧)", "menu_legacy", "client_method", "get_menus", {"use_v2": False}),
    ("列表视图TabId", "list_view_tab", "client_method", "get_tab_id", {}),
    ("表单字段/组件列表", "form_components", "client_method", "get_field_mapping", {}),
    ("表单列表分页查询", "form_list_query", "client_method", "query_form_data", {}),
    ("表单单条详情", "form_detail", "client_method", "get_record_detail", {}),
    ("表单新增/编辑", "form_save", "client_method", "save_form_data", {}),
    ("表单单条删除", "form_delete", "client_method", "delete_record", {}),
    ("表单批量删除", "form_batch_delete", "client_method", "batch_delete_records", {}),
    # ---------- 待办/流程/审批（常见路径猜测，探测是否存在）----------
    ("待办/任务列表", "todo_list", "post", "/xdap-app/task/query/list", {}),
    ("待办数量", "todo_count", "get", "/xdap-app/task/query/count", {}),
    ("流程实例列表", "process_instance_list", "post", "/xdap-app/process/instance/list", {}),
    ("流程定义列表", "process_definition_list", "post", "/xdap-app/process/definition/list", {}),
    ("流程审批-同意", "approve", "post", "/xdap-app/approval/approve", {}),
    ("流程审批-拒绝", "reject", "post", "/xdap-app/approval/reject", {}),
    ("流程审批-转交", "transfer", "post", "/xdap-app/approval/transfer", {}),
    ("我的待办", "my_pending", "post", "/xdap-app/workflow/myPending", {}),
    ("已办查询", "my_done", "post", "/xdap-app/workflow/myDone", {}),
    # ---------- 其他常见能力 ----------
    ("导出Excel", "export_excel", "post", "/xdap-app/business/export/excel", {}),
    ("消息/通知列表", "message_list", "get", "/xdap-app/message/list", {}),
    ("组织架构/部门树", "org_tree", "get", "/xdap-app/organization/tree", {}),
    ("用户列表", "user_list", "get", "/xdap-app/user/list", {}),
    ("表单配置详情", "form_config_detail", "get", "/xdap-app/formConfig/query/detail", {}),
    ("打印/预览", "print_preview", "get", "/xdap-app/print/preview", {}),
    ("附件上传", "attachment_upload", "post", "/xdap-app/attachment/upload", {}),
    ("附件下载", "attachment_download", "get", "/xdap-app/attachment/download", {}),
    # ---------- 流程扩展 ----------
    ("流程发起", "process_start", "post", "/xdap-app/process/start", {}),
    ("流程撤回", "process_withdraw", "post", "/xdap-app/process/withdraw", {}),
    ("抄送", "process_cc", "post", "/xdap-app/approval/cc", {}),
]


def _get_app_id_from_client(client: APaaSClient) -> str:
    return getattr(client, "app_id", "") or ""


def _get_tenant_id_from_client(client: APaaSClient) -> str:
    return getattr(client, "tenant_id", "") or ""


def probe_client_method(
    client: APaaSClient,
    method_name: str,
    extra: dict,
    menu_sample: list,
) -> tuple[str, str, dict]:
    """用已有 client 方法探测；需要 form_id/menu_id 时从 menu_sample 取。"""
    method = getattr(client, method_name, None)
    if not method:
        return "skip", "client 无此方法", {}

    if method_name in ("get_menus", "get_menu", "find_menu", "find_all_menus"):
        try:
            out = method(**extra) if extra else method()
            count = len(out) if isinstance(out, list) else (1 if out else 0)
            return "ok", f"返回 {count} 项", {"count": count, "sample_menu_names": _menu_names(out)[:5]}
        except Exception as e:
            return "error", str(e), {}

    if method_name in ("get_tab_id", "get_field_mapping", "query_form_data", "get_record_detail", "save_form_data", "delete_record", "batch_delete_records"):
        if not menu_sample:
            return "skip", "需先有菜单样本（get_menus 成功）", {}
        form_id = menu_sample[0].get("formId") or ""
        menu_id = menu_sample[0].get("id") or ""
        if not form_id or not menu_id:
            return "skip", "菜单样本无 formId/menuId", {}

        try:
            if method_name == "get_tab_id":
                tab = method(form_id)
                return "ok", f"tabId={tab}", {"tabId": tab}
            if method_name == "get_field_mapping":
                m = method(form_id)
                return "ok", f"字段数={len(m)}", {"field_count": len(m)}
            if method_name == "query_form_data":
                r = method(form_id, menu_id, page=1, page_size=5)
                return "ok", f"total={r.get('total', 0)}", {"total": r.get("total", 0)}
            if method_name == "get_record_detail":
                # 需要 document_id，先查列表拿一条
                first = client.query_form_data(form_id, menu_id, page=1, page_size=1)
                table = first.get("table") or []
                if not table:
                    return "ok", "无数据可查详情", {}
                doc_id = table[0].get("id") or table[0].get("documentId") or ""
                if not doc_id:
                    return "skip", "列表无 documentId", {}
                detail = method(form_id, doc_id)
                return "ok", "详情可查", {"keys": list(detail.keys())[:10]}
            if method_name in ("save_form_data", "delete_record", "batch_delete_records"):
                return "skip", "写操作仅探测接口存在，不真实执行", {}
        except Exception as e:
            return "error", str(e), {}
    return "skip", "未实现探测", {}


def _menu_names(menus: list, depth: int = 0) -> list:
    names = []
    for m in menus or []:
        if isinstance(m, dict) and m.get("menuName"):
            names.append(m["menuName"])
        for key in ("submenus", "children"):
            children = m.get(key, []) if isinstance(m, dict) else []
            if children:
                names.extend(_menu_names(children, depth + 1))
    return names


def probe_http(
    client: APaaSClient,
    method: str,
    path: str,
    extra_body: dict,
) -> tuple[str, str, dict]:
    """对未知 path 发 GET/POST，看是否 200 且 code=ok 或 404/403。"""
    base = client.api_base
    url = f"{base}{path}" if path.startswith("/") else f"{base}/{path}"
    headers = client._get_headers()
    app_id = _get_app_id_from_client(client)
    tenant_id = _get_tenant_id_from_client(client)
    params = {"appId": app_id} if app_id else {}
    body = {"appId": app_id, "tenantId": tenant_id} if app_id else {}
    body.update(extra_body)

    try:
        if method == "get":
            resp = client.session.get(url, headers=headers, params=params, timeout=(10, 15))
        else:
            resp = client.session.post(url, headers=headers, json=body, timeout=(10, 15))
    except Exception as e:
        return "error", str(e), {}

    try:
        data = resp.json()
    except Exception:
        data = {}

    code = data.get("code", "")
    msg = data.get("message", "") or resp.text[:200]
    if resp.status_code == 200 and code == "ok":
        return "ok", msg or "200 OK", {"response_keys": list(data.keys()) if isinstance(data, dict) else []}
    if resp.status_code == 404:
        return "not_found", "404", {}
    if resp.status_code == 403:
        return "forbidden", "403", {}
    return "error", f"HTTP {resp.status_code} code={code} {msg}", {}


def run_discovery(url: str, account: str, password: str) -> dict:
    """登录并依次探测能力，返回结构化结果。"""
    client = APaaSClient(url.rstrip("/") + "/")
    try:
        client.login(account, password)
    except Exception as e:
        return {"login": "failed", "error": str(e), "capabilities": {}}

    # 先拿菜单样本，供后续 get_tab_id / get_field_mapping / query_form_data 等使用
    menu_sample = []
    try:
        menus = client.get_menus(use_v2=True)
        menu_sample = _flatten_menus(menus)
        # 取第一个有 formId 的
        menu_sample = [m for m in menu_sample if m.get("formId") and m.get("id")][:3]
    except Exception:
        pass

    results = {}
    for name_cn, key, kind, path_or_method, extra in CAPABILITIES:
        if kind == "client_method":
            status, detail, data = probe_client_method(
                client, path_or_method, extra, menu_sample
            )
        else:
            status, detail, data = probe_http(
                client, kind, path_or_method, extra
            )
        results[key] = {
            "name_cn": name_cn,
            "status": status,
            "detail": detail,
            "data": data,
        }

    return {
        "login": "ok",
        "url": url,
        "app_id": _get_app_id_from_client(client),
        "tenant_id": _get_tenant_id_from_client(client),
        "menu_sample_count": len(menu_sample),
        "capabilities": results,
    }


def _flatten_menus(menus: list) -> list:
    out = []
    for m in menus or []:
        if isinstance(m, dict):
            out.append(m)
            for k in ("submenus", "children"):
                out.extend(_flatten_menus(m.get(k, [])))
    return out


def main():
    parser = argparse.ArgumentParser(description="aPaaS 能力发现：登录并探测各类 API")
    parser.add_argument("--url", default=os.environ.get("APAAS_URL"), help="aPaaS 系统地址")
    parser.add_argument("--account", default=os.environ.get("APAAS_ACCOUNT"), help="登录账号")
    parser.add_argument("--password", default=os.environ.get("APAAS_PASSWORD"), help="登录密码")
    parser.add_argument("--json", action="store_true", help="仅输出 JSON")
    args = parser.parse_args()

    if not args.url or not args.account or not args.password:
        print("用法: --url URL --account ACCOUNT --password PASSWORD", file=sys.stderr)
        print("或设置环境变量 APAAS_URL, APAAS_ACCOUNT, APAAS_PASSWORD", file=sys.stderr)
        sys.exit(1)

    report = run_discovery(args.url, args.account, args.password)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    # 人类可读
    print("=" * 60)
    print("aPaaS 能力发现报告")
    print("=" * 60)
    print(f"登录: {report.get('login')}  URL: {report.get('url')}")
    print(f"appId: {report.get('app_id')}  tenantId: {report.get('tenant_id')}")
    print(f"菜单样本数: {report.get('menu_sample_count')}")
    print()
    print("能力清单:")
    print("-" * 60)
    for key, v in report.get("capabilities", {}).items():
        status = v.get("status", "?")
        name = v.get("name_cn", key)
        detail = (v.get("detail") or "")[:60]
        print(f"  [{status:12}] {name}: {detail}")
    print("=" * 60)
    print("说明: ok=可用 not_found=接口不存在 forbidden=无权限 skip=未执行 error=异常")
    print("将上述结果保存为 JSON 可供 agent 做「能力→API」路由与参数生成。")
    print("如需 JSON 输出: python discover_apaas_capabilities.py ... --json")


if __name__ == "__main__":
    main()
