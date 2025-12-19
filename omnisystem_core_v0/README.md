# Omnisystem Core v0

Local-only governance core with SQLite, a minimal HTTP API, and a CLI (OmniShell).

## What it does
- Stores events and audit logs locally in SQLite.
- Exposes a local HTTP API on `127.0.0.1:7331`.
- Provides a CLI that routes commands through the API and records audit decisions.
- Stubs JarvOS decisions for auditability (`NONE` / `BANNER` / `OVERLAY`).

## Requirements
- Python 3 (stdlib only)

## Run the server
```
python3 app.py
```

## Extension sync (local-only)
With the server running, the Digital Spirituality Guardian extension will POST events to:
`http://127.0.0.1:7331/event`

To verify:
1. Start the server: `python3 app.py`
2. Browse attention economy sites and trigger the banner/overlay.
3. Run: `python3 omnishell.py today` to see domain summaries with `total_ms` and event counts.
4. Confirm `last_decision_action` is present for domains with decisions.

If core is not running, the extension continues to operate using local heuristics without errors.

## OmniShell (CLI)
```
python3 omnishell.py status
python3 omnishell.py today
python3 omnishell.py "why last"
python3 omnishell.py "export all"
python3 omnishell.py "export today"
python3 omnishell.py "delete all"
python3 omnishell.py "allow example.com"
python3 omnishell.py "block example.com"
python3 omnishell.py "mode soft"
python3 omnishell.py "mode strict"
python3 omnishell.py "import sample_data/example.json"
```

## HTTP API
### POST /event
```
curl -sS -X POST http://127.0.0.1:7331/event \
  -H 'Content-Type: application/json' \
  -d '{"source":"extension","type":"ATTENTION_PATTERN_DETECTED","domain":"www.youtube.com","payload":{"adLikeCount":12}}'
```

### GET /summary/today
```
curl -sS http://127.0.0.1:7331/summary/today
```

### GET /events?limit=50
```
curl -sS "http://127.0.0.1:7331/events?limit=50"
```

### GET /audit?limit=50
```
curl -sS "http://127.0.0.1:7331/audit?limit=50"
```

### POST /command
```
curl -sS -X POST http://127.0.0.1:7331/command \
  -H 'Content-Type: application/json' \
  -d '{"command":"status"}'
```

## Notes
- Data is stored in `omnisystem.db` in this folder.
- Exports are written to `exports/`.
- `mode soft|strict` persists in `config.json`.
- `delete all` requires confirmation in the CLI.
