#!/usr/bin/env python3
"""一键跑 aPaaS 能力发现：从环境变量读 URL/账号/密码，执行发现并写入 JSON 报告。"""

import os
import sys
from pathlib import Path

# 保证能 import 同目录的 discover_apaas_capabilities / query_apaas
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from discover_apaas_capabilities import run_discovery

OUTPUT_JSON = Path(__file__).resolve().parent / "discover_report_crm.json"
OUTPUT_API_LIST_MD = Path(__file__).resolve().parent / "discover_api_list.md"


def main():
    url = os.environ.get("APAAS_URL", "https://apaas-dev8.dfy.definesys.cn/app/dragonfly/crm/")
    account = os.environ.get("APAAS_ACCOUNT", "17621440039")
    password = os.environ.get("APAAS_PASSWORD", "definesys2019")

    if not url.endswith("/"):
        url += "/"

    print("运行 aPaaS 能力发现...")
    print(f"  URL: {url}")
    print(f"  Account: {account}")
    report = run_discovery(url, account, password)

    import json
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"报告已写入: {OUTPUT_JSON}")

    # 同时生成易读的 API 列表 Markdown
    lines = [
        "# aPaaS 能力发现 - API 列表",
        "",
        f"> 环境: {report.get('url')}",
        "",
        "| 能力 key | 中文名 | 状态 | 说明 |",
        "|----------|--------|------|------|",
    ]
    for key, c in report.get("capabilities", {}).items():
        name = c.get("name_cn", key)
        status = c.get("status", "?")
        detail = (c.get("detail") or "")[:60].replace("|", " ")
        lines.append(f"| {key} | {name} | {status} | {detail} |")
    lines.extend(["", "**状态**: ok=可用 skip=未执行 error=异常/路径不对", ""])
    with open(OUTPUT_API_LIST_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"API 列表已写入: {OUTPUT_API_LIST_MD}")

    ok_count = sum(1 for c in report.get("capabilities", {}).values() if c.get("status") == "ok")
    print(f"登录: {report.get('login')}  能力可用数: {ok_count}")
    return 0 if report.get("login") == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
