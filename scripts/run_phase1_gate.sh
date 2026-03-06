#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
SKIP_REGRESSION="${SKIP_REGRESSION:-0}"

printf '[phase1] compile check\n'
.venv/bin/python -m compileall marsagent >/dev/null

printf '[phase1] unit tests\n'
.venv/bin/pytest -q tests/test_model_registry.py tests/test_api.py tests/test_orchestrator.py \
  -k "models or replay_trace or missing_required_fields or empty_plan_summary or chat_success or ws_chat_forwards or model_registry"

if [[ "$SKIP_REGRESSION" == "1" ]]; then
  printf '[phase1] regression skipped (SKIP_REGRESSION=1)\n'
  exit 0
fi

printf '[phase1] backend health check: %s\n' "$BASE_URL"
if ! curl -fsS "$BASE_URL/api/v1/system/health" >/dev/null; then
  printf '[phase1] backend unavailable, skip regression. set SKIP_REGRESSION=1 to silence this check.\n' >&2
  exit 2
fi

printf '[phase1] regression-50\n'
./scripts/run_regression_50.sh --base-url "$BASE_URL"
