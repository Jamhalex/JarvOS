# Architecture Pass 5F.3 · Ontology privacy disposition and cleanup

**Scope · Isolated synthetic cleanup.** The unwired ledger uses temporary witnessed SQLite stores and a test worker that operates on synthetic scratch copies. It adds no production ontology operation, terminal privacy handler, background worker or retention scheduler. [Governance design](ONTOLOGY_GOVERNANCE_DESIGN.md), [Canonical integration](ONTOLOGY_INTEGRATION_IMPLEMENTATION.md), [Key custody](ONTOLOGY_KEY_CUSTODY_IMPLEMENTATION.md), [Persistence](ONTOLOGY_PERSISTENCE_IMPLEMENTATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Disposition lifecycle

| State | Meaning in this implementation |
| --- | --- |
| Suppressed | The canonical exact-version tombstone withholds the target and its required dependents from authorized projections, including historical queries. The primary ciphertext remains in custody. |
| Pending cleanup | An explicit synthetic intent names the exact suppressed version, requested outcome, ownership proof and deadline. The ledger discovers affected copies and indexes from current validated records. It retains blockers and supports resuming a previously authorized scratch-copy step. |
| Erased | A verified outcome for an individual registered synthetic scratch copy whose worker confirms that the original bytes are absent. This status is scoped to that copy. |
| Anonymized | A distinct verified outcome for an individual scratch copy. Tests use a synthetic sentinel with no identifying content. Real anonymization would require re-identification and linkage analysis. |

Canonical ciphertext, related index rows, registered backup media and key material remain in custody. The whole-version disposition stays pending even after every registered scratch step verifies. A restored scratch copy invalidates its prior completion proof. The report then shows the copy as pending and a retry refuses to repeat the cleanup under the old proof.

## Eligibility, copies and holds

- Cleanup requires verified native owner authority in OPERATIONAL, explicit synthetic approval, a committed exact-version suppression, and trusted ownership and deletability evidence for the target. A domain assertion, encryption key or custody of the file cannot establish ownership. Referenced dependent versions also require current eligibility evidence for work to proceed.
- The ledger computes reverse dependency closure over validated exact source, challenge and inference links. Its cleanup inventory includes opaque index matches and is conservative even for relationships that do not require suppression of a claim. Each scratch-copy registration binds a named copy to a specific record, its key generation and a hash of the original encrypted bytes. Expired or suppressed versions cannot be registered as new scratch copies.
- A detached backup registration verifies the private SQL image against the current witnessed dataset and commitment. Its inventory captures the exact registered version matches, ontology revision, key generation and privacy frontier. The ledger tracks the retained backup but offers no route to mount it or erase the media. Restoring its old bytes as the active database fails witness verification. Rotation preserves dependency and tombstone matches as well as the encrypted cleanup records.
- A trusted hold prevents work. Eligibility and holds are rechecked before execution, before recording proof and during commit. The expiry filter denies visibility immediately. A synthetic owner may then explicitly suppress and start disposition work. The recorded cleanup deadline does not authorize new use or extend retention. Scheduled expiry handling, durable hold administration and deadline escalation remain unimplemented.

## Durable audit and recovery

A witnessed transaction records the exact intent and canonical audit. Exact retries reuse its ID. A conflicting intent for the same version refuses. Each registered copy can have one authorized cleanup step so overlapping dependency plans cannot independently dispatch work against the same scratch bytes.

Before any scratch action, a separate witnessed transaction commits a stable attempt ID and canonical start audit. The worker must apply that exact attempt idempotently. Under current authority, the coordinator verifies the resulting proof and commits the encrypted checkpoint with its canonical completion audit. If start audit fails, scratch data is untouched. If proof or completion audit fails after the scratch action, the step remains pending. It can verify and checkpoint the same attempt without repeating the effect. Reports and successful retries require proof to still verify. The scratch worker has no production attachment.

## Key retirement and cryptographic erasure

Production must inventory every retained copy and generation, including active files, journals, temporary artifacts, snapshots, caches, detached backups, wrapped keys and recovery capsules. Rotation changes the active payload key and preserves suppression identity. It supplies no evidence that prior media or wrappers were retired. A wrapped key or a capsule that can recover it counts as recoverable key material.

A cryptographic erasure claim requires current authorization, exact eligible scope, verified hold resolution, proof that every decrypting key and recoverable wrapper for the target is irreversibly unavailable, and verification that no plaintext or separately decryptable copy survives. Dataset-wide key destruction must preserve unrelated and held data. Physical erasure and anonymization need separate verification. If copy or key coverage is incomplete, report pending and withhold the affected projection.

## Validation and production prerequisites

The unchanged baseline reproduced **289 passing tests** in an isolated Python 3.12 checkout. The final suite passed **298 tests, with zero failures or skips**. An earlier full run returned `ACTOR_UNVERIFIED` in the existing session-vault hold test. The reproduced baseline and final full run both passed that test. Nine synthetic regression cases cover the distinct copy outcomes, exact ownership and hold refusal, a hold arriving after durable start, interrupted cleanup, unverifiable or stale proof, mandatory audit failures, retention expiry, transitive dependencies, backup rollback refusal, and rotation.

Production requires approved eligibility and hold sources, durable complete copy inventory and retirement procedures, expiry and withdrawal disposition scheduling, trusted worker checkpoints, independent verification across real media, verified platform rollback protection and a separately approved lifecycle and operation profile. No owner data was deleted or imported, no hardware or external execution was used, and production was not activated. Both root charters are unchanged. Nothing was committed or pushed. Stop for architectural review.
