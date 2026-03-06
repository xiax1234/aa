#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = ROOT / "reports" / "quality"


@dataclass
class StepResult:
    name: str
    severity: str
    ok: bool
    elapsed_sec: float
    detail: str = ""


def _now() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _run_cmd(name: str, severity: str, cmd: list[str], cwd: Path | None = None) -> StepResult:
    started = time.time()
    proc = subprocess.run(
        cmd,
        cwd=str(cwd or ROOT),
        text=True,
        capture_output=True,
    )
    elapsed = round(time.time() - started, 2)
    ok = proc.returncode == 0
    tail = (proc.stdout + "\n" + proc.stderr).strip()[-600:]
    detail = tail if tail else f"exit={proc.returncode}"
    return StepResult(name=name, severity=severity, ok=ok, elapsed_sec=elapsed, detail=detail)


def _health_check(base_url: str) -> StepResult:
    started = time.time()
    ok = False
    detail = ""
    s = requests.Session()
    s.trust_env = False
    for i in range(3):
        try:
            resp = s.get(f"{base_url.rstrip('/')}/api/v1/system/health", timeout=5)
            ok = resp.status_code == 200 and str(resp.json().get("status", "")).lower() in {"healthy", "ok"}
            detail = f"attempt={i + 1} status_code={resp.status_code} body={str(resp.text)[:200]}"
            if ok:
                break
        except Exception as e:  # noqa: BLE001
            detail = f"attempt={i + 1} error={str(e)}"
        time.sleep(0.2)
    return StepResult(
        name="backend_health",
        severity="critical",
        ok=ok,
        elapsed_sec=round(time.time() - started, 2),
        detail=detail,
    )


def _chat_smoke(base_url: str, username: str, password: str) -> StepResult:
    started = time.time()
    s = requests.Session()
    s.trust_env = False
    try:
        login = s.post(
            f"{base_url.rstrip('/')}/api/v1/auth/login",
            json={"username": username, "password": password},
            timeout=15,
        )
        if login.status_code != 200:
            return StepResult(
                name="chat_smoke",
                severity="major",
                ok=False,
                elapsed_sec=round(time.time() - started, 2),
                detail=f"login_failed status={login.status_code} body={login.text[:180]}",
            )

        token = (login.json() or {}).get("access_token", "")
        if not token:
            return StepResult(
                name="chat_smoke",
                severity="major",
                ok=False,
                elapsed_sec=round(time.time() - started, 2),
                detail="missing_access_token",
            )

        chat = s.post(
            f"{base_url.rstrip('/')}/api/v1/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"message": "请用一句话说明你的能力范围。"},
            timeout=40,
        )
        if chat.status_code != 200:
            return StepResult(
                name="chat_smoke",
                severity="major",
                ok=False,
                elapsed_sec=round(time.time() - started, 2),
                detail=f"chat_failed status={chat.status_code} body={chat.text[:200]}",
            )

        payload = chat.json() or {}
        text = str(payload.get("response") or "")
        ok = bool(text.strip()) and not payload.get("error_code")
        return StepResult(
            name="chat_smoke",
            severity="major",
            ok=ok,
            elapsed_sec=round(time.time() - started, 2),
            detail=f"trace_id={payload.get('trace_id')} preview={text[:140]}",
        )
    except Exception as e:  # noqa: BLE001
        return StepResult(
            name="chat_smoke",
            severity="major",
            ok=False,
            elapsed_sec=round(time.time() - started, 2),
            detail=str(e),
        )


def _frontend_smoke(frontend_url: str) -> StepResult:
    started = time.time()
    s = requests.Session()
    s.trust_env = False
    try:
        resp = s.get(f"{frontend_url.rstrip('/')}/login", timeout=6)
        ok = resp.status_code in {200, 307, 308}
        detail = f"status_code={resp.status_code}"
    except Exception as e:  # noqa: BLE001
        ok = False
        detail = str(e)
    return StepResult(
        name="frontend_smoke",
        severity="major",
        ok=ok,
        elapsed_sec=round(time.time() - started, 2),
        detail=detail,
    )


