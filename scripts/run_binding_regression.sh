#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

printf '[binding-regression] run capability-contract matrix\n'
.venv/bin/pytest -q tests/test_capability_contract.py

printf '[binding-regression] run agent-type allowed-bindings matrix\n'
.venv/bin/pytest -q tests/test_api.py -k "agent_type_allowed_bindings_matrix"

printf '[binding-regression] done\n'
