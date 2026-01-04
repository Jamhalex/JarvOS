# Naming Standards

This document defines canonical product/component names and how they should appear in text, code, and payloads.

## Canonical Names

| Canonical Name | Permitted Aliases (compat) | Deprecate |
| --- | --- | --- |
| OmniSystem | `omnisystem` (package/path), `OMNISYSTEM_*` (env vars) | Omnisystem, Omni System |
| JarvOS | `jarvos` (package/module), `jarvos` (CLI), `JARVOS_*` (env vars) | Jarvos, Jarvis |
| DataCore | `data_core` (package/module/path), `DATA_CORE_*` (env vars) | Data Core, Datacore |
| AgentSmith | `agent_smith` (package/module/path), `AGENT_SMITH_*` (env vars) | Agent Smith, Agentsmith |

## Style Rules
- Brands and component names: PascalCase (`OmniSystem`, `JarvOS`, `DataCore`, `AgentSmith`) in docs, UI labels, and logs.
- Python packages/modules: `snake_case` (`omnisystem`, `agent_smith`, `data_core`, `jarvos`).
- CLI commands: lower-case (`jarvos`, `agent_smith`).
- JSON payloads: `system` must be `OmniSystem`; `component` must be one of `JarvOS`, `DataCore`, `AgentSmith`.
- Compatibility fields: `source`, `created_by`, and `caller` remain lower `snake_case` for legacy consumers.

## Deprecation Policy
- Deprecated aliases remain accepted in input for backward compatibility.
- New outputs must use canonical names in `system` and `component`.
- When a deprecated alias is surfaced to users, add a "DEPRECATED" note in docstrings or docs.
