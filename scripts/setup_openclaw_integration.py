#!/usr/bin/env python3
"""一键配置 OpenClaw 接入到 MarsAgent。

用途：
- 写入/更新 config_data/datasources.json 的 openclaw_systems
- API Key / Webhook Secret 自动写入 Vault（不明文落盘）
"""

from __future__ import annotations

import argparse
import os
from typing import Any

from marsagent.config.datasource_config import datasource_config
from marsagent.config.vault import vault
from marsagent.core.memory import init_session_store, session_store
from marsagent.models.schemas import OpenClawSystemConfig


def _parse_bool(value: str) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _read_opt(value: str | None, env_name: str, default: str = "") -> str:
    if value is not None and value != "":
        return value
    return os.environ.get(env_name, default)


def _mask(text: str) -> str:
    if not text:
        return ""
    if len(text) <= 6:
        return "*" * len(text)
    return text[:3] + "*" * (len(text) - 5) + text[-2:]


def _init_config_backend() -> str:
    """初始化与应用一致的配置后端（优先 MySQL，失败回退文件）。"""
    try:
        init_session_store()
        pool = getattr(session_store, "_pool", None)
        datasource_config.init(pool)
        return "mysql" if pool is not None else "file"
    except Exception:
        datasource_config.init(None)
        return "file"


def setup_openclaw(
    *,
    system_id: str,
    name: str,
    base_url: str,
    api_key: str,
    webhook_secret: str,
    default_workflow_id: str,
    default_skill_name: str,
    timeout_sec: int,
    enabled: bool,
    description: str,
) -> dict[str, Any]:
    backend = _init_config_backend()
    datasource_config.load_from_file()
    old = datasource_config.get_openclaw_system(system_id)

    api_key_ref = old.api_key_ref if old else ""
    webhook_secret_ref = old.webhook_secret_ref if old else ""
    api_key_store = ""
    webhook_store = ""

    if api_key:
        api_key_ref = f"openclaw_system:{system_id}"
        vault.store_credential(api_key_ref, api_key)
        api_key_store = ""
    else:
        api_key_store = old.api_key if old else ""

    if webhook_secret:
        webhook_secret_ref = f"openclaw_webhook:{system_id}"
        vault.store_credential(webhook_secret_ref, webhook_secret)
        webhook_store = ""
    else:
        webhook_store = old.webhook_secret if old else ""

    cfg = OpenClawSystemConfig(
        id=system_id,
        name=name,
        base_url=base_url,
        api_key=api_key_store,
        api_key_ref=api_key_ref,
        webhook_secret=webhook_store,
        webhook_secret_ref=webhook_secret_ref,
        default_workflow_id=default_workflow_id,
        default_skill_name=default_skill_name,
        timeout_sec=max(3, int(timeout_sec)),
        description=description,
        enabled=bool(enabled),
    )
    datasource_config.add_openclaw_system(cfg)
    datasource_config.save_to_file()

    return {
        "config_backend": backend,
        "id": cfg.id,
        "name": cfg.name,
        "base_url": cfg.base_url,
        "enabled": cfg.enabled,
        "default_workflow_id": cfg.default_workflow_id,
        "default_skill_name": cfg.default_skill_name,
        "timeout_sec": cfg.timeout_sec,
        "api_key_ref": cfg.api_key_ref,
        "webhook_secret_ref": cfg.webhook_secret_ref,
        "api_key_masked": _mask(api_key) if api_key else ("(kept)" if cfg.api_key_ref else ""),
        "webhook_secret_masked": _mask(webhook_secret) if webhook_secret else ("(kept)" if cfg.webhook_secret_ref else ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Setup OpenClaw integration for MarsAgent.")
    parser.add_argument("--id", default=os.environ.get("MARS_OPENCLAW_ID", "openclaw-main"))
    parser.add_argument("--name", default=os.environ.get("MARS_OPENCLAW_NAME", "OpenClaw 主系统"))
    parser.add_argument("--base-url", default=os.environ.get("MARS_OPENCLAW_BASE_URL", "http://127.0.0.1:18090"))
    parser.add_argument("--api-key", default=os.environ.get("MARS_OPENCLAW_API_KEY", ""))
    parser.add_argument("--webhook-secret", default=os.environ.get("MARS_OPENCLAW_WEBHOOK_SECRET", ""))
    parser.add_argument("--workflow-id", default=os.environ.get("MARS_OPENCLAW_WORKFLOW_ID", ""))
    parser.add_argument("--skill-name", default=os.environ.get("MARS_OPENCLAW_SKILL_NAME", ""))
    parser.add_argument("--timeout-sec", type=int, default=int(os.environ.get("MARS_OPENCLAW_TIMEOUT_SEC", "45")))
    parser.add_argument("--enabled", default=os.environ.get("MARS_OPENCLAW_ENABLED", "false"))
    parser.add_argument("--description", default=os.environ.get("MARS_OPENCLAW_DESCRIPTION", "OpenClaw 集成配置"))
    args = parser.parse_args()

    result = setup_openclaw(
        system_id=args.id,
        name=args.name,
        base_url=args.base_url,
        api_key=args.api_key,
        webhook_secret=args.webhook_secret,
        default_workflow_id=args.workflow_id,
        default_skill_name=args.skill_name,
        timeout_sec=args.timeout_sec,
        enabled=_parse_bool(args.enabled),
        description=args.description,
    )

    print("OpenClaw integration configured:")
    for k, v in result.items():
        print(f"- {k}: {v}")


if __name__ == "__main__":
    main()
