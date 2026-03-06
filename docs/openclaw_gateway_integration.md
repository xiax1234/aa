# OpenClaw Gateway Integration (MarsAgent)

## Current status
- OpenClaw system: `openclaw-main`
- Base URL: `http://127.0.0.1:18789`
- Auth: `api_key_ref=openclaw_system:openclaw-main` (stored in vault)
- Skills catalog synced from gateway (`skills.status`)

## What is implemented
- REST skill discovery + gateway WS fallback (`skills.status`).
- REST call fallback to gateway chat (`chat.send` + `chat.history`) when REST endpoints are not available in gateway mode.
- Localhost token auto-fallback:
  - If no `api_key`/`api_key_ref`, MarsAgent reads `OPENCLAW_GATEWAY_TOKEN`.
  - If still empty and URL is loopback (`127.0.0.1`/`localhost`), it reads `~/.openclaw/openclaw.json` (`gateway.auth.token`).

## Re-run validation
```bash
.venv/bin/python scripts/openclaw_e2e_validate.py
```

Outputs:
- `reports/openclaw_e2e_latest.json`
- `reports/openclaw_e2e_latest.md`

## Notes
- In gateway-only mode, `request_path` will be `gateway.chat.send`.
- Some skills may return minimal responses such as `NO_REPLY`; this is OpenClaw skill behavior, not MarsAgent transport failure.
