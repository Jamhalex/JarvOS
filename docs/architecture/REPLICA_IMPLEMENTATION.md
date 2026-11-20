# Architecture Pass 8D · Encrypted replica and privacy propagation

Pass 8D adds a disposable companion replica to the Pass 8C synthetic swatch profile. The implementation lives under `tests/` and uses temporary SQLite files and an in-process exchange. The only production-adjacent interfaces it exercises are the existing canonical lifecycle, consent and audit checks in disposable installations. [Interoperability design](INTEROPERABILITY_DESIGN.md), [Device trust contracts](DEVICE_TRUST_CONTRACTS.md), [Synchronization design](SYNCHRONIZATION_DESIGN.md), [Implementation plan](INTEROPERABILITY_IMPLEMENTATION_PLAN.md), [Pass 8C enrollment](DEVICE_ENROLLMENT_IMPLEMENTATION.md)

## Encryption and presentation

- Each foreground presentation obtains a new canonical, audited release for its exact request and device session. The companion processes any current cleanup directive before requesting content. Offline operation has no protected presentation path. The cache has no standalone read or unlock method.
- The synthetic authority encrypts the filtered payload with AES-256-GCM and a fresh key per release. The authenticated data binds the complete snapshot identity, including installation and authority epoch, device generation, grant, context, projection, revision, frontiers and content digest, plus session, challenge and expiry. The companion verifies those bindings, integrity, digest, expected bounded schema and freshness before installation. It checks expiry again before returning the view.
- The on-disk slot holds authenticated ciphertext and synthetic binding metadata. The in-process exchange passes the per-release key transiently. Plaintext and keys are never written to the replica or release journal. The enrollment and cleanup signing keys cannot decrypt the replica. An installed or restored frame supplies no authority to display its content.

[Fixture implementation](../../tests/helpers/encrypted_replica.py), [Canonical release adapter](../../tests/helpers/device_enrollment.py)

## Installation, ordering and recovery

One SQLite transaction replaces the entire encrypted slot or atomically advances the cleanup floor and clears the slot. The companion verifies the exact stored scope and an independent in-memory witness digest before using the slot. It rejects incomplete, corrupted, stale or conflicting deliveries. A matching version with a different digest or frontier is a conflict. A replay of the installed session and challenge refuses. An exact version and digest duplicate can leave the persisted slot untouched after a distinct current release and fresh verification.

The witness records the expected successor before commit. A confirmed pre-commit rollback preserves the old slot. Reopening after commit can promote an exact prepared successor and continue with a new audited request. Any unresolved mismatch with the witness, including a restored older database or a missing verified successor, withholds content. A lost presentation after canonical commit does not make its challenge reusable. Tests inject interruption at both commit boundaries and after a cleanup commit.

## Privacy propagation and audit

| Situation | Fixture behavior |
| --- | --- |
| Consent withdrawal or retirement | Canonical state withholds later releases. The fixture issues an Ed25519-signed terminal directive for the exact device generation and opaque replica reference. Ordinary canonical receipt withdrawal is reconciled into a terminal directive on the next authenticated fixture exchange. |
| Synthetic source deletion | An explicit native owner decision suppresses the swatch projection for the exact fixture context, advances the canonical privacy frontier and audits the change in one transaction. The signed directive invalidates the whole affected replica. A later fresh authorization can release the newly filtered view at or above that frontier. |
| Duplicate or stale directive | An exact duplicate is idempotent. A stale directive or conflicting terminal mode refuses. Once terminal, the slot cannot be reopened by a newer nonterminal directive, a restored cache, or enrollment of a different device. |
| Cleanup status | Canonical state records pending, acknowledged, verified and unknown separately. The companion signs an acknowledgment under a distinct device key only after the atomic purge. Verification is a separate audited owner step using trusted fixture evidence that the registered logical slot is empty at the expected witness floor. A lost device remains unknown until evidence supports a later disposition. |

The fresh-read path adds no command or execution capability. Existing canonical protective paths retain their independence from companion and transport availability. Terminal cleanup authentication carries no read authority. Re-enrollment requires separate new grants. [Replica tests](../../tests/integration/test_encrypted_replica.py)

## Remaining limits

- The exchange and its signing-key pinning are synthetic. The implementation provides no qualified secure channel, platform key custody, authoritative clock, or verified companion presence. In-process keys and plaintext may remain in process memory until released by Python. The fixture models one-shot presentation and cannot recall a view already released before a later denial.
- The witness survives adapter reconstruction in the same process. Power-loss durability, restoration of both the database and witness, authoritative rollback protection across installations, and platform suspend or resume behavior remain unqualified.
- Verified cleanup covers the exact managed logical SQLite slot. It supplies no evidence about backups, external copies, physical media, application captures or operating-system remnants. Source deletion is fixture-only suppression of swatches. It does not change canonical personal-data deletion eligibility.
- The test profile has no live transport, actual enrollment, personal data, production credentials, background synchronization, event or ontology activation, or production launcher wiring.

## Validation

- The isolated Python 3.12 baseline reproduced **532 passing tests**, with zero failures or skips and 114 existing deprecation warnings.
- **18 new replica cases** exercise encrypted storage, interrupted install and purge, corruption, incomplete and replayed messages, stale restoration, conflicting versions, consent withdrawal, retirement, offline denial, duplicate cleanup, source suppression, lost-device uncertainty, re-enrollment, context isolation, freshness and zero execution.
- The full isolated suite passed **550 tests**, with zero failures or skips and the same 114 deprecation warnings.
- The offline wheel excluded the synthetic replica adapter and tests.
- Both root charters were verified byte-for-byte. No commit or push was made. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

**Stop for architectural approval before Pass 8E.**
