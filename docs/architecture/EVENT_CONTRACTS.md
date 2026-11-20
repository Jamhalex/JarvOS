# Architecture Pass 6A · Event contracts

**Status · Proposed contracts.** Names below are design identifiers. No publisher, subscriber, operation or transport is registered by this pass. [Architecture and ownership](EVENT_ARCHITECTURE_DESIGN.md)

## Message types

| Type | Authority and lifetime |
| --- | --- |
| Command | An imperative request with a request ID, expected revision where applicable and typed arguments. The application resolves the live principal and evidence through canonical governance. A command can be refused or expire. Credentials and confirmation secrets remain on the authorized request path. |
| Domain event | An immutable typed statement of a change owned by a domain, such as a lifecycle transition applied at a specific revision. The domain may produce a candidate during evaluation. An aborted change leaves no committed event. A domain event has no transport, permission or consumer identity. |
| Application event | A versioned, minimized representation of a durable occurrence, explicitly mapped from a committed domain fact or canonical disposition. The producer commits it or records the approved durable delivery intent. Each subscriber receives only its admitted projection input. |
| Decision | A canonical result about an exact operation and phase, with an evidence basis and policy revision. Record it under approved audit rules. A digest or event describing the decision cannot satisfy a live decision check. Denials remain auditable even when no source mutation or event follows. |
| Outcome | A verified disposition of a specific attempted operation or claim. Keep `succeeded`, `failed` and `uncertain` distinct. A recorded start without trustworthy completion evidence stays uncertain. Observing an outcome never retries the originating operation. |

Example mapping uses synthetic identifiers only. A locally submitted pause command named `req-demo` needs the current owner ceremony. Governance may record a decision and commit the next lifecycle revision. Only the committed change may yield a minimized transition fact; replaying that fact can rebuild an admitted history view and cannot pause or resume the installation.

## Envelope and versioning

| Field | Contract |
| --- | --- |
| `envelope_version`, `event_type`, `schema_version` | Positive envelope and payload versions and a namespaced, producer-owned past-tense type. The registry accepts an explicit version pair. Incompatible meaning or structure requires a new schema version. |
| `event_id`, `producer`, `source_key` | Stable opaque event ID allocated durably once. Producer identity comes from composition. An internal uniqueness key binds the producer, scoped source commit/disposition and ordinal. Duplicate publication must match the authenticated normalized representation. A collision with different content goes to restricted investigation. |
| `installation`, `namespace`, `context_ref`, `stream_ref`, `sequence` | Protected partition and stream identifiers and a strictly increasing committed sequence. Use a dedicated restricted system context for installation-scoped governance. Historical staging uses a distinct namespace and is ineligible for active delivery. |
| `recorded_at`, `occurred_at` | Recorded time is the canonical commit-associated UTC timestamp. Occurrence time is optional and records only what the producer knows. Neither determines order or authorizes release. Payloads needing valid time or epistemic origin carry their own typed fields under the owning schema. |
| `correlation_ref`, `causation_ref` | Optional protected opaque links within the admitted partition. Keep canonical audit links internal. Verify link scope and withhold hidden or cross-context references. |
| `visibility_ref`, `retention_ref`, `payload` | Typed minimal payload or exact scoped reference, with policy/retention bindings for lookup. Resolve the current policy at delivery and release. A reference supplies no access to the object. |

Suggested first synthetic types are `lifecycle.transition_applied` v1 with a typed previous state, new state and source revision, and `privacy.suppression_recorded` v1 with an opaque exact-version reference and frontier revision in an isolated fixture. An ontology mutation event may be used as a synthetic interoperability fixture only. The first profile has no consent-grant publication, effect subscribers or general audit mirroring.

Keep schemas immutable once released. An explicitly reviewed, pure version translator may supply an older supported shape to a reducer without introducing default evidence, broadening visibility or altering the source. Preserve original version and identity. Unknown or malformed versions block the affected stream until a compatible reader or an approved audited disposition exists. Reject extra and ambiguous fields at admission unless the exact registered schema defines them.

## Ordering and idempotency

