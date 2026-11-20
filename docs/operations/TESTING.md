# Omnisystem Testing Checklist

> Historical demo checklist. Its positive event commands are fixture or archival evidence. Use the [current operation inventory](../architecture/OPERATION_INVENTORY.md) and the [development instructions](../../README.md#development).

## Start the API server
- `python3 -m jarvos.interfaces.api.event_server`

## Smoke tests
- Level 1 (immediate):
  - `python3 -m jarvos.interfaces.cli.event_client focus start --level 1 --from headset`
- Level 2 (confirm):
  - `python3 -m jarvos.interfaces.cli.event_client focus start --level 2 --from headset --purpose "start focus" --scope focus --retention-seconds 3600`
  - `python3 -m jarvos.interfaces.cli.event_client confirm <token> --from watch --reason 'ok'`
- Level 3 (consent + delay + confirm):
  - `python3 -m jarvos.interfaces.cli.event_client focus start --level 3 --from phone --purpose "start focus" --scope focus --retention-seconds 3600`
  - `curl -sS -X POST http://127.0.0.1:7777/event -H 'Content-Type: application/json' -d '{"type":"CONSENT_DECLARED","payload":{"token":"<token>","purpose":"test level 3","statement":"I consent to test","channel":"phone"}}'`
  - `sleep 5`
  - `python3 -m jarvos.interfaces.cli.event_client confirm <token> --from watch --reason 'ok'`

## Data consent receipts
- `python3 -m jarvos.interfaces.cli.event_client consent grant --data-source calendar --action-name FOCUS_START --purpose "start focus" --scope focus --retention-seconds 3600 --from watch`

## Unit and integration tests
- `python3 -m pytest tests`

## Check audit tail
- `curl -sS http://127.0.0.1:7777/audit`

## Common errors and fixes
- Connection refused:
  - `python3 -m jarvos.interfaces.api.event_server` (server must be running)
- Token expired:
  - Re-run the level 2/3 request and use the new token (TTL default is 300s)
- `bash: <TOKEN>: No such file or directory`:
  - Replace `<token>` with the actual token string (remove angle brackets)
- Python version typing issue:
  - Use `python3` (tested with 3.8+)
- Indentation errors:
  - Re-open the file and fix mixed tabs/spaces (use 4 spaces)
