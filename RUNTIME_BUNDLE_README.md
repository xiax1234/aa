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
