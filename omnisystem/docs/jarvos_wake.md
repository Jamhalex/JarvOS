# JarvOS Wake Protocol

## Phases
- Phase 0: Read-only insights (no actions)
- Phase 1: Minimal low-stakes actions (export only)

## Allowed Now
- Query Data Core items (read-only)
- Export audit log
- Export Data Core manifest (items list)
- Generate DSAR template (file output)

## Disabled
- High-stakes actions
- Direct writes to Data Core

## Enable Actions
Set `JARVOS_MODE=ACTIONS_ENABLED` and provide explicit consent receipts.
