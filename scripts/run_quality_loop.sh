#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

PY_BIN="${PY_BIN:-./.venv/bin/python}"
PROFILE="${PROFILE:-standard}"

if [[ ! -x "${PY_BIN}" ]]; then
  echo "[quality-loop] Python not found: ${PY_BIN}" >&2
  exit 1
fi

echo "[quality-loop] profile=${PROFILE}"
"${PY_BIN}" scripts/run_quality_loop.py --profile "${PROFILE}" "$@"

echo "[quality-loop] update trend report"
"${PY_BIN}" scripts/analyze_quality_trend.py
