#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OPENAPI_JSON="$ROOT_DIR/openapi.json"

cd "$ROOT_DIR"

python3 - <<'PY'
import json
from marsagent.main import app

with open("openapi.json", "w", encoding="utf-8") as f:
    json.dump(app.openapi(), f, ensure_ascii=False, indent=2)
print("openapi.json generated")
PY

cd "$ROOT_DIR/frontend"

npx --yes openapi-typescript ../openapi.json -o src/api/schema.d.ts
npx --yes openapi-typescript-codegen \
  --input ../openapi.json \
  --output src/api/generated \
  --client fetch

echo "API client generated under frontend/src/api" 
