# Architecture Pass 7A · Application-level microkernel design

**Status · Proposed for architectural approval.** Keep JarvOS a local-first Python modular monolith. Introduce a small application composition kernel that binds statically approved services, coordinates their process-local lifecycle and makes dependency failures explicit. Keep canonical governance as the sole authority for protected operations. This proposal changes no deployed architecture. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md), [Governance verification](ARCHITECTURE_VERIFICATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Minimum kernel responsibilities

| Kernel responsibility | Ownership boundary |
| --- | --- |
| Validate a closed composition profile and its static manifest graph | Composition owns the reviewed allowlist and explicit factories. The kernel validates identity, versions, dependencies, configuration shape and lifecycle constraints before opening optional resources. |
| Build and bind typed ports | Match each dependency to one approved provider and exact contract version. Give each subsystem only its declared bindings. The kernel supplies no generic service locator, action dispatcher or ambient request identity. |
| Coordinate startup, readiness and shutdown | Start providers before their dependents, admit service calls only after readiness, and close admission before draining and stopping. Track process-local generation and subsystem health. |
| Contain availability failures | Disable affected bindings and required dependents, preserve independently verifiable paths, and report minimized health. Canonical owners control state transitions, audit and reconciliation. |

Consent, identity, lifecycle authorization, confirmation, effect claims, privacy and audit decisions remain in canonical governance and the existing guarded use cases and stores. Subsystems own their data, domain semantics and transactions. Interface code owns request decoding and response rendering. The proposal adds no network service, scheduling system, plugin loader, generic execution bus or cross-process transport.

This boundary preserves the charters' intent. The owner can disable optional modules without losing independent protective functions. Missing dependencies reduce availability, and uncertainty withholds protected results. Context and retention are still checked by the authority that governs the data. A kernel health status supplies no evidence of permission.

## Dependency direction and compatibility

The reviewed composition root assembles explicit factories and concrete adapters. The application kernel depends on pure subsystem contracts and standard Python interfaces. It imports no concrete business subsystem. Domain remains pure. Governance depends inward on domain and its own ports. Application use cases call canonical governance and consume typed adapters. Infrastructure implements inward-facing contracts. Interfaces keep calling existing use cases through explicit bindings. A subsystem can consume another subsystem's published service interface through injection and may not import its concrete storage, handler or bootstrap module.

| Existing JarvOS surface | Compatibility rule |
| --- | --- |
| Owner identity, governance, lifecycle and privacy | Preserve current authorization, transaction boundaries, lock order, audit, and operation matrix. The composition kernel's startup state is independent of the nine canonical lifecycle states. Subsystem startup, stop, failure and recovery issue no lifecycle command. |
| Dashboard and CLI entry points | Preserve fixed routes and verbs, native authentication, transport protections, response shapes, exit codes and refusal behavior. Keep the existing composition as the initial default. A later opt-in binding changes neither request semantics nor established authorization ordering. |
| Heartbeat, settings and scoped reads | Retain current verified ECHO, exact settings confirmation and claims, and receipt-bound data reads with storage guards. Never redirect a failed service through the legacy action registry. Start migration with one existing read-only slice. |
| Audit and protective paths | Independently retain owner audit, consent inspection and withdrawal, system revocation and currently eligible terminal deletion under their approved conditions. Optional projection, ontology or feature readiness is excluded from these paths' required dependencies. If the canonical prerequisite itself fails, preserve its existing fail-closed behavior. |
| Refused and synthetic paths | Preserve refusal for legacy event client/server, unsupported Airlock and dispatch, legacy wrappers, historical publication, production ontology and production event delivery. A synthetic composition profile stays isolated from production launchers. |

The existing `jarvos.governance.kernel` remains the governance implementation. The new application composition kernel would sit at the application boundary. Existing Python packaging, runtime stores, dependency direction and entry points remain the baseline for staged adoption. [Target architecture](target_architecture.md), [Production operation inventory and package verification](ARCHITECTURE_VERIFICATION.md), [Existing action registry](../../src/jarvos/application/registry.py)

## Governed access to event projections

Pass 6 provides a synthetic reference for canonical-source verification, idempotent outbox delivery, authenticated checkpoints, and privacy-aware replay. A consumer may receive only a typed projection port through a reviewed binding. It cannot receive a raw outbox, producer, replay control, command handler, claim service or connector through that port. Projection use cases check current principal, object/context, purpose, lifecycle, consent, retention and privacy frontier as applicable, verify completeness and freshness, and commit mandatory canonical audit before release. Each continuation repeats the check. The kernel neither caches authorizations nor treats service readiness, a checkpoint, an event or an older audit record as proof of permission. [Event contracts](EVENT_CONTRACTS.md), [Replay implementation](EVENT_REPLAY_IMPLEMENTATION.md), [Canonical event coordination](EVENT_COORDINATION_IMPLEMENTATION.md)

A projection failure withholds only dependent views. Existing canonical protective paths stay independently reachable. Lock ordering and rollback protection remain with the applicable approved source and projection protocols. The synthetic canonical event profile holds lifecycle writer, canonical SQLite, event SQLite and its witness in that order. The kernel adds no locks inside those transactions and performs no callbacks while holding its own graph-management lock. Actual event or ontology activation needs separate approval and closure of the existing continuity and privacy blockers. [Event coordination blockers](EVENT_COORDINATION_IMPLEMENTATION.md#production-activation-blockers-and-pass-7-readiness), [Ontology readiness](ONTOLOGY_READINESS_REPORT.md)

## Containment model

The initial boundary is in-process and assumes reviewed, trusted Python code. It limits capabilities through closed composition, narrow ports, dependency tests and explicit admission gates. A process-local exception or failed health check can isolate a subsystem and its required dependents. A stuck call may outlive a cooperative timeout. The kernel withdraws admission and records bounded uncertainty, while an existing verified shutdown or operator procedure handles the process. It never assumes forced cancellation, blindly retries an effect, or promotes a failure into a governance decision. Native isolation and third-party code execution are outside this design.

[Subsystem contracts](SUBSYSTEM_CONTRACTS.md), [Staged implementation](MICROKERNEL_IMPLEMENTATION_PLAN.md)
