# Architecture Pass 6C · Synthetic transactional event delivery

**Status · Ready for architectural review.** The SQLite adapter runs on an explicitly supplied temporary database, synthetic key, and exact stream and subscription bindings. The only projection counts admitted occurrences per subscription. Delivery is invoked directly by the caller. Production event wiring, ontology and external execution remain disabled. [Architecture](EVENT_ARCHITECTURE_DESIGN.md), [Contracts](EVENT_CONTRACTS.md), [Implementation plan](EVENT_IMPLEMENTATION_PLAN.md), [Pure event contracts](EVENT_DOMAIN_IMPLEMENTATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Schema and protection

SQLite `user_version` is 1. Explicit creation uses an exclusive owner-only file. Reopening requires the expected schema version and a key that authenticates the dataset verifier. Each transaction checks the opened database identity against the bound verifier.

| Table | Content and key |
| --- | --- |
| `metadata` | Dataset identity and encrypted key verifier. |
| `streams` | Keyed stream identity and authenticated allocated tail. |
| `source_mutations` | Encrypted synthetic source occurrence. Unique event identity in the partition and unique producer-scoped source commit and ordinal. |
| `audit_intents` | Minimal encrypted source-committed marker bound to the corresponding source and outbox occurrence. |
| `outbox` | Encrypted typed envelope. Unique event identity and unique sequence within its stream. |
| `requests` | Stream-scoped idempotency key, committed event pointer and authenticated fingerprint of the normalized request. |
| `progress` | Encrypted projection count and checkpoint together, keyed by exact subscription. |
| `delivery_failures` | Encrypted bounded attempt count and fixed reason code for the affected subscription. |

The adapter uses the existing AES-GCM implementation and derives distinct encryption and HMAC index keys from the injected synthetic key. Authenticated record bindings include the database identity, storage version, fixture key generation, table and exact row binding. The envelope carries the admitted schemas and scoped routing references inside ciphertext. Keyed indexes avoid storing raw context, request and event identifiers in lookup columns. SQLite still reveals structural information such as row counts, positions, lengths and access patterns. The adapter assumes a trusted temporary directory and trusted in-process composition.

## Transactions and delivery

- Publication checks the bound producer, installation, namespace, context, stream and schema before storage. A synthetic envelope draft uses position 1 to normalize its request fingerprint. The adapter assigns the actual position within `BEGIN IMMEDIATE`, with foreign keys enabled and full SQLite synchronization. The source mutation, required audit intent, outbox, stream tail and idempotency outcome commit together. A rolled-back allocation leaves no sequence gap. An exact request retry returns the originally persisted event. Conflicting request, source or event identities refuse without advancing the tail.
- The reader reauthenticates the source, audit intent and envelope together and verifies the exact position and stream. Reads bind to the current subscription checkpoint, with a maximum of 128 records per call. The consumer may retry a read after interruption. Its next commit verifies the current checkpoint, event identity and contiguous successor under the SQLite writer transaction. Checkpoint and projection count persist in one encrypted row. Repeating the current committed delivery has no additional effect. An older position after progress has advanced is rejected.
- The synchronous `deliver_next` helper attempts one committed position and uses the same transactional progress storage. Concurrent calls serialize under the SQLite writer lock. Each subscription has independent progress, including subscriptions to the same stream. Consumer methods offer only bounded reads, projection and checkpoint updates. The count reducer receives only the typed fact and prior count. It has no command, authority, connector or effect port.
- This fixture treats its statically admitted stream as its source of eligible synthetic facts. It uses the existing read, checkpoint and projection commit contracts. Its publication entry point wraps the entire synthetic source transaction. It exposes no separate record-only call that could persist an event without its source and audit intent.

## Recovery

Successful source and projection commits survive reopening the database with the same configuration and key. A missing position, failed row authentication or missing audit intent withholds progress. The synchronous delivery path records up to three attempts across restarts and then quarantines that subscription. It persists no copied payload or exception text in quarantine. While a failure is pending, the affected projection is withheld, and a verified successful retry before exhaustion clears the failure. Quarantine never advances the checkpoint and has no public clearing interface. Unrelated subscriptions can continue. SQLite lock acquisition has a bounded timeout. A failed SQLite transaction surfaces to the caller and does not acknowledge progress.

The store has one synthetic key generation and no independent rollback witness. A complete stale copy of the same database can pass its internal checks. This pass establishes neither production backup continuity nor current consent, retention or lifecycle enforcement. Bounded replay and privacy invalidation belong to Pass 6D. Canonical audit delivery, source authority and production coordination require separate review. The audit intent in this fixture remains local to the synthetic transaction.

## Validation

The unchanged isolated baseline reproduced **325 passed, 0 failed, 0 skipped**. The final isolated suite passed **339 tests, with zero failures or skips**. Both full runs reported 114 existing deprecation warnings. The focused event and package-boundary run passed **41 tests**, including 14 new adapter cases. Coverage includes failures at the audit and request writes, interrupted projection progress, concurrent publication and delivery, durable identity conflicts, duplicate delivery, sequence gaps, encrypted payload corruption and substitution, missing audit, restart recovery and unauthorized context access.

[Adapter](../../src/jarvos/infrastructure/storage/event_sqlite.py), [Regression tests](../../tests/unit/test_event_sqlite.py)

Both root charters were preserved. Nothing was committed or pushed. **Stop for architectural approval before Pass 6D.**
