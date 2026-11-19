# Omnisystem

Omnisystem = JarvOS + Agent Smith + Data Core. JarvOS is the interface/execution
layer, Agent Smith is the agent (collector/representative), and Data Core is the
vault/registry. JarvOS is inactive until Agent Smith + Data Core work is complete.

Omnisystem is a local-first, voice-first continuity operating system that protects
a user's health, attention, agency, and execution across devices. It is built
as a governed action execution system: clients request actions, the kernel
enforces policy and consent, and every decision is auditable.

## Python setup

Install the package in a virtual environment before running the CLI or API.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
python -m pytest
```

## What Omnisystem Is
Omnisystem is designed around one core idea: sensitive actions should require
confirmation from a separate, trusted channel before execution. This creates
an enforceable, multi-device security boundary.

If you are looking for the concrete MVP scope and demo flow, see:
- [docs/product/MVP.md](docs/product/MVP.md)

## Core Principles
- One brain, many terminals
- Consent / Scope / Purpose / Retention
- Sanctuary Mode
- Privilege and authorization levels
- Auditability (user-owned logs)

## Architecture at a Glance
The core is a local-first kernel with a single event bus. Interfaces and clients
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
- `src/jarvos/application/event_bus.py` (`EventBus`): in-process pub/sub for all events.
- `src/jarvos/governance/kernel/gate.py` (`ActionGate`): central decision point; enforces sanctuary
  mode, channel permissions, privilege escalation, and policy. Always audits.
- `src/jarvos/governance/kernel/policy.py` (`PolicyEngine`): validates action declarations and returns
  allow/deny decisions.
- `src/jarvos/governance/kernel/confirm.py` (`ConfirmationManager`): manages confirmation tokens, TTL,
  level-3 consent records, and enforced delay between consent and confirmation.
- `src/jarvos/governance/kernel/consent.py` (`ConsentRegistry`): stores data consent receipts and
  supports revocation.
- `src/jarvos/domain/actions/schema.py`: validates action payloads for required fields.
- `src/jarvos/interfaces/api/event_server.py`: HTTP server that exposes the bus (`POST /event`)
  and state/audit endpoints (`GET /state`, `GET /audit`, `GET /events`).
- `src/jarvos/interfaces/cli/event_client.py`: CLI client for requesting actions and confirmations.

## Privilege Levels
Privilege levels describe required friction before execution:
- Level 0: low risk, executes immediately after policy check.
- Level 1: medium risk, executes immediately after policy check.
- Level 2: confirmation required (token issued and must be confirmed).
- Level 3: explicit consent required, enforced delay, then confirmation.

## Channels and Separation of Duties
Channels define who can request actions and who can confirm or consent.
Channel permissions live in `src/jarvos/governance/kernel/channels.py` and include:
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
python3 -m jarvos.interfaces.api.event_server
```

## Branches & Releases
MVP freeze and lab branches are managed by convention:
- MVP: `git checkout release/mvp-openhouse`
- Start an experiment: `git checkout -b exp/<topic> lab/experiments`
- Return to lab: `git checkout lab/experiments`
- Return to main: `git checkout main`

Grant data consent (for actions that declare data_sources):
```
python3 -m jarvos.interfaces.cli.event_client consent grant --data-source calendar --action-name FOCUS_START --purpose "start focus" --scope focus --retention-seconds 3600 --from watch
```

Request a level 2 action (confirmation required):
```
python3 -m jarvos.interfaces.cli.event_client focus start --level 2 --from headset --purpose "start focus" --scope focus --retention-seconds 3600
```

Confirm it from a separate channel:
```
python3 -m jarvos.interfaces.cli.event_client confirm <TOKEN> --from watch --reason "ok"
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
- [docs/operations/FLOWS.md](docs/operations/FLOWS.md)

## Testing
Quick smoke tests are in:
- [docs/operations/TESTING.md](docs/operations/TESTING.md)

Unit and integration tests:
```
python3 -m pytest tests
```

## Project Layout
- `src/jarvos/domain/` holds pure action and consent models.
- `src/jarvos/application/` orchestrates runtime use cases.
- `src/jarvos/governance/` owns policy and lifecycle decisions.
- `src/jarvos/infrastructure/` contains storage, ingestion and connectors.
- `src/jarvos/interfaces/` provides Python API and CLI entry points.
- `apps/` contains the desktop hosts and browser extension.
- `tests/` contains the unit and integration suites and their fixtures.
- `examples/` holds the legacy Flask UI and SQLite Data Core prototype.
- `docs/` holds architecture, policy, product and operations documentation.

## Documentation Index
- [Directory map and cleanup plan](docs/DIRECTORY_MAP.md)
- [Target architecture](docs/architecture/target_architecture.md)
- [Repository migration and complete directory tree](docs/architecture/REPOSITORY_MIGRATION.md)
- [docs/product/MVP.md](docs/product/MVP.md) — MVP scope and demonstration flow
- [docs/architecture/current_system.md](docs/architecture/current_system.md) — system overview and core components
- [docs/operations/FLOWS.md](docs/operations/FLOWS.md) — step-by-step operational flows and examples
- [docs/operations/TESTING.md](docs/operations/TESTING.md) — quick testing checklist and troubleshooting