def _to_markdown(profile: str, results: list[StepResult], report_path: Path) -> str:
    critical_failed = [r for r in results if r.severity == "critical" and not r.ok]
    major_failed = [r for r in results if r.severity == "major" and not r.ok]
    optional_failed = [r for r in results if r.severity == "optional" and not r.ok]

    if critical_failed:
        verdict = "FAIL"
    elif major_failed:
        verdict = "DEGRADED"
    else:
        verdict = "PASS"

    lines = [
        "# MarsAgent 质量自检报告（Latest）",
        "",
        f"- profile: `{profile}`",
        f"- generated_at: `{datetime.now().isoformat(timespec='seconds')}`",
        f"- verdict: `{verdict}`",
        f"- report_json: `{report_path.as_posix()}`",
        "",
        "## Step Results",
        "",
    ]

    for r in results:
        status = "PASS" if r.ok else "FAIL"
        lines.append(
            f"- [{status}] `{r.name}` | severity={r.severity} | elapsed={r.elapsed_sec}s | detail={r.detail.replace(chr(10), ' ')}"
        )

    lines.extend(
        [
            "",
            "## Failure Summary",
            "",
            f"- critical_failed: {len(critical_failed)}",
            f"- major_failed: {len(major_failed)}",
            f"- optional_failed: {len(optional_failed)}",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="MarsAgent quality self-check orchestrator")
    parser.add_argument("--profile", choices=["quick", "standard", "full"], default="standard")
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--frontend-url", default=os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default=os.environ.get("MARS_USERNAME", "admin"))
    parser.add_argument("--password", default=os.environ.get("MARS_PASSWORD", "admin123"))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument(
        "--skip-regression",
        action="store_true",
        help="When running full profile, skip regression-50 in phase1 gate.",
    )
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    steps: list[StepResult] = []
    py_bin = ROOT / ".venv" / "bin" / "python"
    if not py_bin.exists():
        print("missing .venv/bin/python", file=sys.stderr)
        return 2

    steps.append(_health_check(args.base_url))
    steps.append(_chat_smoke(args.base_url, args.username, args.password))
    steps.append(_frontend_smoke(args.frontend_url))

    health_step = next((x for x in steps if x.name == "backend_health"), None)
    chat_step = next((x for x in steps if x.name == "chat_smoke"), None)
    if health_step and chat_step and (not health_step.ok) and chat_step.ok:
        health_step.severity = "major"
        health_step.detail = f"{health_step.detail}; downgraded_to_major_because_chat_smoke_passed"

    steps.append(
        _run_cmd(
            name="compileall",
            severity="critical",
            cmd=[str(py_bin), "-m", "compileall", "marsagent"],
        )
    )

    steps.append(
        _run_cmd(
            name="pytest_core",
            severity="critical",
            cmd=[
                str(py_bin),
                "-m",
                "pytest",
                "-q",
                "tests/test_api.py",
                "tests/test_orchestrator.py",
                "tests/test_apaas_menu_matching.py",
                "tests/test_openclaw_dialog_scenarios.py",
            ],
        )
    )

    if args.profile in {"standard", "full"}:
        steps.append(
            _run_cmd(
                name="agent_matrix_suite",
                severity="major",
                cmd=["bash", "scripts/run_agent_matrix_suite.sh"],
            )
        )
        steps.append(
            _run_cmd(
                name="openclaw_e2e_verify",
                severity="optional",
                cmd=[str(py_bin), "scripts/run_openclaw_e2e_verify.py"],
            )
        )

    if args.profile == "full":
        env = os.environ.copy()
        env["SKIP_REGRESSION"] = "1" if args.skip_regression else "0"
        started = time.time()
        proc = subprocess.run(
            ["bash", "scripts/run_phase1_gate.sh"],
            cwd=str(ROOT),
            env=env,
            text=True,
            capture_output=True,
        )
        elapsed = round(time.time() - started, 2)
        steps.append(
            StepResult(
                name="phase1_gate",
                severity="major",
                ok=proc.returncode == 0,
                elapsed_sec=elapsed,
                detail=(proc.stdout + "\n" + proc.stderr).strip()[-600:],
            )
        )

    ts = _now()
    report_json = out_dir / f"quality-{args.profile}-{ts}.json"
    report_md_latest = out_dir / "quality-latest.md"

    critical_failed = [r for r in steps if r.severity == "critical" and not r.ok]
    major_failed = [r for r in steps if r.severity == "major" and not r.ok]
    optional_failed = [r for r in steps if r.severity == "optional" and not r.ok]
    verdict = "FAIL" if critical_failed else ("DEGRADED" if major_failed else "PASS")

    payload: dict[str, Any] = {
        "profile": args.profile,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "base_url": args.base_url,
        "verdict": verdict,
        "summary": {
            "total": len(steps),
            "failed": len([x for x in steps if not x.ok]),
            "critical_failed": len(critical_failed),
            "major_failed": len(major_failed),
            "optional_failed": len(optional_failed),
        },
        "steps": [asdict(x) for x in steps],
    }
    report_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_md_latest.write_text(_to_markdown(args.profile, steps, report_json), encoding="utf-8")

    print(f"quality_report_json={report_json.as_posix()}")
    print(f"quality_report_md={report_md_latest.as_posix()}")
    print(f"verdict={verdict}")
    return 0 if verdict in {"PASS", "DEGRADED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
