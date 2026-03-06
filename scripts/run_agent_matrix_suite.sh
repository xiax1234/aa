#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

PY_BIN="${PY_BIN:-./.venv/bin/python}"
BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
RUN_PHASE1_REGRESSION="${RUN_PHASE1_REGRESSION:-0}"
if [[ ! -x "${PY_BIN}" ]]; then
  echo "[agent-matrix] Python not found: ${PY_BIN}" >&2
  exit 1
fi

echo "[agent-matrix] 1) bootstrap instances"
"${PY_BIN}" scripts/bootstrap_agent_matrix.py --cleanup-tmp

echo "[agent-matrix] 2) api automation suite"
"${PY_BIN}" scripts/test_agent_matrix_api.py

echo "[agent-matrix] 3) pytest coverage (11 agent types)"
"${PY_BIN}" -m pytest -q tests/test_agent_type_coverage.py

echo "[agent-matrix] 4) ui automation self-check"
"${PY_BIN}" scripts/ui_test_agent_matrix.py

if [[ "${RUN_PHASE1_REGRESSION}" == "1" ]]; then
  echo "[agent-matrix] 5) phase1 regression-50"
  "${PY_BIN}" scripts/run_regression_50.py --base-url "${BASE_URL}"
fi

echo "[agent-matrix] done"
