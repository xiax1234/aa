#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "reports" / "agent-matrix"
OUT_MD = ROOT / "docs" / "self-check-status.md"


def _latest_file(glob_pat: str) -> Path | None:
    files = list(REPORT_DIR.glob(glob_pat))
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def _latest_dir(glob_pat: str) -> Path | None:
    dirs = [p for p in REPORT_DIR.glob(glob_pat) if p.is_dir()]
    if not dirs:
        return None
    return max(dirs, key=lambda p: p.stat().st_mtime)


def _load_json(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    bootstrap = _latest_file("bootstrap-*.json")
    api_suite = _latest_file("api-suite-*.json")
    ui_suite = _latest_file("ui-suite-*.json")
    ui_shots = _latest_dir("ui-shots-*")

    b = _load_json(bootstrap)
    a = _load_json(api_suite)
    u = _load_json(ui_suite)

    ok = bool(b.get("ok", False) and a.get("ok", False) and u.get("ok", False))
    hard_failures: list[str] = []
    for src in (a, u):
        for x in src.get("hard_failures", []) or []:
            s = str(x).strip()
            if s:
                hard_failures.append(s)

    ts = datetime.now().isoformat(timespec="seconds")

    lines = [
        "# MarsAgent 自检状态（Latest）",
        "",
        "> 本文件由 `scripts/run_self_check_e2e.sh` + `scripts/update_self_check_status.py` 自动更新。",
        "",
        f"- updated_at: {ts}",
        f"- ok: {str(ok).lower()}",
        f"- bootstrap: {bootstrap.as_posix() if bootstrap else 'n/a'}",
        f"- api_suite: {api_suite.as_posix() if api_suite else 'n/a'}",
        f"- ui_suite: {ui_suite.as_posix() if ui_suite else 'n/a'}",
        f"- ui_shots_dir: {ui_shots.as_posix() if ui_shots else 'n/a'}",
        "",
        "## Summary",
        "",
        f"- bootstrap.updated: {len(b.get('updated') or [])} / created: {len(b.get('created') or [])} / failed: {len(b.get('failed') or [])}",
        f"- api_suite.hard_failure_count: {int(a.get('summary', {}).get('hard_failure_count') or 0)}",
        f"- ui_suite.hard_failure_count: {int(u.get('summary', {}).get('hard_failure_count') or 0)}",
        "",
        "## Hard Failures",
        "",
    ]
    if hard_failures:
        for f in hard_failures[:30]:
            lines.append(f"- {f}")
        if len(hard_failures) > 30:
            lines.append(f"- ... ({len(hard_failures) - 30} more)")
    else:
        lines.append("- (none)")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

