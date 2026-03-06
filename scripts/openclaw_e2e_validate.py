from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from marsagent.agents.openclaw_agent import OpenClawAgent
from marsagent.config.datasource_config import datasource_config
from marsagent.models.task_models import AgentTask
from marsagent.tools.openclaw_client import openclaw_client


@dataclass
class ScenarioResult:
    name: str
    ok: bool
    request_path: str
    summary: str
    assistant_preview: str


def _pick_skill(skills: list[dict[str, Any]]) -> str:
    names = [str(x.get("name") or "").strip() for x in skills if isinstance(x, dict)]
    names = [x for x in names if x]
    preferred = ["healthcheck", "weather", "write"]
    for p in preferred:
        if p in names:
            return p
    return names[0] if names else ""


def _pick_verbose_skill(skills: list[dict[str, Any]], fallback: str) -> str:
    names = [str(x.get("name") or "").strip() for x in skills if isinstance(x, dict)]
    names = [x for x in names if x]
    for n in names:
        if n not in {"healthcheck", "write"}:
            return n
    return fallback


def _mk_task(instruction: str, params: dict[str, Any]) -> AgentTask:
    return AgentTask(task_type="openclaw_agent", instruction=instruction, parameters=params, context={"source": "openclaw_e2e"})


async def _run() -> dict[str, Any]:
    datasource_config.load_from_file()
    systems = datasource_config.list_openclaw_systems()
    for s in systems:
        openclaw_client.register_system(s)

    target = datasource_config.get_openclaw_system("openclaw-main") or (systems[0] if systems else None)
    if not target:
        raise RuntimeError("no openclaw system configured")

    skills = await openclaw_client.list_remote_skills(target.id)
    selected_skill = _pick_skill(skills)
    verbose_skill = _pick_verbose_skill(skills, selected_skill)
    if not selected_skill:
        raise RuntimeError("no remote skills available")

    # sync local catalog for UI visibility
    target.skills_catalog = skills
    datasource_config.add_openclaw_system(target)
    datasource_config.save_to_file()

    agent = OpenClawAgent()
    common = {
        "system_id": target.id,
        "skill_name": selected_skill,
        "timeout_sec": 35,
        "payload": {"openclaw_session_key": "agent:main:main"},
    }

    scenarios = [
        (
            "dialog_query",
            "请查询当前网关是否在线，并给出一句结论。",
        ),
        (
            "dialog_analysis",
            "请对当前 OpenClaw 对话状态做简短分析，给出 2 条观察。",
        ),
        (
            "dialog_action_suggestion",
            "请给出将 skills 稳定接入 MarsAgent 的 3 条具体建议。",
        ),
        (
            "dialog_verbose_analysis",
            "请输出一段完整分析：当前集成状态、风险点、建议。",
        ),
    ]

    results: list[ScenarioResult] = []
    for i, (name, instruction) in enumerate(scenarios, start=1):
        params = dict(common)
        if name == "dialog_verbose_analysis":
            params["skill_name"] = verbose_skill
        params["idempotency_key"] = f"marsagent-e2e-{name}-{int(datetime.now().timestamp())}-{i}"
        task = _mk_task(instruction, params)
        res = await agent.execute(task)

        request_path = ""
        assistant_preview = ""
        if isinstance(res.data, dict):
            request_path = str(res.data.get("request_path") or "")
            data = res.data.get("data") if isinstance(res.data.get("data"), dict) else {}
            assistant_preview = str((data or {}).get("assistant_text") or "")[:220]

        ok = bool(res.success) and bool(request_path)
        results.append(
            ScenarioResult(
                name=name,
                ok=ok,
                request_path=request_path,
                summary=str(res.summary or res.error or ""),
                assistant_preview=assistant_preview,
            )
        )

    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "system_id": target.id,
        "base_url": target.base_url,
        "selected_skill": selected_skill,
        "skills_count": len(skills),
        "all_passed": all(r.ok for r in results),
        "results": [r.__dict__ for r in results],
    }


def _write_report(payload: dict[str, Any]) -> Path:
    reports_dir = Path("reports")
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "openclaw_e2e_latest.json"
    md_path = reports_dir / "openclaw_e2e_latest.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    lines = [
        "# OpenClaw E2E Validation",
        "",
        f"- Time: {payload['timestamp']}",
        f"- System: {payload['system_id']}",
        f"- Base URL: {payload['base_url']}",
        f"- Selected Skill: {payload['selected_skill']}",
        f"- Remote Skills Count: {payload['skills_count']}",
        f"- All Passed: {payload['all_passed']}",
        "",
        "## Scenarios",
    ]
    for row in payload.get("results", []):
        lines.extend(
            [
                f"- {row.get('name')}: {'PASS' if row.get('ok') else 'FAIL'}",
                f"  - request_path: {row.get('request_path')}",
                f"  - summary: {row.get('summary')}",
                f"  - assistant_preview: {row.get('assistant_preview')}",
            ]
        )
    md_path.write_text("\n".join(lines) + "\n")
    return md_path


if __name__ == "__main__":
    result = asyncio.run(_run())
    report_file = _write_report(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"report_file={report_file}")
