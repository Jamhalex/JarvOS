# Architecture Pass 8A · Device trust contracts

Device identity records prove key binding and enrollment state. Canonical governance decides compatibility and access on the authoritative installation. Companions establish no operational authority, including when offline. [Interoperability design](INTEROPERABILITY_DESIGN.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Identity and records

| Record | Required binding |
| --- | --- |
| Authority identity | Stable installation identifier, pinned public identity and monotonic authority epoch. The owner verifies the initial identity through the pairing ceremony. A different key or unproven continuity closes access. |
| Device enrollment | Authority-issued opaque device ID, device-generated public key, enrollment generation, lifecycle status, reviewed protocol version and bounded local label. The device proves possession of the private key held in qualified platform custody. Labels and platform identifiers are descriptive. |
| Pairing attempt | Single-use fresh challenge, authority identity and epoch, candidate key, exact protocol version, transcript binding, expiry and durable completion or cancellation. |
| Read grant | Canonical immutable receipt ID, installation and authority epoch, device ID and generation, context, exact projection and schema version, purpose, scope, policy and evidence revisions, finite validity and retention. Grants bind to the proved key and its current enrollment. A reference is insufficient by itself. |
| Revocation floor | Monotonic generation or evidence boundary plus minimal retired identities and revoked grant references needed to reject older state. Restore and removal preserve this floor for as long as older artifacts could be accepted. |

Installation and device IDs are opaque and scoped. Avoid hardware serials and cross-installation tracking identifiers. Bind key purpose and protocol role in the approved channel design. Device credentials and cache keys use separate custody and rotation rules. Platform qualification must cover nonexportable keys, recovery and backup behavior, and fail closed where required assurance is unavailable.

## Owner-controlled pairing

1. On the canonical installation, a verified local owner deliberately opens a time-bounded pairing attempt. The companion locally generates its key and presents its candidate identity through an explicitly chosen exchange.
2. Both sides bind their roles, endpoint keys, authority epoch and exact protocol version to the same fresh pairing transcript. The owner checks a reviewed out-of-band verification representation on both devices, then approves the named device and intended trust level on the canonical installation. Proximity and a device's own claims carry no weight.
3. Verify proof of possession, freshness, requested key and transcript before consuming the attempt and recording enrollment and its mandatory audit in the same canonical commit. A mismatch, duplicate ambiguity, cancellation or audit failure refuses. A duplicate delivery can return only the existing matching outcome. It cannot create a second enrollment.
4. Present the paired device to the owner as eligible for a separate grant ceremony. Display the actual projection, context, purpose, fields or data scope, validity, retention and revocation consequences. Use the existing applicable assurance and confirmation model. Pairing alone permits zero protected reads.

Front-door reads require a verified device session and a live exact grant. The canonical decision also checks current enrollment generation, authority epoch, lifecycle, operation registration, policy, privacy, consent and retention. All conditions are evaluated at each release and continuation. Device access expires at the earliest applicable deadline. Session refresh requires current proof and does not extend an underlying grant. Renewal or expanded scope uses a new explicit grant. A stale grant, session or pairing attempt can never carry authority to a replacement generation.

The proposed initial profile admits pairing, grant issuance and content release only in OPERATIONAL, subject to approval of those exact registrations. A lifecycle transition out of OPERATIONAL closes companion content release. Existing native owner protective rights remain applicable in their current states. Any future remote cleanup authorization is deny-only and requires its own approved registration.

## Withdrawal, loss and recovery

| Situation | Canonical and companion behavior |
| --- | --- |
| Owner withdraws a grant or removes a device | Commit deny state, evidence revision and audit first. Close dependent sessions and unused release attempts. Preserve retired identity and grant floors when pruning presentation records. Queue scoped cleanup within the audited local privacy workflow. |
| Owner reports loss or stolen key | Revoke the affected generation on the authority without reaching the lost device. Rotate or retire affected cache keys as applicable, preserving per-device isolation. Report copy disposition as unknown until evidence supports a stronger result. |
| Owner replaces or resets a companion | Start a fresh ceremony with a new key and identity. Require new grants and an empty or independently verified cache. Old keys, grant artifacts, copied device images and platform backup restores cannot recover earlier authority. |
| Authority key rotation or restore | Accept continuity only through a separately reviewed owner recovery and independently durable monotonic proof covering enrollment, grants, revocations, tombstones and epochs. Without proof, quarantine sync and existing pairings. Any recovery under a new identity requires fresh pairing and grants after canonical restrictions are reconciled. |
| Lost canonical authority | Companions stay read-only and withhold protected views. They cannot elect a replacement, promote a cache, or restore a governance ledger. |

A removed device may receive only a minimal cleanup directive through a separately bound deny-only exchange if its old cleanup identity remains verifiable. An acknowledgment describes local processing and cannot restore a pairing or grant. Unreachable devices leave an outstanding disposition. Device removal and later re-pairing never clear canonical withdrawal or deletion history. [Synchronization design](SYNCHRONIZATION_DESIGN.md)
