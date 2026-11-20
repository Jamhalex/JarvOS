# Architecture Pass 6E · Canonical event coordination

**Status · Ready for architectural review as a synthetic reference.** One lifecycle producer and one receipt-bound local history projection use the canonical lifecycle and audit stores in temporary fixtures. Production event wiring, production ontology and external execution remain disabled. [Event architecture](EVENT_ARCHITECTURE_DESIGN.md), [Event contracts](EVENT_CONTRACTS.md), [Implementation plan](EVENT_IMPLEMENTATION_PLAN.md), [Transactional delivery](EVENT_DELIVERY_IMPLEMENTATION.md), [Replay implementation](EVENT_REPLAY_IMPLEMENTATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Canonical source and publication

The existing canonical transition path first authorizes the exact owner request, persists the lifecycle snapshot and its pending audit intent, commits the canonical disposition, and clears the snapshot intent after its guarded transition record is durable. The synthetic publisher runs separately. It needs a current enrolled native owner who can read canonical audit. It uses the durable disposition and matching audit rows as the source for reconciliation. The existing transition and privacy paths have no event-store dependency. [Owner lifecycle application](../../src/jarvos/application/lifecycle.py), [Lifecycle persistence](../../src/jarvos/infrastructure/storage/lifecycle.py), [Canonical enforcement store](../../src/jarvos/infrastructure/storage/enforcement.py)

For every transition in the bounded lineage, the bridge checks the canonical authorization and committed audit rows, the matching masked event reference, the enrolled owner, supported lifecycle rules and policy revision, and the exact predecessor and result revisions. It also checks the processed snapshot index and state history from INIT through the current state. Pending snapshot intents, refused or interrupted attempts, missing records, gaps and contradictions confer no publication eligibility. The bridge publishes only the supported owner transition lineage.

The adapter writes one installation-scoped v1 `lifecycle.transition_applied` event for each eligible revision. It derives stable opaque event, request and source identities from canonical evidence. Its payload contains the previous state, new state and source revision. The encrypted envelope carries the canonical commit time. Raw request IDs, context values, receipt material and audit identifiers stay outside the event projection.

## Transaction and recovery boundaries

| Phase | Guarantee |
| --- | --- |
| Source qualification | Acquire the existing lifecycle writer lock, then canonical SQLite. Check snapshot and audit together while the existing authorities are serialized. Reconciliation performs no lifecycle write or new authorization decision for the original transition. |
| Outbox reconciliation | While retaining the source locks, open the isolated event SQLite transaction. Verify the existing outbox prefix against the canonical lineage. Append the missing suffix using the Stage 6C transaction-local publication path. Source copies, audit intents, request results and stream positions commit as a batch. |
| Interrupted publication | Canonical committed evidence remains available for the next explicit reconciliation. A failed batch leaves the prior outbox prefix. A lost response after commit is safe to retry because the existing canonical prefix is verified and left in place. No source transition is repeated. |
| History generation and release | Acquire lifecycle writer, canonical SQLite, event SQLite and then the synthetic replay witness. Verify the complete outbox against the canonical facts inside the replay transaction. Apply authenticated checkpoint, source continuity and generation checks. Hold canonical locks through release authorization and successful audit commit. |
| Protective operations | The canonical withdrawal and system revocation paths retain their existing locks and persistence. They continue during an event-store outage. They may serialize behind an in-flight coordination transaction. Once withdrawal or revocation commits, the affected history release refuses. |

The source and event databases commit independently. The durable canonical disposition supplies the verified retry source across that boundary. The event store's own audit intent authenticates its local copy and supplies no authority. Restart verification covers reopening both the publisher and replay adapters. A restored event database or authentic older projection checkpoint refuses when the independent test witness still holds the current generation. Reconciliation can verify an outbox prefix without validating a stale projection generation.

## Authorized history projection

The single history projection is available in OPERATIONAL to the currently enrolled native owner with an exact finite receipt bound to the synthetic projection resource, purpose and audit read scope. The adapter applies the existing canonical audit read rule and adds the fixture's receipt and phase restrictions. The receipt, session, canonical policy and lifecycle lineage bind the replay frontier. Each page rechecks the live session and receipt after the replay read and records a canonical audit read before release. An audit persistence failure releases no page. Consent withdrawal, session revocation or expiry, receipt expiry and a disallowed lifecycle state withhold previously published history.

The history view returns only previous and next lifecycle states, visible count and continuation state. Consumer methods can stage or read that projection. They expose no producer, command handler, claim or effect port. The existing canonical audit and owner privacy surfaces retain their approved lifecycle rights, including after system revocation.

[Coordination adapter](../../src/jarvos/infrastructure/storage/event_coordination.py), [Transactional publisher](../../src/jarvos/infrastructure/storage/event_sqlite.py), [Coordination tests](../../tests/unit/test_event_coordination.py)

## Production activation blockers and Pass 7 readiness

| Blocker | Production evidence still required |
| --- | --- |
| Registration and privacy | Approve an explicit source, allowed facts, receipt ceremony and projection surface. Qualify field minimization, retention, suppression and owner privacy rights for admitted event data. The fixture projects an operational-phase owner receipt and uses its deadline for the synthetic view. |
| Installation continuity | Establish independent durable continuity for lifecycle, consent, sessions, canonical audit and event storage together. The synthetic witness protects observed replay generations while the fixture retains it. Simultaneous rollback of the witness and stores, or a rollback that presents an old canonical consent/session state with the same lifecycle lineage, is outside the verified guarantee. Qualify key custody, trusted time, power-loss recovery and safe repair. |
| Lock coverage and availability | Verify all canonical writers and platform storage behavior across processes. Qualify bounded coordination latency, protective operations under contention and recovery when the canonical audit store is unavailable. The fixture verifies a bounded full lineage and uses explicit synchronous reconciliation. |
| Delivery and reconciliation | Approve production audit correlation and durable handoff, operational access to restricted reconciliation, policy evolution, bounded retention and recovery after ambiguous preparations. Qualify duplicate, divergent and stale generations before any route can release a result. |

Pass 7 can use the synthetic coordination pattern and its regression suite after architectural approval. Production event delivery and real-data use remain gated on the listed blockers and a separate activation decision. Production ontology retains its independent readiness gates. [Ontology readiness](ONTOLOGY_READINESS_REPORT.md)

## Validation

The unchanged isolated baseline reproduced **363 passed, 0 failed, 0 skipped**. The final isolated suite passed **381 tests, with zero failures or skips**. Both full runs reported 114 existing deprecation warnings. The focused coordination, replay, delivery, contract and package-boundary run passed **83 tests**, including 18 new coordination cases. Coverage includes duplicate canonical requests, event transaction interruption, canonical and release audit failures, missing or conflicting evidence, storage outage through protective operations, session and receipt changes, concurrent withdrawal and release, stale event database or checkpoint recovery, and zero command or execution calls.

Both root charters were preserved. Nothing was committed or pushed. **Stop for architectural approval before Pass 7.**
