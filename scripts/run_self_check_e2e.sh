#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

PY_BIN="${PY_BIN:-./.venv/bin/python}"
if [[ ! -x "${PY_BIN}" ]]; then
  echo "[self-check] Python not found: ${PY_BIN}" >&2
  exit 1
fi

FRONTEND_URL="${FRONTEND_URL:-http://127.0.0.1:3000}"
BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8000}"
PHASE1_GATE="${PHASE1_GATE:-1}"
PHASE1_SKIP_REGRESSION="${PHASE1_SKIP_REGRESSION:-0}"

started_backend=false
started_frontend=false
backend_pid=""
frontend_pid=""

cleanup() {
  local code=$?
  if [[ "${started_backend}" == "true" && -n "${backend_pid}" ]]; then
    kill "${backend_pid}" >/dev/null 2>&1 || true
  fi
  if [[ "${started_frontend}" == "true" && -n "${frontend_pid}" ]]; then
    kill "${frontend_pid}" >/dev/null 2>&1 || true
  fi
  exit "${code}"
}
trap cleanup INT TERM EXIT

is_up() {
  local url="$1"
  curl -fsS -m 2 "${url}" >/dev/null 2>&1
}

wait_up() {
  local name="$1"
  local url="$2"
  local tries="${3:-30}"
  for _ in $(seq 1 "${tries}"); do
    if is_up "${url}"; then
      echo "[self-check] ${name} ready: ${url}"
      return 0
    fi
    sleep 1
  done
  echo "[self-check] ${name} not ready: ${url}" >&2
  return 1
}

echo "[self-check] preflight"
if [[ ! -d "frontend/node_modules" ]]; then
  echo "[self-check] missing frontend/node_modules; run: cd frontend && npm install" >&2
  exit 1
fi

echo "[self-check] ensure services"
if ! is_up "${BACKEND_URL}/api/v1/system/health"; then
  echo "[self-check] starting backend (8000)"
  "${PY_BIN}" -m uvicorn marsagent.main:app --host 0.0.0.0 --port 8000 >/tmp/marsagent-backend.log 2>&1 &
  backend_pid="$!"
  started_backend=true
  wait_up "Backend" "${BACKEND_URL}/api/v1/system/health" 40
else
  echo "[self-check] backend already up"
fi

if ! is_up "${FRONTEND_URL}/login"; then
  echo "[self-check] starting frontend (3000)"
  (cd frontend && PATH="$HOME/.local/node/bin:$PATH" npm run dev >/tmp/marsagent-frontend.log 2>&1) &
  frontend_pid="$!"
  started_frontend=true
  wait_up "Frontend" "${FRONTEND_URL}/login" 50
else
  echo "[self-check] frontend already up"
fi

echo "[self-check] run agent-matrix suite"
./scripts/run_agent_matrix_suite.sh

if [[ "${PHASE1_GATE}" == "1" ]]; then
  echo "[self-check] run phase1 gate"
  BASE_URL="${BACKEND_URL}" SKIP_REGRESSION="${PHASE1_SKIP_REGRESSION}" ./scripts/run_phase1_gate.sh
fi

echo "[self-check] update docs/self-check-status.md"
"${PY_BIN}" scripts/update_self_check_status.py

echo "[self-check] done"
