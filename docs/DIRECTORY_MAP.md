# Directory Map and Cleanup Plan

This document is the authority for what the repository directories own. The first cleanup pass consolidates documentation. Runtime code remains in its current location until the target boundaries and import migration are agreed and implemented deliberately.

## Current directory ownership

| Path | Current responsibility | Direction |
| --- | --- | --- |
| `Constitution.md`, `Manifesto.md` | Project principles and philosophical foundation | Keep at root as project charters. |
| `docs/architecture/` | Current architecture, state-machine contract and temporal design | Canonical architecture documentation. |
| `docs/product/` | MVP definition | Canonical product scope. |
| `docs/operations/` | Runtime flows, testing checklist and wake protocol | Canonical run and operations guidance. Reconcile after choosing a runtime. |
| `docs/policy/` | Policy, consent-adjacent workflows, DSAR and vault notes | Canonical governance and data-policy docs. |
| `docs/development/` | Branching, release freeze, UI notes and development notes | Canonical contributor and release guidance. |
| `docs/history/` | Historical migration notes | Archive only. |
| `omnisystem/packages/core/` | Event kernel, policy, consent, audit, Airlock, Data Core access and connectors | Split by architectural ownership during later code migration. |
| `omnisystem/packages/jarvos/` | Heartbeat CLI and runtime, filesystem actions, query path, registry and models | Separate orchestration from domain and infrastructure. |
| `omnisystem/packages/data_core/` | Encrypted record and blob storage, ingestion, API and older SQLite prototype | Storage and ingestion infrastructure. Distinguish production and demo paths. |
| `omnisystem/packages/agent_smith/` | Browser extension and negotiation and DSAR helpers | Agent and connector boundary. Request governed actions through JarvOS. |
| `omnisystem/packages/ui/` | Flask MVP dashboard and mock client | Demo UI, distinct from the shared desktop UI. |
| `omnisystem/tests/` | Main unit and integration tests and fixtures | Consolidate under root `tests/`, preserving test levels and fixtures. |
| `omnisystem/packages/core/tests/` | Two older event-kernel unit test modules | Merge into the root test suite. |
| `desktop/` | React UI and Electron, Tauri and daemon hosts | User interface and platform adapters. |
| `tools/` | Importers, desktop helpers and mobile scripts | Clarify ownership and move subsystem-specific tools under their owners during code migration. |
| `omnisystem/tools/` | Flow tooling | Keep product functionality with the runtime. Move development tooling to scripts. |
| `scripts/` | Git and development helpers | Cross-project scripts. |
| `sandbox/` | Minimal development fixtures | Keep non-sensitive examples only. |
| `jarvos_omnisystem.egg-info/` | Generated setuptools metadata | Remove from source distribution and regenerate during build. |

## Proposed target layout

See [Target architecture](architecture/target_architecture.md) for the directory tree and boundaries. Ontology remains a design gap. Memory, profile, twin and Data Core require a defined schema and semantics before they can form a personal ontology.

## Migration mapping

| Existing source | Target owner |
| --- | --- |
| `omnisystem/packages/core/kernel/{intent,memory,identity,policy,resonance,schema}.py` | `src/jarvos/domain/` or `governance/` after separating pure models from enforcement. |
| `omnisystem/packages/core/kernel/{gate,action_gate,policy_gate,confirm,consent,audit,state_machine}.py` | `src/jarvos/governance/`, preserving one authorization path and one lifecycle. |
| `omnisystem/packages/core/airlock/` | `src/jarvos/application/` for plan lifecycle, governance for checks and connectors for side effects. |
| `omnisystem/packages/core/data_access/`, `omnisystem/packages/data_core/` | `src/jarvos/infrastructure/storage/` and `infrastructure/ingestion/`. |
| `omnisystem/packages/core/connectors/` | `src/jarvos/infrastructure/connectors/`. |
| `omnisystem/packages/jarvos/{heartbeat*.py,engine.py,registry.py}` | `src/jarvos/application/` and `src/jarvos/interfaces/cli/`. |
| `omnisystem/packages/jarvos/memory/`, `twin/`, profile and session modules | Ontology and domain workbench. Map concepts and responsibilities before moving files. |
| `omnisystem/packages/agent_smith/` | `apps/browser/` plus a connector-side protocol adapter. |
| `desktop/` | `apps/desktop/`. |
| `omnisystem/packages/ui/omnisystem_mvp/` | `examples/legacy_ui/`, or remove after confirming it is no longer needed. |
| `omnisystem/tests/`, `omnisystem/packages/core/tests/` | Root `tests/`, preserving unit and integration separation and fixtures. |
| `tools/importers/`, `tools/desktop/`, `tools/mobile/` | The owning app or package, or `scripts/`, based on use. |

## Cleanup rules

1. Keep one canonical documentation root at `docs/`.
2. Give every code directory one named owner and one dependency direction.
3. Domain modules must be independent of HTTP servers, desktop code, storage implementations and external connectors.
4. Interfaces call application use cases. Governance owns policy checks and infrastructure owns external side effects.
5. All consequential actions pass through the same governance boundary before a connector can execute them.
6. Keep fixtures and generated artifacts outside production packages.
7. Migrate Python modules, imports, entry points and tests in the same change.
