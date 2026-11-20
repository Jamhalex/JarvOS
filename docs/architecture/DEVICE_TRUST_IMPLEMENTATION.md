# Architecture Pass 8B · Device trust implementation

Pass 8B implements immutable interoperability records, a deterministic transition model, and a closed message codec. The model runs with synthetic identities, an injected clock and proof verifiers, and an inert in-memory transport. Its read check returns candidate grant evidence for a later canonical decision. Production entry points, enrollment, governance and release behavior were preserved. [Interoperability design](INTEROPERABILITY_DESIGN.md), [Device trust design](DEVICE_TRUST_CONTRACTS.md), [Synchronization design](SYNCHRONIZATION_DESIGN.md), [Implementation plan](INTEROPERABILITY_IMPLEMENTATION_PLAN.md)

## Implemented contracts and invariants

| Area | Implemented behavior |
| --- | --- |
| Authority and device identity | An opaque installation ID, authority epoch and public-key fingerprint identify the authority. A device reference adds an opaque device ID and generation. Enrollment also binds a separate device key fingerprint and exact protocol version. Labels are descriptive. A foreign authority, reused device ID or reused enrolled key cannot substitute for the current identity. |
| Pairing | Owner approval to open an attempt binds the candidate, authority, challenge, transcript and validity. Completion requires a separate exact owner approval and a device proof verified against the offer. Cancellation and expiry close the attempt. The same live, verified completion is idempotent. Duplicate challenges and ambiguous active identity reservations refuse. Completion adds only the enrollment record. |
| Scoped read evidence | The separate owner approval binds the exact grant. A read requires an enrolled, non-retired device, a live verified session and fresh session-bound challenge, and an exact unwithdrawn grant for the installation, generation, context, projection version, purpose and scope. The check enforces the earliest grant, session or retention deadline and checks the approved policy revision. The first profile keeps one context per device generation. |
| Deny boundaries | Withdrawal, retirement and profile closure advance the evidence revision while retaining tombstones. Withdrawal of an unknown receipt also reserves a deny floor for that ID. Replacement requires a new identity, key and grant. Duplicate deny transitions are idempotent. |
| Snapshot identity | Ordering applies within the same exact replica scope and authority epoch. Exact version, digest and frontier duplicates are idempotent. A conflicting digest or frontier at the same revision is a conflict. Older revisions and newer snapshots with regressed source or privacy frontiers are stale. The result describes ordering only. |
| Cleanup | A deny transition creates a pending cleanup disposition for each newly affected known grant. The directive contains an opaque cache reference, exact device generation and evidence revision. An authenticated acknowledgment of the exact directive changes only its disposition. Duplicate acknowledgments are idempotent and establish no verified erasure, enrollment, grant or authority. |

[Records and ordering](../../src/jarvos/domain/interoperability/contracts.py), [Transitions](../../src/jarvos/domain/interoperability/model.py)

## Message and adapter boundaries

The v1 codec admits only pairing offers and responses, read requests, snapshot responses, cleanup directives and cleanup acknowledgments. It uses deterministic JSON encoding, exact fields and typed values, canonical encodings for identifiers and binary fields, and bounded frames. Unsupported versions, message types, extra or duplicate fields, and malformed values refuse. Owner approvals, grants and authority transitions are outside the wire union. The model also checks the expected record type at its entry points.

Transport, clock, device custody and local owner verification are replaceable protocols. Owner approval is bound to an exact authority, action and target. The device verifier supplies transcript proof, current session and request binding, and cleanup proof independently. Decoding supplies no proof and dispatches no command. [Message codec](../../src/jarvos/domain/interoperability/messages.py), [Adapter protocols](../../src/jarvos/domain/interoperability/ports.py)

## Security assumptions and remaining limits

- The model assumes a trusted caller supplies the current state and exact owner and device proof adapters. A device proof alone supplies no owner approval. The tests use synthetic lookup verifiers, so they provide no evidence of real cryptography, secure key custody, owner presence, or authenticated transport.
- The model records a caller-carried clock high-water mark and rejects earlier time against it. A caller must retain the state returned by successful transitions and retain explicit clock observations across refused checks. Arbitrary restored or forked model state carries no continuity proof. Persistent storage, atomic canonical audit, concurrency, rollback protection, authority recovery and lifecycle or Sanctuary decisions remain later work.
- The codec represents ciphertext, opaque proof and version metadata. It does not encrypt, verify wire authentication, install replicas, provide protected display access, or perform cleanup. The cleanup transition records acknowledgment only. Source deletion, replica purge, actual copy verification and unreachable-device disposition require later qualification.
- No live transport, discovery, background sync, credentials, device enrollment, production event or ontology activation, routes or operational permission paths are introduced. Canonical governance retains final authority over protected release. [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Validation

- The isolated Python 3.12 baseline reproduced **463 passing tests**, with zero failures or skips and 114 existing deprecation warnings.
- The **49 new synthetic cases** cover exact owner approval, role isolation, pairing substitution and replay, expiry, clock rollback, exact context and scope, retirement, replacement, monotonic revocation, acknowledgment invariants, snapshot ordering, and strict message handling over an inert transport. [Synthetic tests](../../tests/unit/test_device_trust.py)
- The full isolated suite passed **512 tests**, with zero failures or skips and the same 114 deprecation warnings.
- Both root charters were verified byte-for-byte. No commit or push was made. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

**Stop for architectural approval before Pass 8C.**
