# Omnisystem Migration Log (2025-12-19)

## Summary
Repo reorganized to match Omnisystem pillars without changing runtime logic.

## Moves
- `digital_spirituality_extension/` -> `omnisystem/packages/agent_smith/`
- `omnisystem_core_v0/` -> `omnisystem/packages/data_core/omnisystem_core_v0/`
- `kernel/` -> `omnisystem/packages/core/kernel/`
- `interfaces/` -> `omnisystem/packages/core/interfaces/`
- `clients/` -> `omnisystem/packages/core/clients/`
- `protocols/` -> `omnisystem/packages/core/protocols/`
- `tests/` -> `omnisystem/packages/core/tests/`
- `run_kernel_test.py` -> `omnisystem/packages/core/run_kernel_test.py`
- `omnisystem_mvp/` -> `omnisystem/packages/ui/omnisystem_mvp/`
- `docs/` -> `omnisystem/docs/`

## Renames
- Terminology in docs updated: extension -> agent_smith, vault -> data_core.

## Path updates
- Python imports updated from `kernel.*` to `omnisystem.packages.core.kernel.*`.
- CLI and server references updated to `omnisystem/packages/core/...` paths.

## Placeholders
- `omnisystem/packages/jarvos/README.md` (JarvOS inactive placeholder)
- `omnisystem/packages/ui/README.md` (UI placeholder)

## TODO
- Agent Smith runtime payloads still use `source: "extension"` for compatibility; decide when to align event source names with `agent_smith`.

## Moved to agent_smith
- None in this pass (extension artifacts already under `omnisystem/packages/agent_smith/`).

## Moved to data_core
- None in this pass (vault/storage already under `omnisystem/packages/data_core/`).

## Moved to core
- None in this pass (policy/consent/audit already under `omnisystem/packages/core/`).

## Parked in jarvos/legacy
- `omnisystem/packages/ui/omnisystem_mvp/jarvos_reasoner.py` -> `omnisystem/packages/jarvos/legacy/jarvos_reasoner.py`

## Left untouched (with reason)
- `omnisystem/packages/ui/omnisystem_mvp/jarvos_mock.py` (still referenced by the UI MVP).
