# Architecture Pass 6B · Pure event contracts

**Status · Ready for architectural review.** Stage 6B implements internal value objects, schema admission, a synthetic codec and adapter protocols. The legacy callback bus, existing canonical authority and shipped interfaces retain their current behavior. No event delivery is registered. [Architecture](EVENT_ARCHITECTURE_DESIGN.md), [Event contracts](EVENT_CONTRACTS.md), [Implementation plan](EVENT_IMPLEMENTATION_PLAN.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Contracts and ownership

| Module | Implemented responsibility |
| --- | --- |
| Domain facts | Immutable `TransitionApplied` and `SuppressionRecorded` facts. The lifecycle fact has typed previous and current states and a positive source revision. The privacy fact has an opaque version identifier and a positive frontier revision. Canonical transition legality and deletion eligibility remain with the source subsystem. |
| Application contracts | Immutable envelopes, stream and partition bindings, scoped references and source keys. System streams use the installation-specific system partition with no user context. Context and historical partitions require a context identifier. |
| Application registry | A closed, immutable registry keyed by envelope version, event type and payload schema version. V1 admits `lifecycle.transition_applied` from lifecycle in the system partition and `privacy.suppression_recorded` from privacy in a context partition. Exact stream comparison uses an independent binding supplied by the caller. |
| Synthetic codec | Deterministic UTF-8-compatible JSON bytes with ordered keys, fixed UTC timestamp precision and canonical opaque identifier spelling. The reader normalizes structural whitespace and object order. It refuses missing, extra and duplicate fields, malformed data, unsupported version combinations and incompatible payloads. Input is bounded to 8 KiB. |
| Application ports | A publication port, bounded committed reader, checkpoint reader, projection reducer and projection commit port. Checkpoints bind consumer, projection version, purpose, exact stream and event position. A withheld delivery carries only internal checkpoint data. An applied delivery must match the admitted event and checkpoint identity. The reducer receives a typed fact and projection state. |

[Domain facts](../../src/jarvos/domain/events/facts.py), [Application contracts](../../src/jarvos/application/events/contracts.py), [Registry](../../src/jarvos/application/events/registry.py), [Codec](../../src/jarvos/application/events/synthetic_codec.py), [Ports](../../src/jarvos/application/events/ports.py)

## Invariants

- Event IDs and source commit references are opaque UUIDs. Sequence, revision and schema integers reject booleans and coercion. Recorded time is required in UTC. Occurrence time is optional. Stream sequence supplies ordering.
- Correlation, causation, visibility and retention references must share the exact installation, namespace and context of the event. Self-causation and historical delivery refuse. The privacy payload's version identifier is context-local. Its existence, ownership, provenance and current visibility are for the future authoritative reader to verify.
- Equality identifies a duplicate admitted record. Reuse of an event ID in the same partition, producer-scoped source commit and ordinal, or stream position with different content is a conflict. This pure comparison supplies no durable uniqueness guarantee.
- The codec accepts only the closed event shapes. Command arguments, authorization results, execution dispositions, opaque dictionaries, arbitrary text fields and credential fields have no event payload representation. Existing ingress commands stay with the application. Decisions and claim outcomes stay with canonical governance and audit. An event reference grants no access, and the contract provides no permission or execution methods.
- Domain facts depend on the standard library. Application contracts use domain types and standard library protocols. Infrastructure, interfaces and production composition are outside their dependency closure. Consumer ports support projection work and carry no command, claim, actuator or connector operations.

## Validation

The unchanged isolated baseline reproduced **300 passed, 0 failed, 0 skipped**. The final isolated suite passed **325 tests, with zero failures or skips**. Both full runs reported 114 existing deprecation warnings. The focused contract and package-boundary run passed **27 tests**, including 25 new synthetic cases. Coverage includes schema compatibility, credential field rejection, deterministic normalization, identity conflict, context and stream isolation, reference validation, immutability, withheld delivery and consumer interfaces. Both full-suite runs use isolated localhost fixtures and synthetic data. [Regression tests](../../tests/unit/test_event_contracts.py)

## Remaining work

The codec is a plaintext synthetic format. It provides structural validation and deterministic bytes. Production source authentication, encryption and storage are adapter responsibilities. The composition-supplied stream binding is a prerequisite for admission and cannot establish canonical authority or prove the source was committed. Stage 6C must enforce transactional source, audit and outbox persistence, durable uniqueness, contiguous checkpoints and atomic projection commits. Bounded replay, privacy enforcement and stale-restore recovery remain later work. No live publisher, subscriber, database, worker or broker was added. Production ontology and external execution remain disabled.

Both root charters were preserved. Nothing was committed or pushed. **Stop for architectural approval before Pass 6C.**
