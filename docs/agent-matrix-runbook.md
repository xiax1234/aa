# Agent Matrix Runbook (11 Types + Capability-QA Acceptance)

## Goal
For each built-in agent type, we maintain **at least 1 published/enabled instance** and ensure that asking:

- “请说明你支持的 … 能力/方式/渠道/流程 …”

**always returns a capability list** (and does not fail with “缺少参数/缺少配置”).

This runbook documents how to start the system, run automation, and where to find evidence (JSON + screenshots).

## Start Services
From repo root:

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"
./start.sh
```

Notes:
- `./start.sh` will kill existing processes on ports `8000/3000` and start backend + frontend.
- Keep it running in a terminal tab while executing the suites.

## Run Full Suite (Bootstrap + API + Pytest + UI)

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"
./scripts/run_agent_matrix_suite.sh
```

The suite does:
1. Provision/refresh 11 instances (idempotent, tagged).
2. API automation suite:
   - health checks
   - capability-QA chat probe (must be capability list, `error_code == null`)
3. Pytest coverage (offline determinism) for “11 agent types exist”.
4. UI automation self-check (Playwright):
   - “My Agents” list visibility for all 11
   - open each instance chat page
   - send capability-QA prompts for all 11
   - screenshots for each page + probe

## Evidence Artifacts
All outputs are written to:

```text
reports/agent-matrix/
```

For a given run, check:
- `bootstrap-YYYYMMDD-HHMMSS.json`
- `api-suite-YYYYMMDD-HHMMSS.json`
- `ui-suite-YYYYMMDD-HHMMSS.json`
- `ui-shots-YYYYMMDD-HHMMSS/` (PNG screenshots)

## Acceptance Criteria (What “Pass” Means)
### API suite
For every agent type in `scripts/bootstrap_agent_matrix.py`:
- instance exists, enabled, published
- `/api/v1/agents/{type}/health` is healthy
- `/api/v1/chat` with the **capability-QA prompt** and `agent_instance_id`:
  - `error_code` is `null`
  - response contains:
    - `智能体: <agent_type>`
    - `能力清单`

### UI suite
For every agent type:
- Chat page loads with instance header visible
- Sending the same capability-QA prompt results in assistant message containing:
  - `智能体: <agent_type>`
  - `能力清单`

## Why This Matters
Previously, “capability” questions could accidentally trigger real execution and fail due to missing runtime parameters
(e.g. `api_agent` missing API URL, `notification_agent` missing recipients, `file_agent` missing file_path).
Now the orchestrator explicitly recognizes capability/help prompts and returns capability list deterministically.

