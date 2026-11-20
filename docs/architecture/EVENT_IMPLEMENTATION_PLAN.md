# Architecture Pass 6A · Event implementation plan

**Status · Proposed for architectural approval.** This pass supplies design and a baseline. Each later stage needs its own approval. Adopt new delivery one producer and projection at a time. Existing canonical operation registrations and privacy rights remain the release baseline. [Architecture](EVENT_ARCHITECTURE_DESIGN.md), [Contracts](EVENT_CONTRACTS.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

| Stage | Proposed deliverable | Exit criteria |
| --- | --- | --- |
| 6B · Pure contracts | Add typed envelopes, immutable facts, version registry and synthetic codecs. Define inward-facing publish, read, checkpoint and projection ports. | Deterministic normalization and stable identity; type, version, namespace and context validation; reject command/decision credentials and forged producer identity; dependency checks prevent domain imports of runtime code. |
| 6C · Synthetic transactional delivery | Implement an isolated transactional outbox and at-least-once delivery to one non-operational projection using temporary SQLite and synthetic fixtures. Use existing approved crypto primitives where applicable. | Atomic source, audit, idempotency and outbox commit; checkpoint and projection mutate together; contention, duplicate delivery, ID collision, missing sequence and interruption tests converge on one committed projection or an explicit withheld state. |
| 6D · Synthetic replay, privacy and recovery | Add isolated projection generations, limits, privacy frontier validation, scoped invalidation, version translators and fault recovery. Exercise current lifecycle and privacy through injected authoritative fixtures. | Live delivery and replay have zero command or effect capability; bounded replay is deterministic and restart-safe; cross-context, withdrawal, retention, stale restore and metadata disclosure tests pass. |
| 6E · Canonical coordination review | Select an existing source and one allowlisted derived view. Review lock order, source audit intent binding, single writer and restore continuity. Exercise interruption with synthetic state only. | Prove canonical audit before delivery, guarded release, denied out-of-scope access and existing withdrawals and revocations during event-store outage. Require explicit approval for each registration, consumer and operational rollout. |

## Regression and fault qualification

| Test area | Required cases |
| --- | --- |
| Producer and outbox | Mandatory audit failure, serialization failure, concurrency, transaction abort after allocating sequence, restart before and after commit, and duplicate attempts with both identical and conflicting normalized payload. |
| Consumers | Fault before checkpoint, crash after checkpoint, duplicate or concurrent workers, unknown manifest or version, projection version rebuild, compromised scope assertion, and checkpoint or journal restored to a stale generation. |
| Replay and authority | Set explicit high-watermarks and limits; exercise interruption and resume, causal gap and compacted prefix. Replay grant, confirmation, approval, request, old allow, historical effect and uncertain completion fixtures. Verify zero command, claim, connector and external executor invocations and zero writes to canonical authorization state. |
| Privacy and lifecycle | Withdraw consent before or during reduction and just before release. Test expiry, scope mismatch, transitive invalidation, deletion, hold policy, missing keys and restored backups. Verify hidden differences cannot affect visible ordering, conflict indicators, page tokens, counts, errors or surfaced diagnostics. Check setup, paused, revoked and error-safe behavior against the existing matrix. |
| Audit and package boundaries | Keep canonical audit independently verifiable. Inject projection/audit faults and check that retries create no duplicate decisions. Check that ports point inward and that no production interface reaches legacy event intake, effect draining, synthetic ontology or connector dispatch. |

## Rollout and recovery gates

1. Record the reviewed producer schema, approved purpose and lifecycle states, data classification, retention and copy inventory, owning projection and exact dependency direction. Default to a closed subscription registry. Keep historical staging outside it.
2. Prove recovery with a fresh process and verified backups in a synthetic installation. Observe aggregate backlog, retry state and age using privacy-safe diagnostics. Keep strict limits on replay and retained delivery data. Escalate gaps and uncertain source dispositions through existing authorized reconciliation.
3. Require a separate activation decision after demonstrating continuity from every relevant canonical writer and verifying no change to existing approved operations. If any future approved delivery is unavailable, stop the affected projections, withhold unverified views and reconcile from a verified checkpoint. Keep canonical consent withdrawal and system revocation independently available. Continue to keep external execution and production ontology disabled.

The existing pass-specific ontology readiness gates remain in force. A shared event contract supplies no production activation dependency or substitute for hardware, key custody or privacy qualification. [Ontology readiness review](ONTOLOGY_READINESS_REPORT.md), [Historical migration implementation](HISTORICAL_MIGRATION_IMPLEMENTATION.md)

## Pass 6A validation

The unchanged baseline reproduced **300 passed, 0 failed, 0 skipped** in an isolated Python 3.12 copy, with 114 existing deprecation warnings. The restricted sandbox run prevented localhost fixtures from binding or connecting. The complete rerun used isolated loopback fixtures. Production code and both root charters remain unchanged. No personal data was imported and no commit or push was performed.

**Stop for architectural approval** before implementing the first stage.
