# JarvOS Testing Checklist

## Start the API server
- `python3 interfaces/api/server.py`

## Smoke tests
- Level 1 (immediate):
  - `./clients/jarvos.py focus start --level 1 --from headset`
- Level 2 (confirm):
  - `./clients/jarvos.py focus start --level 2 --from headset --purpose "start focus" --scope focus --retention session`
  - `./clients/jarvos.py confirm <token> --from watch --reason 'ok'`
- Level 3 (consent + delay + confirm):
  - `./clients/jarvos.py focus start --level 3 --from phone --purpose "start focus" --scope focus --retention session`
  - `curl -sS -X POST http://127.0.0.1:7777/event -H 'Content-Type: application/json' -d '{"type":"CONSENT_DECLARED","payload":{"token":"<token>","purpose":"test level 3","statement":"I consent to test","channel":"phone"}}'`
  - `sleep 5`
  - `./clients/jarvos.py confirm <token> --from watch --reason 'ok'`

## Data consent receipts
- `./clients/jarvos.py consent grant --data-source calendar --purpose "start focus" --scope focus --retention session --from watch`

## Unit and integration tests
- `python3 -m unittest discover -s tests`

## Check audit tail
- `curl -sS http://127.0.0.1:7777/audit`

## Common errors and fixes
- Connection refused:
  - `python3 interfaces/api/server.py` (server must be running)
- Token expired:
  - Re-run the level 2/3 request and use the new token (TTL default is 300s)
- `bash: <TOKEN>: No such file or directory`:
  - Replace `<token>` with the actual token string (remove angle brackets)
- Python version typing issue:
  - Use `python3` (tested with 3.8+)
- Indentation errors:
  - Re-open the file and fix mixed tabs/spaces (use 4 spaces)
