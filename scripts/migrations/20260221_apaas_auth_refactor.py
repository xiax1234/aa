"""Migrate apaas systems to SSO-ready shape.

Usage:
  python scripts/migrations/20260221_apaas_auth_refactor.py
"""

from __future__ import annotations

import json
from pathlib import Path

CFG = Path("config_data/datasources.json")


def main() -> None:
    if not CFG.exists():
        print("skip: config_data/datasources.json not found")
        return
    data = json.loads(CFG.read_text(encoding="utf-8"))
    systems = data.get("apaas_systems") or {}
    changed = 0
    for sid, item in systems.items():
        if not isinstance(item, dict):
            continue
        item.setdefault("auth_type", "client_credentials")
        item.setdefault("client_id", "")
        item.setdefault("client_secret_ref", "")
        item.setdefault("token_url", "")
        item.setdefault("scope", "")
        item.setdefault("credential_active", False)
        if item.get("username") or item.get("password") or item.get("password_ref"):
            item.setdefault("_legacy_auth_retained", True)
        changed += 1
    CFG.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"migrated apaas systems: {changed}")


if __name__ == "__main__":
    main()
