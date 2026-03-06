#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_PARENT="${1:-$ROOT_DIR/release}"
STAMP="$(date +%Y%m%d-%H%M%S)"
BUNDLE_DIR="$OUT_PARENT/marsagent-runtime-$STAMP"
TAR_PATH="$OUT_PARENT/marsagent-runtime-$STAMP.tar.gz"

mkdir -p "$OUT_PARENT"
mkdir -p "$BUNDLE_DIR"

echo "[1/3] Creating runtime bundle at: $BUNDLE_DIR"

# Exclude local caches, build artifacts, logs, and large local-only data.
rsync -a --delete \
  --exclude ".git/" \
  --exclude ".github/" \
  --exclude ".claude/" \
  --exclude ".cursor/" \
  --exclude ".venv/" \
  --exclude ".pytest_cache/" \
  --exclude "frontend/.next/" \
  --exclude "frontend/node_modules/" \
  --exclude "frontend/.git/" \
  --exclude "frontend/.turbo/" \
  --exclude "**/__pycache__/" \
  --exclude "*.pyc" \
  --exclude "*.pyo" \
  --exclude "reports/" \
  --exclude "trace_records.json" \
  --exclude "trace_records.json.bak" \
  --exclude "trace_records.json.lock" \
  --exclude "feedback_records.json" \
  --exclude "uploads/" \
  --exclude "config_data/" \
  --exclude "test.db" \
  --exclude "demo_data.db" \
  --exclude "docs/tasks-done/" \
  "$ROOT_DIR/" "$BUNDLE_DIR/"

echo "[2/3] Writing quick start file"
cat > "$BUNDLE_DIR/RUNTIME_BUNDLE_README.md" <<'EOF'
# MarsAgent Runtime Bundle

This bundle contains source code only (no local caches, no node_modules, no venv, no runtime data).

## Quick Start

1. Backend deps:
   - `python3 -m venv .venv`
   - `source .venv/bin/activate`
   - `pip install -r requirements.txt`

2. Frontend deps:
   - `cd frontend`
   - `npm install`
   - `npm run dev`

3. Backend run (repo root):
   - `source .venv/bin/activate`
   - `uvicorn marsagent.main:app --host 0.0.0.0 --port 8000`

## Not Included

- `.venv`, `frontend/node_modules`, `frontend/.next`
- runtime traces/logs/reports/uploads
- `config_data` (local bindings/configs)

If you need to migrate local config too, manually copy `config_data/` from your original workspace.
EOF

echo "[3/3] Creating compressed archive: $TAR_PATH"
tar -czf "$TAR_PATH" -C "$OUT_PARENT" "$(basename "$BUNDLE_DIR")"

echo
echo "Bundle directory:"
echo "  $BUNDLE_DIR"
echo "Bundle tar.gz:"
echo "  $TAR_PATH"
echo
echo "Sizes:"
du -sh "$BUNDLE_DIR" "$TAR_PATH"
