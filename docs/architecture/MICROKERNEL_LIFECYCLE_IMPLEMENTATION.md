# Architecture Pass 7C · Synthetic composition lifecycle

Pass 7C adds a process-local lifecycle over the approved static planner. The only services exercised are inert Python fixtures. Existing launchers and production composition still use their existing paths. [Microkernel design](MICROKERNEL_DESIGN.md), [Subsystem contracts](SUBSYSTEM_CONTRACTS.md), [Implementation plan](MICROKERNEL_IMPLEMENTATION_PLAN.md), [Pass 7B implementation](MICROKERNEL_CONTRACTS_IMPLEMENTATION.md)

## Initialization and readiness

- Construction validates the closed profile, configuration, dependency graph, and exact pins with the Pass 7B planner before any factory runs.
- Explicit startup walks the planner's provider-first order. Each factory receives immutable validated options and only its declared dependency slots. Factories construct hook records. Resource acquisition belongs to the start hook, whose cleanup hook is registered first.
- A module becomes ready after its start hook returns exactly the promised exports. The kernel checks service ID, exact version, declared interface, duplicate or extra exports, runtime-checkable protocol membership, and callability of public protocol methods. The start budget covers factory construction, initialization, and export validation.
- A failed or incompatible initializer loses admission and triggers cleanup for the failed branch. Required consumers become unavailable transitively. Optional consumers receive an explicit absence result at binding, and independently available services stay eligible through both startup and health failures.
- The composition has one process-local generation. Once it has started or closed, starting it again is refused. An explicit reconstruction validates the profile again and allocates a new generation.

[Lifecycle implementation](../../src/jarvos/application/microkernel/lifecycle.py)

## Service admission and containment

The synthetic composition root obtains a handle for a specific subsystem and exact contract. Subsystems receive only their injected slots. The caller acquires a typed port lease around each call. Lease entry checks readiness, generation, and admission under a condition lock, then increments the active count. Lease exit releases the count even when the call raises. Handle lookup and optional binding lookup are snapshots, and lease entry rechecks availability. A previously acquired handle refuses after withdrawal or shutdown.

An explicit health check runs one local probe within its declared budget. A false result, exception, or timeout withdraws the affected subsystem and its required dependents. Optional slots queried after withdrawal return provider unavailable. Previously admitted calls may finish, and the affected resources remain tracked for explicit shutdown. The kernel holds no graph lock across a factory, hook, or leased call. Diagnostics report subsystem IDs, availability states, and stable failure codes.

This lifecycle carries no permission evidence and invokes no canonical lifecycle commands. Canonical governance retains authority for identity, consent, confirmation, claims, privacy, audit, and protected operations. The independent protective fixture demonstrates graph containment without exercising a real protected operation. [Enforcement specification](ENFORCEMENT_SPECIFICATION.md), [Synthetic lifecycle tests](../../tests/unit/test_microkernel_lifecycle.py)

## Shutdown and cleanup guarantees

Shutdown first closes admission across the generation, then drains admitted leases and tracks any outstanding lifecycle callback. Cleanup follows the reverse plan when callbacks and leases are ready to drain. An active dependent, a pending hook, or an unconfirmed stop keeps its providers open. The kernel continues with eligible independent cleanup within the shutdown budget. Partial-start cleanup uses the same provider-protection rule.

Start, health, and stop hooks receive monotonic deadline tokens. Each explicitly requested hook runs on a tracked worker. The controller bounds its wait and keeps tracking a hook that runs past its deadline. A late initializer never publishes exports, and a late probe never restores admission. A late successful stop can confirm cleanup. A stop exception leaves cleanup uncertain. Shutdown reports pending and uncertain subsystem IDs separately and invokes each registered stop hook at most once. A later explicit shutdown can finish draining and stop newly eligible modules.

## Remaining limitations

The lifecycle assumes reviewed, cooperative Python code. A deadline cannot forcibly cancel a worker or a leased call. Pending work may hold resources beyond shutdown, and a failed stop can require external operator reconciliation before its providers can safely close. Factories are resource-free by contract and have no cleanup hook of their own. Stop hooks own cleanup and must return successfully only after cleanup is complete. Ordinary service admission remains closed during shutdown.

Runtime protocol checks validate service shape. Python annotations and request or result semantics still require review and tests. Port leases are an in-process convention. Trusted callers must keep the raw port inside the lease and reacquire admission at each call boundary. The implementation adds no public diagnostics endpoint, scheduling, automatic restarts, dynamic loading, external execution, or production event or ontology activation.

## Validation

- The pre-change baseline reproduced **410 passed**, with zero failures or skips and 114 existing deprecation warnings.
- The **21 new synthetic cases** cover deterministic startup and shutdown, partial initialization, factory and service mismatch, configuration refusal, required and optional failure, independent protective service availability, concurrent admission and shutdown, generation invalidation, health failure, cooperative deadlines, and idempotent and uncertain cleanup.
- The full Pass 7C suite passed **431 tests**, with zero failures or skips and the same 114 deprecation warnings.
- Tests ran in an isolated Python 3.12 copy. Existing integration fixtures used local loopback. Both root charters were verified byte-for-byte. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

**Stop for architectural approval before Pass 7D.**
