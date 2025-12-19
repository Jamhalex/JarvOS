# JarvOS MVP

## What JarvOS Is (MVP Scope)
JarvOS is a governed action execution system that enforces who can request
an action, who must approve it, and when it is allowed to execute.

The MVP proves one core idea:
Sensitive actions require confirmation from a separate trusted channel before
execution.

This creates a real, enforceable multi-device security boundary.

## Core Capabilities (Implemented)
- Event-driven kernel
  - All behavior flows through an internal EventBus.
  - Events are auditable and replayable.
- Privilege-based actions
  - Level 1: execute immediately.
  - Level 2: requires confirmation.
  - Level 3: requires explicit consent + delay + confirmation.
- Multi-device confirmation model
  - Actions can be requested from one channel (e.g. headset, CLI).
  - Confirmation must come from an allowed, separate channel (e.g. watch).
  - Tokens are single-use and time-limited.
- Persistence
  - Confirmation tokens survive server restarts.
  - Stored safely in `logs/confirm_store.json`.
  - Expired tokens are automatically pruned.
- Sanctuary Mode
  - When enabled, actions are blocked or restricted by policy.
  - Prevents execution during protected states.
- Audit Trail
  - Every significant decision is logged.
  - Includes requests, confirmations, refusals, and execution.

## MVP Demonstration Flow
Request a privileged action from one device:
```
./clients/jarvos.py focus start --level 2 --from headset
```

Output:
```
CONFIRMATION_REQUIRED
token: <TOKEN>
```

Confirm the action from a different trusted device:
```
./clients/jarvos.py confirm <TOKEN> --from watch --reason "ok"
```

Output:
```
ACTION_EXECUTED
```
