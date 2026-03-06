#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
SKIP_HTTP="${SKIP_HTTP:-0}"

printf '[p0-smoke] compile check\n'
.venv/bin/python -m compileall marsagent >/dev/null

printf '[p0-smoke] targeted tests\n'
.venv/bin/pytest -q \
  tests/test_capability_contract.py \
  tests/test_llm_models_store.py \
  tests/test_api.py -k "allowed_bindings or test_mcp_service or test_model"

if [[ "$SKIP_HTTP" == "1" ]]; then
  printf '[p0-smoke] http smoke skipped (SKIP_HTTP=1)\n'
  exit 0
fi

printf '[p0-smoke] health check: %s\n' "$BASE_URL"
curl -fsS "$BASE_URL/api/v1/system/health" >/dev/null

printf '[p0-smoke] capabilities endpoint\n'
curl -fsS "$BASE_URL/api/v1/system/capabilities" >/dev/null

printf '[p0-smoke] done\n'
