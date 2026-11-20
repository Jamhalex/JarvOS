# Architecture Pass 7A · Subsystem contracts

**Status · Proposed contract v1.** These are application composition contracts for reviewed Python modules. Canonical operation IDs and phases remain defined by governance. [Microkernel design](MICROKERNEL_DESIGN.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Static manifests and profiles

A manifest is an immutable typed value compiled into a reviewed composition profile. Module factories are explicitly imported and assigned in that profile. Configuration may select an approved profile or disable an approved optional subsystem, subject to dependency validation. It cannot name a module, callable, entry point, subprocess or import path. Importing declarations performs no setup, storage changes, scheduling or registration by side effect.

| Manifest field | Contract |
| --- | --- |
| `manifest_version`, `subsystem_id`, `implementation_version` | Exact supported manifest schema, stable namespaced ID and immutable implementation version. Duplicate or unknown IDs, versions or fields refuse. |
| `provides` | Typed service IDs and exact contract versions implemented by this module. One provider per service ID in a profile, even when that provider offers several reviewed versions. |
| `requires` | Named injection slots with service IDs, reviewed provider identity, explicit accepted versions and a required or optional classification. Missing or incompatible required slots make the dependent unavailable. Optional absence is an explicit typed result. |
| `capabilities` | Review metadata that names the typed service and supported operation/phase, scope category, declared impact floor, event schema or projection type if applicable, plus data and privacy obligations. Cross-check these declarations with approved operation mappings and provider bindings. |
| `configuration_schema`, `startup_class` | Exact local options schema and core or optional availability class for this profile. Existing prerequisites and owner rights define which paths may be depended on. Manifest data carries no keys, receipts, challenges or user records. |

The profile pins one concrete version per slot, one provider and a versioned factory. Resolve edges before calling factories. Reject cycles over all present bindings, including optional bindings that resolve. A module removed because of unavailable required dependencies causes transitive unavailability. Never choose an alternative provider by name, import order or highest available version. Keep the validated profile frozen for the process generation. A reviewed synthetic example is an optional local label viewer requiring a `demo.labels` v1.0 reader, bound to one fixture factory with no protected canonical operation and no event or executor port.

## Service interface evolution

Use standard-library Python `Protocol`, frozen request/result records, and the existing domain types. A service contract identifies its semantic major and minor version separately from manifest and implementation versions. Resolve only explicitly tested version pairs. A backward-compatible minor can add optional behavior with the same authorization and privacy envelope. A breaking shape, distinct failure or authorization semantics, or changed meaning requires a new major and architectural review. An explicit adapter can bridge two reviewed versions while preserving scope and denials. Unknown versions and ambiguous or partial negotiation refuse.

Protected service calls carry the typed request and request-scoped authentication/evidence through the existing governed boundary. Installation, principal, context, resource, lifecycle revision, consent and privacy bindings come from verified canonical inputs and the exact operation. A manifest, service handle, readiness check or declared privilege floor cannot confer authority or lower the canonical policy. Verify current authority at protected use and at the existing commit or release boundary. Stable failure variants distinguish unavailable service, incompatible contract and denied operation internally. Only the existing approved public surface renders a refusal, with current redaction. There is no generic `invoke(name, dict)` API for protected operations.

## Lifecycle and health

| State | Subsystem and consumer contract |
| --- | --- |
| Declared | Validate manifests, contracts and the dependency graph before managing resources. Construct typed port bindings using explicit reviewed factories. |
| Starting | Initialize in topological order with a stable subsystem-ID tie-break. Start only after required providers are ready. Initialization may acquire approved local resources for the profile. It cannot grant consent, change canonical lifecycle, run queued effects or replay by default. |
| Ready | Publish the exact bound service generation for admission. Handles become invalid when that binding leaves readiness. Revalidate at service entry, with canonical checks still required for all protected phases. |
| Unavailable | On validation, startup or health failure, withdraw affected bindings and propagate to required dependents. Optional consumers get their declared absence result. Independent approved services, especially protective operations, retain separate admissibility. |
| Stopping, stopped | Reject new calls first. Drain already admitted calls within the existing transaction and outcome rules. Stop initialized modules in reverse topological order. Attempt independent cleanup after failures. Stop is idempotent for each initialization generation. |

A start hook that fails partway releases resources it acquired or reports a bounded cleanup obligation. The kernel unwinds initialized dependent modules before providers when aborting startup. A stop or drain deadline closes admission and records uncertainty. A live operation may still hold its resources until its original owner reconciles it. Start, health and stop have declared deadlines and cooperative cancellation. Timeout supplies no guarantee that Python code stopped. No autonomous restart, command retry or shutdown-time replay is introduced. A reviewed replacement uses explicit reconstruction of the process profile and revalidates bindings and prerequisites.

Health reports describe availability only. Use bounded local checks without side effects, external probes, secrets, context identifiers or content. Keep public liveness static. Minimized restricted diagnostics may include reviewed subsystem IDs and stable reason codes through existing authorized views. Detailed diagnostics create no new endpoint. Health remains separate from canonical lifecycle state and does not expose queue lengths or hidden projection activity.

## Capability and event port invariants

- Registration establishes a dependency only. Presentation, execution, data release and privacy actions use the existing authoritative operation matrix. Unknown or disabled capabilities refuse with no alternate dispatch path.
- A projection binding declares the exact producer-owned source schema, target projection version, consumer, purpose and allowed partition class. Resolve the actual installation and context from canonical evidence. Do not use installation-wide event identifiers as context-local keys.
- Subsystems receive authorized typed pages that are filtered before counts, ordering and cursors. Current lifecycle, consent, retention, suppression, dependency invalidation and audit rules govern continuation. Withhold on unknown freshness, missing schema or incomplete provenance.
- Projection readers have no event publication, raw checkpoint, command or executor access. Replay uses the dedicated synthetic projection-only path and stays inside its fixed watermarks. Historical or synthetic records cannot issue grants, restore authority or trigger effects. [Event contracts](EVENT_CONTRACTS.md), [Canonical event coordination](EVENT_COORDINATION_IMPLEMENTATION.md)
