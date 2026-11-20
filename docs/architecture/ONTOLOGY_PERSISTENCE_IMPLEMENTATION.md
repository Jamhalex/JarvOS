# Architecture Pass 5D · Transactional ontology persistence

**Scope · Stage 3 isolated SQLite prototype.** The adapter is exercised only with synthetic test composition and private temporary paths. No production route, governance registration, runtime default path, or authority change was added. Stage 4 remains gated on architectural approval. [Design](ONTOLOGY_DESIGN.md), [Schema](ONTOLOGY_SCHEMA.md), [Implementation plan](ONTOLOGY_IMPLEMENTATION_PLAN.md), [Domain implementation](ONTOLOGY_DOMAIN_IMPLEMENTATION.md), [Application implementation](ONTOLOGY_APPLICATION_IMPLEMENTATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Relational schema

SQLite schema version 1 is defined in `src/jarvos/infrastructure/storage/ontology_schema.py`. Creation is explicit and exclusive. The adapter refuses unknown versions or mount types. It does not upgrade, discover or initialize an existing runtime.

| Tables | Contract |
| --- | --- |
| `metadata`, `partitions`, `entities` | Bind a random dataset ID and mount type to an authenticated key verifier. Partitions hold authenticated revision, privacy frontier and a manifest of encrypted history and tombstone membership. Entity references remain context-local. |
| `records`, `links`, `dispositions` | Keep exact immutable claim and evidence versions at partition-local recorded positions. Foreign keys bind scoped support, challenge and derivation links to exact versions. Corrections share a recording position with their explicit supersession. Retractions have no replacement. Loading validates index contents against the decrypted domain objects and reconstructs a validated history. |
| `tombstones` | Store a keyed target match, monotonic frontier and encrypted minimum intent containing disposition, time and correlation. The tombstone contains no prior claim or evidence payload. |
| `requests`, `audit_intents`, `outbox` | Persist scoped idempotency, mandatory minimized audit intent and one ordered event per successful mutation. Requests and events reference the audit correlation. Reads append their audit intent before returning a protected result or issuing a continuation. |
| `checkpoints`, `cursors` | Store scoped, ordered, idempotent event progress and private continuations. Checkpoint replay can change visible to withheld. It cannot reverse withholding, modify governance or write an outbox entry. Continuations are bounded to 128 per partition and store their position and binding in encrypted form. |

## Encryption and isolation

The adapter uses the existing AES-GCM `encrypt_bytes` and `decrypt_bytes` functions with a separately supplied 256-bit key. No key is created, inferred, rotated or persisted by the adapter. A caller may supply the approved key loader through the provider interface. Missing keys, bad authentication, damaged row bindings and unrecognized encodings close the affected operation.

A versioned, allowlisted JSON codec encodes protected rows. Each encrypted envelope binds the schema version, dataset, table and exact row identity. A valid ciphertext cannot be transplanted to another row or dataset. Sensitive claim values, evidence and control metadata, references in events, cursor state and audit payloads are encrypted. A domain-separated HMAC produces structural lookup keys for the context, records, links, requests and consumers. The SQLite file still exposes structural metadata such as row counts, record order, opaque link topology, revisions and correlations to a party that can read the file. POSIX owner-only directories and files remain part of the protection. Linked paths, shared file permissions and unsupported sidecars are refused.

The application fingerprint now uses a versioned JSON representation of its closed immutable request values. The physical row codec lives in infrastructure. The application and pure domain have no SQLite dependency.

## Transactions and restart recovery

1. The trusted test composition holds the injected governor lock and opens a SQLite `BEGIN IMMEDIATE` transaction. The application obtains and rechecks the exact current governance decision through the existing port. SQLite serializes independent writer connections and uses foreign keys, a rollback journal and full synchronization.
2. Reads and writes pin the partition revision and privacy frontier. Mutations compare the expected revision in application and perform a guarded SQL update. A stale correction or mismatched retry refuses. The same verified request can reuse its prior opaque correlation when the application confirms current visibility.
3. A write appends history, exact links, dispositions, idempotency, audit intent and outbox together. A privacy write commits its exact tombstone and the resulting frontier in the same transaction. A read release or checkpoint is also guarded. Savepoints protect compound port calls if trusted composition handles a local failure.
4. A crash before commit leaves SQLite to recover uncommitted changes. A lost response after commit can be retried by exact request. Fault tests cover an actual process exit after outbox insertion, an interrupted checkpoint, an unsuccessful audit insertion and duplicate replay after reopening the database. No consumer is activated by opening the store.
5. Recovery of audit delivery into a broader journal is outside this prototype. The encrypted intent is the durable local record. There is no publisher, connector, execution worker or canonical permission writer. Replay resolves an exact committed event and records only scoped progress.

The test coordinator establishes the release/commit boundary with a synthetic governor. Coordination with the production lifecycle, owner sessions, receipt revocation and canonical journal requires Stage 4 review. A SQLite writer lock alone provides no such authority.

## Backup recovery

A supported export is a detached, authenticated backup of the committed ontology history. Export omits active cursor, request, audit and outbox state from the detached schema's rows. An exported image cannot open as an active store. The prototype mounts it as a **read-only historical view**, keeping the live database and its decision history intact. It does not replace the live database or restore an old writer.

A recovery query opens the separate current store first, authenticates the same dataset and partition, checks the backup identity and compares revisions and privacy frontiers. It checks that the older tombstones remain a subset of current tombstones. The read applies exact current suppression to archived versions before the application computes transitive dependencies, conflicts or pages. Current consent and retention come from current application inputs. The read audit is appended to the live journal and archive cursors are isolated from live cursors.

Missing, corrupted or mismatched current frontier evidence prevents release. Tests cover a stale backup that predates suppression, stale cursor refusal, current withdrawal, wrong dataset, detached mount refusal, and missing or damaged live frontier. The detached file stays byte-for-byte unchanged during recovery. This prototype trusts the supplied live database as current. It does not detect replacement of that database by an older raw copy if no separately protected monotonic anchor exists.

## Limitations and next review

- The adapter retains encrypted historical values after suppression. Suppression does not physically erase bytes or anonymize data. A later disposition process needs a verified host/backup inventory, holds, version eligibility, cleanup and restore controls before activation.
- Scope is synthetic POSIX local storage with an explicit key source. Key rotation, external anti-rollback anchoring, version migration, canonical audit delivery, comprehensive fault injection across filesystems, scalable indexes and whole-partition resource limits remain open. Record encoding is individually bounded. This adapter currently reconstructs a full partition.
- Stage 4 would review registrations, assurance and lifecycle requirements, canonical consent and lock coordination, owner privacy eligibility, audit/recovery duties and operational support. It does not follow automatically from successful SQLite tests.

## Verification

The unchanged baseline reproduced **252 passed, 0 failed, 0 skipped** under Python 3.12 in an isolated checkout. The final suite reported **267 passed, 0 failed, 0 skipped**. Both runs emitted the same 114 preexisting deprecation warnings. The 15 new synthetic persistence cases cover concurrent corrections, interruption before commit, exact retries after lost responses, encrypted row relocation, key availability, fail-closed audit and release, current consent and retention, exact and transitive suppression, stale backup recovery, event checkpoints and context isolation.

No personal data was imported and no external execution occurred. The root charters are unchanged. Nothing was committed or pushed. Pass 5D stops before Stage 4.
