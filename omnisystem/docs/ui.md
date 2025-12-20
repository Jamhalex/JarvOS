# Omnisystem Control Room

## Run Server + UI
```
python3 -m omnisystem.tools.init_security
OMNISYSTEM_PORT=7788 python3 -m omnisystem.packages.data_core.api.http
```
Open: https://127.0.0.1:7788/

## Tabs
- JarvOS: read-only query and allowed exports (actions gated)
- Agent Smith: submit events, see negotiation decisions, DSAR cases
- Data Core: items list, search, and details
- Core: consents and audit log with deletions (if allowed)

## Safety Boundaries
- Local-only endpoints
- TLS required (self-signed certs under runtime/keys)
- JarvOS defaults to READ_ONLY
- All actions go through Core gates and audit logging
