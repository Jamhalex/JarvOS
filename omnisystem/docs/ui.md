# Omnisystem Control Room

## Run Server + UI
```
OMNISYSTEM_PORT=7788 python3 -m omnisystem.packages.data_core.api.http
```
Open: http://127.0.0.1:7788/

## Tabs
- JarvOS: read-only query and allowed exports (actions gated)
- Agent Smith: submit events, see negotiation decisions, DSAR cases
- Data Core: items list, search, and details
- Core: consents and audit log with deletions (if allowed)

## Safety Boundaries
- Local-only endpoints
- JarvOS defaults to READ_ONLY
- All actions go through Core gates and audit logging
