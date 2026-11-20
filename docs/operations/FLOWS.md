# Omnisystem Operational Flows

> Historical action and confirmation flows. The installed legacy event client and listener refuse these operations. See the [current operation inventory](../architecture/OPERATION_INVENTORY.md).

This document shows the main action flows with concrete CLI and HTTP examples.

## 1) Level 1 action flow (immediate execution)
Level 1 actions execute after policy check (no confirmation token).

Steps:
1. Client publishes `ACTION_REQUESTED`.
2. ActionGate enforces sanctuary mode and policy.
3. Outcome is emitted (`ACTION_EXECUTED` or `ACTION_REFUSED`) and audited.

CLI example:
```
python3 -m jarvos.interfaces.cli.event_client focus start --level 1 --from headset
```

HTTP example:
```
curl -sS -X POST http://127.0.0.1:7777/event \
  -H 'Content-Type: application/json' \
  -d '{"type":"ACTION_REQUESTED","payload":{"name":"FOCUS_START","privilege_level":1,"channel":"headset"}}'
```

## 2) Level 2 flow (confirmation required)
Flow: `ACTION_REQUESTED` -> `CONFIRMATION_REQUIRED` -> `CONFIRMATION_GRANTED` -> `ACTION_EXECUTED`

Steps:
1. Client publishes `ACTION_REQUESTED` with `privilege_level: 2`.
2. ActionGate emits `CONFIRMATION_REQUIRED` with a one-time token.
3. Client submits `CONFIRMATION_GRANTED` with the token.
4. ActionGate executes (policy check) and emits `ACTION_EXECUTED`.

CLI example:
```
python3 -m jarvos.interfaces.cli.event_client focus start --level 2 --from headset --purpose "start focus" --scope focus --retention-seconds 3600
python3 -m jarvos.interfaces.cli.event_client confirm <token> --from watch --reason 'ok'
```

HTTP example (request + include results):
```
curl -sS -X POST "http://127.0.0.1:7777/event?include=1&wait=0.1" \
  -H 'Content-Type: application/json' \
  -d '{"type":"ACTION_REQUESTED","payload":{"name":"FOCUS_START","privilege_level":2,"channel":"headset","purpose":"start focus","scope":"focus","retention_seconds":3600,"confidence":0.9,"data_sources":[]}}'
```

HTTP example (confirm):
```
curl -sS -X POST http://127.0.0.1:7777/event \
  -H 'Content-Type: application/json' \
  -d '{"type":"CONFIRMATION_GRANTED","payload":{"token":"<token>","reason":"ok","channel":"watch"}}'
```

## 3) Level 3 flow (explicit consent + delay + confirmation)
Flow: `ACTION_REQUESTED` -> `CONSENT_REQUIRED` -> `CONSENT_DECLARED` -> `CONSENT_RECORDED` -> (delay) -> `CONFIRMATION_GRANTED` -> `ACTION_EXECUTED`

Steps:
1. Client publishes `ACTION_REQUESTED` with `privilege_level: 3`.
2. ActionGate emits `CONSENT_REQUIRED` with a token and required fields.
3. Client sends `CONSENT_DECLARED` with purpose and a statement containing "I consent".
4. ActionGate emits `CONSENT_RECORDED`.
5. Wait for the enforced delay (default 5s).
6. Client sends `CONFIRMATION_GRANTED`.
7. ActionGate executes (policy check) and emits `ACTION_EXECUTED`.

HTTP example (request):
```
curl -sS -X POST "http://127.0.0.1:7777/event?include=1&wait=0.1" \
  -H 'Content-Type: application/json' \
  -d '{"type":"ACTION_REQUESTED","payload":{"name":"FOCUS_START","privilege_level":3,"channel":"phone","purpose":"start focus","scope":"focus","retention_seconds":3600,"confidence":0.9,"data_sources":[]}}'
```

HTTP example (consent):
```
curl -sS -X POST http://127.0.0.1:7777/event \
  -H 'Content-Type: application/json' \
  -d '{"type":"CONSENT_DECLARED","payload":{"token":"<token>","purpose":"start a deep focus session","statement":"I consent to start focus","channel":"phone"}}'
```

HTTP example (confirm after delay):
```
curl -sS -X POST http://127.0.0.1:7777/event \
  -H 'Content-Type: application/json' \
  -d '{"type":"CONFIRMATION_GRANTED","payload":{"token":"<token>","reason":"ok","channel":"watch"}}'
```

## Read endpoints
Tail audit log:
```
curl -sS http://127.0.0.1:7777/audit
```

Read recent events:
```
curl -sS http://127.0.0.1:7777/events
curl -sS "http://127.0.0.1:7777/events?since=12"
```

## Failure modes
- Invalid or expired token: `ACTION_REFUSED` with reason "Confirmation invalid or expired" or "Consent invalid or expired".
- Unauthorized requester channel: `ACTION_REFUSED` (e.g., privilege >= 2 without `can_request`).
- Unauthorized confirmer channel: `ACTION_REFUSED` (e.g., channel without `can_confirm`).
- Sanctuary refusal: `ACTION_REFUSED` when sanctuary mode is enabled and the action is not allowed.
- Missing data consent: `DATA_CONSENT_REQUIRED` with required data sources.
