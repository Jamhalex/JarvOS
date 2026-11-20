# Current System Architecture

> Historical event-kernel overview. The [technical baseline](ARCHITECTURE_BASELINE.md) and [operation inventory](OPERATION_INVENTORY.md) describe the current composition and refusals.

Omnisystem = JarvOS + Agent Smith + Data Core. Agent Smith is an agent (not just
an extension), and Data Core is the vault/registry.

## High-level overview
JarvOS is a local-first kernel with a single event bus. Interfaces and clients never execute actions directly; they publish events into the bus, and the kernel enforces policy, privilege escalation, sanctuary state, and audit logging before any action is allowed.

Typical flow:
1. A client (CLI or HTTP API) publishes `ACTION_REQUESTED`.
2. The ActionGate enforces sanctuary mode, channel permissions, and privilege escalation.
3. The PolicyEngine approves or refuses.
4. The bus emits an outcome event and the audit log is appended.

## Folder map
- `src/jarvos/governance/kernel/`: core kernel logic (bus, gate, policy, confirmation, channels, audit, state).
- `src/jarvos/interfaces/api/`: host-facing interfaces (HTTP API server).
- `src/jarvos/interfaces/cli/`: local clients (CLI).
- `logs/`: user-owned logs and confirmation store.
- `docs/`: architecture and other documentation.
- `docs/architecture/events.md`: event and protocol notes.

## Core components
- `src/jarvos/application/event_bus.py` (`EventBus`): in-process pub/sub. All events flow through this bus; handlers subscribe by event type.
- `src/jarvos/governance/kernel/gate.py` (`ActionGate`): central decision point. Enforces sanctuary mode, channel permissions, privilege escalation, and policy. Publishes outcome events and always writes an audit entry.
- `src/jarvos/governance/kernel/confirm.py` (`ConfirmationManager`): manages confirmation tokens, TTL, level-3 consent records, and enforced delay between consent and confirmation.
- `src/jarvos/governance/kernel/policy.py` (`PolicyEngine`): validates action declarations (e.g., privilege level) and returns allow/deny decisions with reasons.
- `src/jarvos/interfaces/api/event_server.py`: HTTP server that exposes the bus (`POST /event`) and state/audit read endpoints (`GET /state`, `GET /audit`, `GET /events`). Records recent events in memory.
- `src/jarvos/interfaces/cli/event_client.py`: CLI that posts `ACTION_REQUESTED` and `CONFIRMATION_GRANTED` events to the local API.

## EventBus model
The EventBus is a simple in-memory pub/sub mechanism. Publishers emit `{type, payload}` events, and subscribers react synchronously. The ActionGate subscribes to security-critical events (`ACTION_REQUESTED`, `SANCTUARY_TOGGLED`, `CONFIRMATION_GRANTED`, `CONSENT_DECLARED`) and publishes outcomes such as:
- `ACTION_EXECUTED`
- `ACTION_REFUSED`
- `CONFIRMATION_REQUIRED`
- `CONSENT_REQUIRED`
- `CONSENT_RECORDED`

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

## Action privilege levels (0-3)
Privilege levels describe required friction before execution:
- Level 0: low risk, executes immediately after policy check.
- Level 1: medium risk, executes immediately after policy check (same path as level 0 today).
- Level 2: confirmation required. ActionGate issues a token and waits for `CONFIRMATION_GRANTED`.
- Level 3: explicit consent required, enforced delay, and final confirmation. Consent must include a purpose and a statement containing "I consent".

## Sanctuary mode
Sanctuary mode is a global kernel state that blocks non-essential actions. While enabled:
- Safety-critical actions are allowed.
- Sanctuary toggles and status queries are allowed.
- High privilege actions (level 2+) are allowed, because they already require explicit confirmation/consent.

## Channel permissions (`can_request` / `can_confirm`)
Channels are defined in `src/jarvos/governance/kernel/channels.py` with two flags:
- `can_request`: whether the channel can request actions (required for privilege >= 2).
- `can_confirm`: whether the channel can confirm or consent.

For privilege >= 2, ActionGate rejects actions that omit a channel or come from a channel without the required permission.

## Audit logging
Every allow/deny decision and sanctuary toggle writes a line to `logs/audit.log` via `src/jarvos/governance/kernel/audit.py`. Audit entries include a UTC timestamp, event type, and payload. Confirmation tokens and consent records are persisted in `logs/confirm_store.json`.

## Glossary
- Action: a request that can affect user data, environment, or external systems.
- EventBus: the kernel's internal pub/sub channel for all events.
- Sanctuary mode: a protective state that blocks non-essential actions.
- Privilege level: required authorization level (0-3) for an action.
- Confirmation token: one-time token required to finalize a level-2 or level-3 action.
- Consent: explicit declaration (purpose + "I consent" statement) required for level-3 actions.
- High-stakes action: irreversible, privacy-sensitive, health-impacting, reputation-impacting, or financial actions.
- Scope: the bounded domain or data subset that consent applies to.
- Purpose: the declared intent behind a data access or action.
- Retention: how long data is kept; must be declared and bounded.
- Audit log: user-owned, local log of decisions, refusals, and policy outcomes.
