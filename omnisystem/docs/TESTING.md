# Omnisystem Testing Checklist

## Start the API server
- `python3 omnisystem/packages/core/interfaces/api/server.py`

## Smoke tests
- Level 1 (immediate):
  - `./omnisystem/packages/core/clients/jarvos.py focus start --level 1 --from headset`
- Level 2 (confirm):
  - `./omnisystem/packages/core/clients/jarvos.py focus start --level 2 --from headset --purpose "start focus" --scope focus --retention-seconds 3600`
  - `./omnisystem/packages/core/clients/jarvos.py confirm <token> --from watch --reason 'ok'`
- Level 3 (consent + delay + confirm):
  - `./omnisystem/packages/core/clients/jarvos.py focus start --level 3 --from phone --purpose "start focus" --scope focus --retention-seconds 3600`
  - `curl -sS -X POST http://127.0.0.1:7777/event -H 'Content-Type: application/json' -d '{"type":"CONSENT_DECLARED","payload":{"token":"<token>","purpose":"test level 3","statement":"I consent to test","channel":"phone"}}'`
  - `sleep 5`
  - `./omnisystem/packages/core/clients/jarvos.py confirm <token> --from watch --reason 'ok'`

## Data consent receipts
- `./omnisystem/packages/core/clients/jarvos.py consent grant --data-source calendar --action-name FOCUS_START --purpose "start focus" --scope focus --retention-seconds 3600 --from watch`

## Unit and integration tests
- `python3 -m unittest discover -s omnisystem/packages/core/tests`

## Check audit tail
- `curl -sS http://127.0.0.1:7777/audit`

## Common errors and fixes
- Connection refused:
  - `python3 omnisystem/packages/core/interfaces/api/server.py` (server must be running)
- Token expired:
  - Re-run the level 2/3 request and use the new token (TTL default is 300s)
- `bash: <TOKEN>: No such file or directory`:
  - Replace `<token>` with the actual token string (remove angle brackets)
- Python version typing issue:
  - Use `python3` (tested with 3.8+)
- Indentation errors:
  - Re-open the file and fix mixed tabs/spaces (use 4 spaces)
