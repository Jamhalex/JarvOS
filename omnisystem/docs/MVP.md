# Omnisystem MVP

## What Omnisystem Is (MVP Scope)
Omnisystem is a governed action execution system that enforces who can request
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
./omnisystem/packages/core/clients/jarvos.py focus start --level 2 --from headset
```

Output:
```
CONFIRMATION_REQUIRED
token: <TOKEN>
```

Confirm the action from a different trusted device:
```
./omnisystem/packages/core/clients/jarvos.py confirm <TOKEN> --from watch --reason "ok"
```

Output:
```
ACTION_EXECUTED
```

## Agent Smith (Browser Agent MVP)
Location:
`omnisystem/packages/agent_smith/`

What it does:
- Tracks time by domain in `chrome.storage.local`.
- Detects attention patterns (ad-like DOM signals) on attention economy domains.
- Shows a banner + overlay intervention when risk is detected.
- Exposes a popup dashboard with time, risk level, and reflection prompt.

Quick test:
1. Load Agent Smith via `chrome://extensions` → Developer Mode → Load unpacked.
2. Select `omnisystem/packages/agent_smith/`.
3. Visit `https://www.youtube.com` and wait 5 seconds for the scan.
4. Open the Agent Smith popup to verify time + alerts + risk level.
