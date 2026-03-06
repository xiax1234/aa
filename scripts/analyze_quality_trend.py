#!/usr/bin/env python3
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "reports" / "quality"
OUT_MD = ROOT / "reports" / "quality" / "quality-trend-latest.md"


def _load_reports() -> list[dict[str, Any]]:
    files = sorted(REPORT_DIR.glob("quality-*.json"), key=lambda p: p.stat().st_mtime)
    data: list[dict[str, Any]] = []
    for f in files[-30:]:
        try:
            data.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return data


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    rows = _load_reports()
    if not rows:
        OUT_MD.write_text("# Quality Trend\n\n- no reports found\n", encoding="utf-8")
        print(f"trend_report={OUT_MD.as_posix()}")
        return 0

    verdict_counter = Counter(str(x.get("verdict", "UNKNOWN")) for x in rows)
    fail_steps = Counter()
    fail_by_severity: dict[str, int] = defaultdict(int)
    profile_counter = Counter(str(x.get("profile", "unknown")) for x in rows)

    for row in rows:
        for step in row.get("steps", []) or []:
            if not step.get("ok", False):
                fail_steps[str(step.get("name", "unknown"))] += 1
                fail_by_severity[str(step.get("severity", "unknown"))] += 1

    top_steps = fail_steps.most_common(8)
    recent = rows[-3:]
    recent_verdicts = [str(x.get("verdict", "UNKNOWN")) for x in recent]
    recent_pass_rate = (
        sum(1 for x in recent_verdicts if x == "PASS") / len(recent_verdicts) if recent_verdicts else 0.0
    )
    lines = [
        "# MarsAgent 质量趋势（Latest）",
        "",
        f"- generated_at: `{datetime.now().isoformat(timespec='seconds')}`",
        f"- sample_size: `{len(rows)}`",
        f"- recent_3_pass_rate: `{recent_pass_rate:.2f}`",
        f"- recent_3_verdicts: `{', '.join(recent_verdicts)}`",
        "",
        "## Verdict Distribution",
        "",
    ]
    for k, v in verdict_counter.items():
        lines.append(f"- {k}: {v}")

    lines.extend(["", "## Profile Distribution", ""])
    for k, v in profile_counter.items():
        lines.append(f"- {k}: {v}")

    lines.extend(["", "## Failed Steps TopN", ""])
    if top_steps:
        for name, cnt in top_steps:
            lines.append(f"- {name}: {cnt}")
    else:
        lines.append("- (none)")

    lines.extend(["", "## Failed By Severity", ""])
    for sev in ("critical", "major", "optional", "unknown"):
        if sev in fail_by_severity:
            lines.append(f"- {sev}: {fail_by_severity[sev]}")

    suggestions: list[str] = []
    if fail_steps.get("backend_health", 0) > 0 and (not recent_verdicts or recent_verdicts[-1] != "PASS"):
        suggestions.append("稳定后端健康检查（检查 8000 端口监听与反向代理 502 链路）。")
    if fail_steps.get("chat_smoke", 0) > 0 and (not recent_verdicts or recent_verdicts[-1] != "PASS"):
        suggestions.append("优先修复登录/主对话链路，确保 chat_smoke 连续通过。")
    if fail_steps.get("frontend_smoke", 0) > 0 and (not recent_verdicts or recent_verdicts[-1] != "PASS"):
        suggestions.append("修复前端 3000 登录页可达性（启动顺序/代理配置）。")
    if fail_steps.get("agent_matrix_suite", 0) > 0:
        suggestions.append("拆分 agent-matrix 失败项，按 agent_type 建立责任人和回归。")
    if not suggestions:
        suggestions.append("当前趋势稳定，可增加更严格的 full 档频次。")

    lines.extend(["", "## Next Actions", ""])
    for s in suggestions:
        lines.append(f"- {s}")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"trend_report={OUT_MD.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
