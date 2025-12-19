# JarvOS

JarvOS is a local-first, voice-first continuity operating system that protects
a user's health, attention, agency, and execution across devices. It is built
as a governed action execution system: clients request actions, the kernel
enforces policy and consent, and every decision is auditable.

## What JarvOS Is
JarvOS is designed around one core idea: sensitive actions should require
confirmation from a separate, trusted channel before execution. This creates
an enforceable, multi-device security boundary.

If you are looking for the concrete MVP scope and demo flow, see:
- `docs/MVP.md`

## Core Principles
- One brain, many terminals
- Consent / Scope / Purpose / Retention
- Sanctuary Mode
- Privilege and authorization levels
- Auditability (user-owned logs)

## Architecture at a Glance
JarvOS is a local-first kernel with a single event bus. Interfaces and clients
never execute actions directly; they publish events into the bus. The kernel
enforces policy, privilege escalation, sanctuary state, and audit logging
before any action is allowed.

Sequence sketch:
```
Client/Interface
  | POST /event (ACTION_REQUESTED)
  v
EventBus -> ActionGate -> PolicyEngine
  |            |             |
  |            +-- Sanctuary/Channel/Privilege checks
  |                          |
  +--> Outcome event --------+--> Audit log append
```

## Core Components
- `kernel/bus.py` (`EventBus`): in-process pub/sub for all events.
- `kernel/gate.py` (`ActionGate`): central decision point; enforces sanctuary
  mode, channel permissions, privilege escalation, and policy. Always audits.
- `kernel/policy.py` (`PolicyEngine`): validates action declarations and returns
  allow/deny decisions.
- `kernel/confirm.py` (`ConfirmationManager`): manages confirmation tokens, TTL,
  level-3 consent records, and enforced delay between consent and confirmation.
- `kernel/consent.py` (`ConsentRegistry`): stores data consent receipts and
  supports revocation.
- `kernel/schema.py`: validates action payloads for required fields.
- `interfaces/api/server.py`: HTTP server that exposes the bus (`POST /event`)
  and state/audit endpoints (`GET /state`, `GET /audit`, `GET /events`).
- `clients/jarvos.py`: CLI client for requesting actions and confirmations.

## Privilege Levels
Privilege levels describe required friction before execution:
- Level 0: low risk, executes immediately after policy check.
- Level 1: medium risk, executes immediately after policy check.
- Level 2: confirmation required (token issued and must be confirmed).
- Level 3: explicit consent required, enforced delay, then confirmation.

## Channels and Separation of Duties
Channels define who can request actions and who can confirm or consent.
Channel permissions live in `kernel/channels.py` and include:
- `can_request`: required for privilege >= 2 requests.
- `can_confirm`: required to confirm or consent.

For privilege >= 2, the ActionGate rejects actions that omit a channel or come
from a channel without the required permission. This is the mechanism that
enforces the multi-device boundary.

## Sanctuary Mode
Sanctuary mode is a global kernel state that blocks non-essential actions.
While enabled:
- Safety-critical actions are allowed.
- Sanctuary toggles and status queries are allowed.
- High privilege actions (level 2+) are allowed, because they already require
  explicit confirmation or consent.

## Audit and Persistence
Every allow/deny decision and sanctuary toggle writes an entry to
`logs/audit.log`. Confirmation tokens and consent records are persisted in
`logs/confirm_store.json`, so confirmations survive server restarts. Expired
tokens are pruned automatically.

## Quick Start
Start the API server:
```
python3 interfaces/api/server.py
```

Grant data consent (for actions that declare data_sources):
```
./clients/jarvos.py consent grant --data-source calendar --action-name FOCUS_START --purpose "start focus" --scope focus --retention-seconds 3600 --from watch
```

Request a level 2 action (confirmation required):
```
./clients/jarvos.py focus start --level 2 --from headset --purpose "start focus" --scope focus --retention-seconds 3600
```

Confirm it from a separate channel:
```
./clients/jarvos.py confirm <TOKEN> --from watch --reason "ok"
```

## HTTP API
Request an action:
```
curl -sS -X POST http://127.0.0.1:7777/event \
  -H 'Content-Type: application/json' \
  -d '{"type":"ACTION_REQUESTED","payload":{"name":"FOCUS_START","privilege_level":2,"channel":"headset"}}'
```

Confirm an action:
```
curl -sS -X POST http://127.0.0.1:7777/event \
  -H 'Content-Type: application/json' \
  -d '{"type":"CONFIRMATION_GRANTED","payload":{"token":"<TOKEN>","reason":"ok","channel":"watch"}}'
```

Read audit and event state:
```
curl -sS http://127.0.0.1:7777/audit
curl -sS http://127.0.0.1:7777/events
curl -sS http://127.0.0.1:7777/state
```

## Operational Flows
The complete step-by-step flows (levels 1, 2, and 3) are documented with CLI
and HTTP examples in:
- `docs/FLOWS.md`

## Testing
Quick smoke tests are in:
- `docs/TESTING.md`

Unit and integration tests:
```
python3 -m unittest discover -s tests
```

## Project Layout
- `kernel/`: core kernel logic (bus, gate, policy, confirmation, channels,
  audit, state)
- `interfaces/`: host-facing interfaces (HTTP API server)
- `clients/`: local clients (CLI)
- `logs/`: user-owned logs and confirmation store
- `tests/`: unit and integration tests
- `docs/`: architecture, flows, MVP, and testing
- `protocols/`: event and protocol notes
- `digital_spirituality_extension/`: Chrome Extension MVP (tracking + risk + intervention)
- `VERSION`: project version marker

## Documentation Index
- `docs/MVP.md` — MVP scope and demonstration flow
- `docs/ARCHITECTURE.md` — system overview and core components
- `docs/FLOWS.md` — step-by-step operational flows and examples
- `docs/TESTING.md` — quick testing checklist and troubleshooting
