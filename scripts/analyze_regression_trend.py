#!/usr/bin/env python3
"""汇总最近回归报告，生成 regression-trend-latest.md 用于历史通过率看板。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "reports" / "regression"
OUT_MD = ROOT / "reports" / "regression" / "regression-trend-latest.md"
MAX_RECENT = 20


def _load_reports() -> list[dict[str, Any]]:
    files = sorted(REPORT_DIR.glob("regression_50_*.json"), key=lambda p: p.stat().st_mtime)
    data: list[dict[str, Any]] = []
    for f in files[-MAX_RECENT:]:
        try:
            data.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return data


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    rows = _load_reports()
    if not rows:
        OUT_MD.write_text(
            "# 回归趋势\n\n- 暂无历史报告，请先执行 `./scripts/run_regression_50.sh`。\n",
            encoding="utf-8",
        )
        print(f"trend_report={OUT_MD.as_posix()}")
        return 0

    lines = [
        "# MarsAgent 回归用例库趋势（Latest）",
        "",
        f"- generated_at: `{datetime.now().isoformat(timespec='seconds')}`",
        f"- sample_size: `{len(rows)}`",
        "",
        "## 最近一次",
        "",
    ]
    last = rows[-1]
    s = last.get("summary", {})
    lines.append(f"- 通过率: `{s.get('pass_rate', 0):.2%}`")
    lines.append(f"- JSON 合规率: `{s.get('json_compliance_rate', 0):.2%}`")
    lines.append(f"- 路由命中率: `{s.get('hit_rate') if s.get('hit_rate') is not None else 'N/A'}`")
    lines.append(f"- 时间: `{last.get('generated_at', '')}`")
    lines.extend(["", "## 历史通过率（最近 N 次）", ""])

    pass_rates = []
    for r in rows:
        summary = r.get("summary", {})
        rate = summary.get("pass_rate")
        if rate is not None:
            pass_rates.append((r.get("generated_at", ""), rate))
    for gen, rate in pass_rates[-10:]:
        lines.append(f"- `{gen}`: {rate:.2%}")
    avg = sum(p[1] for p in pass_rates) / len(pass_rates) if pass_rates else 0.0
    lines.extend(["", f"- 平均通过率: `{avg:.2%}`", ""])

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"trend_report={OUT_MD.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