- Order within an installation, namespace, context and producer-owned stream. Allocate positions transactionally under the source writer boundary; consumers advance a contiguous committed prefix. Split streams where no consistent order is required. There is no global order across streams, and timestamps and opaque IDs do not break ties.
- A reducer needing facts from several streams captures a bounded vector of committed high-watermarks. Define a deterministic merge over eligible records if the projection needs one. Preserve causal dependencies that the contract explicitly declares. Hold unresolved prerequisites and fail closed for protected views. A watermark vector grants no visibility and is never shown to the owner.
- Delivery is at least once while a subscription remains healthy and within retained history. Commit the projection update, disposition and checkpoint in one transaction. Bind them to the consumer and projection version, partition, stream, sequence and exact event identity. An already committed delivery leaves the projection unchanged. Command retries retain the separate canonical principal/request/fingerprint binding.
- Compaction may remove payload after disposition under the approved retention policy. A stream with an unavailable prefix requires a verified compatible checkpoint or a rebuild from an admitted retained baseline. Never guess a missing position or silently skip an unexplained gap.

## Outbox, checkpoints and bounded replay

A producer transaction appends an encrypted outbox record with the stable source key, stream position and envelope. Delivery reads only committed records and verifies their source and namespace. Keep source records immutable. Store subscriber progress independently so retrying one projection cannot mark another complete. Any lease is bounded and recoverable, and checkpoint compare-and-swap is authoritative for competing workers.

For replay, pin a finite authorized stream set, starting checkpoint, target watermark vector, schema versions, and per-run record, byte and elapsed-time limits. Run in an isolated projection generation. Stop on limit, conflict, unknown policy or stale frontier. Resume only with the same authenticated specification and freshly verified prerequisites. A superseded replay cannot publish. Swap the candidate into service only after verifying completeness, projection version and current privacy frontier at the guarded release boundary. Withhold or discard and rebuild a stale candidate. Keep the existing projection available only while independently verifiably current.

Checkpoints retain opaque event identity, projection version and minimal dispositions such as applied or withheld. A privacy exclusion may advance a verified prefix without passing the hidden payload to the reducer. An unexplained absence, missing key or corrupt record blocks progress pending reconciliation. Later access expansion needs a newly authorized rebuild and fresh consent where applicable. Suppressed, deleted and expired data remains withheld.

## Privacy and diagnostics

Encrypt sensitive payloads and protected routing metadata with approved authenticated encryption and bind the ciphertext to installation, context, stream, sequence, schema, row identity and key generation. Keep lookup indexes scoped and use opaque or keyed identifiers. Minimize clear metadata and protect the database, journals, backups, checkpoints, quarantine and temporary projections. Keep tokens, raw identifiers, prompts, paths and payload details out of diagnostic logs and metrics.

Resolve current consent, purpose, lifecycle, retention, holds where applicable and the privacy frontier before processing and at release. Make withdrawals and tombstones authoritative immediately. Invalidate dependent projections transitively, even if the dependent row has no direct payload. Treat counts, conflicts, sorting, pagination, cursors, errors and diagnostics as potential disclosure surfaces. Build them from visible inputs and expose no hidden offsets, raw sequence gaps, stream existence or protected identifiers across contexts. Backups require independent continuity and current restrictions before release. A privacy event can prompt a local projection invalidation, while the current authoritative restriction itself controls access. [Canonical audit and lifecycle](ENFORCEMENT_SPECIFICATION.md), [Ontology privacy](ONTOLOGY_PRIVACY_IMPLEMENTATION.md)

## Failure and recovery

| Failure | Required disposition |
| --- | --- |
| Source write or mandatory audit fails | Roll back the protected transaction and leave no deliverable event. Preserve existing canonical protective behavior. |
| Commit succeeds and delivery is interrupted | Retry from the checkpoint using the same event identity. A crash after the projection commit leaves one logical update. |
| Disk, key or witness is unavailable | Pause affected projections and withhold protected results. Preserve independently available canonical rights. Resume from a verified boundary after recovery. |
| Poison event, missing sequence or conflicting identity | Isolate the affected stream with minimal protected diagnostic evidence. Continue independent partitions only where they share no required dependency. An authorized repair records a durable disposition and cannot synthesize a missing allow, outcome or fact. |
| Withdrawal or expiry races replay or release | Recheck under the protected boundary. Withhold stale output and invalidate affected candidate generations. Delivery delay cannot extend access. |
| Backup, checkpoint or projection is restored | Verify generation, source continuity, current revocations and tombstones before resuming. If proof is unavailable, withhold. Rebuild derived state only from admitted history. |
| Execution outcome is ambiguous | Keep the recorded outcome uncertain until canonical evidence resolves it. Event reconciliation cannot call actuators or drain a legacy queue. |

Maintenance uses narrowly typed reconciliation ports and existing authorization and audit controls. Recovery does not open a raw broker or grant access to quarantined payloads.
