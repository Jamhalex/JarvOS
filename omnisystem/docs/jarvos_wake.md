# JarvOS Wake Protocol

## Phases
- Phase 0: Read-only insights (no actions)
- Phase 1: Minimal low-stakes actions (export only)

## Allowed Now
- Query DataCore items (read-only)
- Export audit log
- Export DataCore manifest (items list)
- Generate DSAR template (file output)

## Disabled
- High-stakes actions
- Direct writes to DataCore

## Enable Actions
Set `JARVOS_MODE=ACTIONS_ENABLED` and provide explicit consent receipts.
