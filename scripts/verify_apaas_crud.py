#!/usr/bin/env python3
"""aPaaS 表单 CRUD 可复现验证脚本（仅对新数据做新增→更新→删除）。

使用方式（环境变量）：
  export APAAS_URL="https://xxx.dfy.definesys.cn/app/tenant/app/"
  export APAAS_USER="18661220621"
  export APAAS_PASSWORD="Mars888521"
  export APAAS_FORM_ID="<表单ID>"    # 可选，不设则从第一个带 formId 的菜单取
  export APAAS_MENU_ID="<菜单ID>"    # 可选，与 APAAS_FORM_ID 成对
  python scripts/verify_apaas_crud.py

依赖：需将 apaas-data-query/scripts 加入 PYTHONPATH，或从项目根目录执行：
  PYTHONPATH=".:apaas-data-query/scripts" python scripts/verify_apaas_crud.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def _ensure_apaas_client() -> None:
    """确保可导入 APaaSClient。"""
    if "query_apaas" in sys.modules:
        return
    scripts_dir = Path(__file__).resolve().parents[1] / "apaas-data-query" / "scripts"
    if scripts_dir.exists() and str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))


def _first_form_menu(menus: list) -> tuple[str, str] | None:
    """从菜单树中取第一个带 formId 的菜单，返回 (form_id, menu_id)。"""
    for item in menus or []:
        form_id = str(item.get("formId") or "").strip()
        menu_id = str(item.get("id") or "").strip()
        if form_id and menu_id:
            return (form_id, menu_id)
        for key in ("submenus", "children"):
            children = item.get(key, [])
            if children:
                found = _first_form_menu(children)
                if found:
                    return found
    return None


def main() -> int:
    _ensure_apaas_client()
    try:
        from query_apaas import APaaSClient
    except ImportError as e:
        print("请设置 PYTHONPATH 包含 apaas-data-query/scripts，例如：")
        print('  PYTHONPATH=".:apaas-data-query/scripts" python scripts/verify_apaas_crud.py')
        return 1

    url = os.environ.get("APAAS_URL", "").strip()
    user = os.environ.get("APAAS_USER", "").strip()
    password = os.environ.get("APAAS_PASSWORD", "").strip()
    if not url or not user or not password:
        print("请设置环境变量: APAAS_URL, APAAS_USER, APAAS_PASSWORD")
        return 1

    form_id = os.environ.get("APAAS_FORM_ID", "").strip()
    menu_id = os.environ.get("APAAS_MENU_ID", "").strip()

    print("1. 连接并登录...")
    client = APaaSClient(url)
    client.login(user, password)

    if not form_id or not menu_id:
        print("2. 未配置 APAAS_FORM_ID/APAAS_MENU_ID，从菜单取第一个表单...")
        menus = client.get_menus(use_v2=True)
        pair = _first_form_menu(menus)
        if not pair:
            print("未找到带 formId 的菜单，请手动设置 APAAS_FORM_ID 与 APAAS_MENU_ID")
            return 1
        form_id, menu_id = pair
        print(f"   使用 formId={form_id}, menuId={menu_id}")
    else:
        print("2. 使用配置的 formId/menuId")

    print("3. 获取字段映射...")
    field_map = client.get_field_mapping(form_id)
    if not field_map:
        print("   无字段配置，退出")
        return 1
    # 选第一个字段作为“唯一标识”字段用于创建/查询
    first_uuid = next(iter(field_map))
    first_label = field_map[first_uuid]
    unique_value = f"验收测试CRUD-{int(time.time())}"

    print("4. 新增一条测试记录...")
    try:
        result = client.save_form_data(
            form_id=form_id,
            data={first_uuid: unique_value},
            document_id="",
            row_id="",
            table_data={},
        )
    except Exception as e:
        print(f"   新增失败: {e}")
        return 1
    doc_id = str(result.get("documentId") or result.get("id") or "")
    row_id = str(result.get("rowId") or result.get("id") or "")
    if not doc_id:
        print("   保存成功但未返回 documentId/id，尝试通过查询定位...")
        page = client.query_form_data(form_id, menu_id, page=1, page_size=50)
        for row in page.get("table") or []:
            if str(row.get(first_uuid) or row.get(first_label) or "") == unique_value:
                doc_id = str(row.get("documentId") or row.get("id") or "")
                row_id = str(row.get("rowId") or row.get("id") or "")
                break
    if not doc_id:
        print("   无法定位新记录，请检查表单与权限")
        return 1
    print(f"   已创建 documentId={doc_id}, rowId={row_id}")

    print("5. 更新该条记录（同一字段改为 已更新）...")
    try:
        client.save_form_data(
            form_id=form_id,
            data={first_uuid: unique_value + "-已更新"},
            document_id=doc_id,
            row_id=row_id,
            table_data={},
        )
    except Exception as e:
        print(f"   更新失败: {e}")
        return 1
    print("   更新成功")

    print("6. 删除该条记录...")
    try:
        client.delete_record(form_id=form_id, document_id=doc_id)
    except Exception as e:
        print(f"   删除失败: {e}")
        return 1
    print("   删除成功")

    print("7. 全部通过（查询→新增→更新→删除）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
