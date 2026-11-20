# Architecture Pass 7E · Event projection integration and containment verification

Pass 7E binds the existing synthetic canonical lifecycle history to a read-only microkernel contract. The implementation is ready for final Pass 7 architectural review as a synthetic reference. Production activation remains gated on the evidence below and a separate decision. [Microkernel design](MICROKERNEL_DESIGN.md), [Subsystem contracts](SUBSYSTEM_CONTRACTS.md), [Implementation plan](MICROKERNEL_IMPLEMENTATION_PLAN.md), [Pass 7C lifecycle](MICROKERNEL_LIFECYCLE_IMPLEMENTATION.md), [Pass 7D integration](MICROKERNEL_SERVICE_INTEGRATION.md)

## Integration and authority

The `lifecycle.history-read` v1.0 service has one method, `read_page`. A frozen request carries the owner session, receipt and bounded page window. The frozen result contains only visible count, previous and current lifecycle states, and continuation state. The result models now live with the application contract and are still available from the coordination module. The existing coordinator computes the result directly. [Projection contract](../../src/jarvos/application/lifecycle_history_read.py), [Canonical coordination](EVENT_COORDINATION_IMPLEMENTATION.md)

The closed test profile pins its required slot to one governed history provider at v1.0. Its reviewed metadata names the lifecycle transition-applied v1 source schema, history v1 projection and installation system scope. The provider delegates only to the Pass 6E read method for the fixture's fixed lifecycle producer, subscription, consumer and purpose. The coordinator binds the exact stream, installation, consumer, purpose and projection version into the receipt resource. Consumers receive no publication, replay preparation, raw event or checkpoint access, command handler, claim or executor port. Publication and replay preparation run only through explicitly invoked fixture setup. Startup and shutdown leave the event database, witness, canonical journal and lifecycle snapshot untouched. [Fixture composition](../../tests/helpers/microkernel_event_projection.py), [Coordination adapter](../../src/jarvos/infrastructure/storage/event_coordination.py)

Both the façade and provider check readiness and generation on every lease. The canonical coordinator continues to own current enrolled identity, lifecycle eligibility, the exact finite receipt, session and privacy frontier, replay freshness, source completeness and the mandatory audit. It retains the existing lock order from lifecycle writer through canonical SQLite, event SQLite and the witness. Each continuation performs the same checks, and no page escapes before canonical audit commits. [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Failure containment

| Scenario | Verified behavior |
| --- | --- |
| Consent withdrawal overlaps release | The fixture pauses a read after replay produces its internal page and attempts withdrawal concurrently. The first read holds the canonical lock through its audit commit. Withdrawal then commits, and continuation refuses without a second read audit. Receipt expiration during the same release interval discards the page and rolls back its pending audit. |
| Invalid lifecycle or mandatory audit failure | PAUSED and REVOKED withhold a previously readable page. An injected SQLite audit insert failure prevents release and leaves no committed read audit. |
| Old kernel handle or stale checkpoint | A handle from the closed kernel refuses even after replacement. A fresh handle also withholds an older authenticated checkpoint when the independent fixture witness has moved forward. |
| Event database or witness outage | The read fails closed and releases no page. A separate explicit fixture health check for the missing database withdraws provider and dependent admission. Read-time authorization failures do not themselves withdraw global readiness. |
| Disabled provider or failed projection | A disabled required provider prevents admission. During event-store and witness outages and with the provider disabled, canonical withdrawal and system revocation still commit. In REVOKED, owner audit, consent inspection, receipt withdrawal and eligible vault deletion remain available. Terminal privacy operations leave the lifecycle snapshot unchanged and create no execution claims. |

[Containment tests](../../tests/integration/test_microkernel_event_projection.py)

## Boundary and validation evidence

- The isolated Python 3.12 baseline reproduced **451 passing tests**, with zero failures or skips and 114 existing deprecation warnings.
- Added **12 cases**, comprising 11 projection integration cases and one dependency-direction regression. The integration suite exercised the existing coordinator and stores with synthetic records.
- The final isolated suite passed **463 tests**, with zero failures or skips and the same 114 existing deprecation warnings.
- The architecture checks verify the kernel's internal imports, the projection contract's inward dependencies and the absence of direct projection wiring in production interfaces. Existing governance and domain import checks continue to pass. [Package boundary tests](../../tests/unit/test_production_package_boundaries.py)
- The offline wheel built and installed successfully. It excluded the test-only composition. All seven installed console targets and both module launchers imported without loading the microkernel or history coordination. The packaged interfaces, compatibility modules, console metadata and assets matched Pass 7D.
- Both root charters were verified byte-for-byte. Production composition, routes and operational capabilities were preserved. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

## Limits and production activation blockers

The synthetic witness protects the observed replay generation while its state survives. Bounded full-lineage verification, the explicit fixture reconciliation procedure, and serial lock behavior are evidence for this fixture. The profile uses the existing coordinator's internal errors, including the SQLite open error on event-store loss. It defines no public refusal renderer or health endpoint. Kernel readiness describes local binding availability, and authorization and freshness are evaluated on each read.

| Blocker | Evidence required before production activation |
| --- | --- |
| Registration and privacy | Approve the source and permitted facts, exact receipt ceremony and operation surface. Qualify minimization, retention, suppression, and owner privacy rights for actual event data. |
| Installation continuity | Establish independently durable continuity across lifecycle, sessions, consent, audit, event storage and witness state. Qualify trusted time, key custody, power loss and recovery against stale or mixed restores, including simultaneous rollback of the stores and witness. |
| Lock coverage and availability | Qualify all relevant writers across processes on a named platform. Bound coordination latency, preserve protective operations under contention, and verify recovery when canonical audit is unavailable. |
| Delivery and reconciliation | Approve durable handoff and audit correlation, restricted recovery, policy evolution, bounded retention and reconciliation after ambiguous preparations. Validate duplicate, divergent and stale generations before exposing any route. |

Production ontology has independent activation gates for governance continuity, witnessed key custody, audit and recovery, retention and cleanup, and approved owner flows. [Event activation blockers](EVENT_COORDINATION_IMPLEMENTATION.md#production-activation-blockers-and-pass-7-readiness), [Ontology readiness](ONTOLOGY_READINESS_REPORT.md)

**Stop for final Pass 7 architectural approval.**
