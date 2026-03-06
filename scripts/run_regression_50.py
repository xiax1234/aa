#!/usr/bin/env python3
"""执行 50 条回归用例并输出统计报告。"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = ROOT / "tests" / "regression_cases_50.json"
REPORT_DIR = ROOT / "reports" / "regression"


def _http_post_json(url: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def _evaluate_case(case: dict[str, Any], response: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    response_text = str(response.get("response") or "")
    error_code = response.get("error_code")
    execution_steps = response.get("execution_steps") or []

    checks: list[tuple[str, bool]] = []

    exp_code = case.get("expected_error_code")
    if exp_code is not None:
        checks.append(("error_code", error_code == exp_code))

    for sub in case.get("expected_contains", []) or []:
        checks.append((f"contains:{sub}", sub in response_text))

    exp_agent = case.get("expected_agent")
    if exp_agent:
        agents = [str(s.get("agent") or "") for s in execution_steps if isinstance(s, dict)]
        checks.append(("expected_agent", any(a == exp_agent for a in agents)))

    if case.get("expected_no_dispatch"):
        has_execute = any((s.get("phase") == "execute") for s in execution_steps if isinstance(s, dict))
        checks.append(("no_dispatch", not has_execute))

    passed = all(ok for _, ok in checks) if checks else (response.get("trace_id") is not None)

    detail = {
        "id": case.get("id"),
        "scene": case.get("scene"),
        "input": case.get("input"),
        "passed": passed,
        "checks": [{"name": n, "ok": ok} for n, ok in checks],
        "trace_id": response.get("trace_id"),
        "error_code": error_code,
        "intent": response.get("intent"),
        "response_preview": response_text[:200],
    }
    return passed, detail


def run(base_url: str, cases_path: Path, timeout: int) -> dict[str, Any]:
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or len(cases) < 50:
        raise SystemExit("回归用例不足 50 条")

    results: list[dict[str, Any]] = []
    pass_count = 0
    routed_count = 0
    routed_hit = 0
    clarification_hits = 0
    json_contract_ok = 0
    tool_contract_ok = 0
    error_buckets: dict[str, int] = {}

    start = time.time()
    for idx, case in enumerate(cases, start=1):
        payload = {
            "message": case.get("input", ""),
            "session_id": f"reg50-{idx}",
        }
        try:
            resp = _http_post_json(f"{base_url.rstrip('/')}/api/v1/chat", payload, timeout)
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode("utf-8"))
            except Exception:
                detail = {"detail": str(e)}
            resp = {"response": detail.get("detail", ""), "error_code": f"HTTP_{e.code}", "execution_steps": []}
        except Exception as e:  # noqa: BLE001
            resp = {"response": str(e), "error_code": "REQUEST_FAILED", "execution_steps": []}

        passed, detail = _evaluate_case(case, resp)
        pass_count += 1 if passed else 0
        results.append(detail)

        if case.get("expected_agent"):
            routed_count += 1
            if any(c["name"] == "expected_agent" and c["ok"] for c in detail["checks"]):
                routed_hit += 1

        if detail.get("error_code") == "MISSING_REQUIRED_FIELDS":
            clarification_hits += 1
        if detail.get("error_code"):
            ec = str(detail.get("error_code"))
            error_buckets[ec] = error_buckets.get(ec, 0) + 1

        # 结构合规：主字段存在且类型正确
        if isinstance(resp.get("charts", []), list) and isinstance(resp.get("execution_steps", []), list):
            json_contract_ok += 1
        agent_results = resp.get("agent_results") or {}
        if isinstance(agent_results, dict):
            per_ok = True
            for _, item in agent_results.items():
                if not isinstance(item, dict):
                    per_ok = False
                    break
                if "data" not in item or "explanation" not in item or "citations" not in item or "error_code" not in item:
                    per_ok = False
                    break
            if per_ok:
                tool_contract_ok += 1

    elapsed = round(time.time() - start, 3)

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "summary": {
            "total": len(cases),
            "passed": pass_count,
            "pass_rate": round(pass_count / len(cases), 4),
            "hit_rate": round((routed_hit / routed_count), 4) if routed_count else None,
            "clarification_rate": round(clarification_hits / len(cases), 4),
            "json_compliance_rate": round(json_contract_ok / len(cases), 4),
            "tool_contract_rate": round(tool_contract_ok / len(cases), 4),
            "elapsed_seconds": elapsed,
        },
        "error_buckets": dict(sorted(error_buckets.items(), key=lambda kv: kv[1], reverse=True)),
        "results": results,
    }


def _write_latest_md(report: dict[str, Any], report_json_path: Path) -> None:
    """Write regression-latest.md dashboard from report."""
    s = report.get("summary", {})
    gen = report.get("generated_at", "")
    lines = [
        "# MarsAgent 回归用例库看板（Latest）",
        "",
        f"- generated_at: `{gen}`",
        f"- report_json: `{report_json_path.name}`",
        "",
        "## 关键指标",
        "",
        f"| 指标 | 值 |",
        f"|------|-----|",
        f"| 用例总数 | {s.get('total', 0)} |",
        f"| 通过数 | {s.get('passed', 0)} |",
        f"| 通过率 | {s.get('pass_rate', 0):.2%} |",
        f"| 路由命中率 | {s.get('hit_rate') if s.get('hit_rate') is not None else 'N/A'} |",
        f"| JSON 合规率 | {s.get('json_compliance_rate', 0):.2%} |",
        f"| 工具契约合规率 | {s.get('tool_contract_rate', 0):.2%} |",
        f"| 耗时(s) | {s.get('elapsed_seconds', 0)} |",
        "",
    ]
    err_buckets = report.get("error_buckets", {})
    if err_buckets:
        lines.extend(["## 错误分布（Top）", ""])
        for ec, cnt in list(err_buckets.items())[:10]:
            lines.append(f"- `{ec}`: {cnt}")
        lines.append("")
    latest_md = REPORT_DIR / "regression-latest.md"
    latest_md.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.environ.get("MARS_BACKEND_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--timeout", type=int, default=45)
    args = parser.parse_args()

    report = run(args.base_url, Path(args.cases), args.timeout)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = REPORT_DIR / f"regression_50_{ts}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = report["summary"]
    _write_latest_md(report, out)
    print(json.dumps({"report": str(out), **summary}, ensure_ascii=False))


if __name__ == "__main__":
    main()
