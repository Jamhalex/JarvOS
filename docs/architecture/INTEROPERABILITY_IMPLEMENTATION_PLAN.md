# Architecture Pass 8A · Staged interoperability implementation

**Proposed for architectural approval.** Pass 8A supplies design only. Each later stage needs approval of scope and exit criteria. Use disposable, independent synthetic installations and inert companion fixtures until a separate activation decision. Preserve existing entry points and refusal behavior, both root charters and the authority of the canonical governance boundary. [Interoperability design](INTEROPERABILITY_DESIGN.md), [Device trust contracts](DEVICE_TRUST_CONTRACTS.md), [Synchronization design](SYNCHRONIZATION_DESIGN.md)

| Stage | Proposed scope | Acceptance criteria |
| --- | --- | --- |
| 8A · Design and baseline | Review trust, release, privacy, transport and recovery contracts. | Reproduce the 463-test baseline. Review the four design documents. Stop for approval. |
| 8B · Pure contracts and transition model | Model identities, pairing attempts, grants, context bindings, versions, deny floors and typed messages. Use a fake clock and in-memory transport. | Deterministic transitions and serialization. Reject unknown versions, role confusion, proof or transcript substitution, replay, duplicate ambiguity, stale epochs and invalid expiry. Pairing grants no read. Unpaired devices and all command-like or unregistered messages refuse. |
| 8C · Synthetic enrollment and release | Exercise explicit owner pairing, exact grants, canonical audit and one synthetic read-only snapshot. Test canonical boundaries with independent fixture stores and a disconnected transport harness. | Only the approved native owner can pair or grant. Prove device, session and context isolation, exact scope, privacy filtering before metadata, current lifecycle and Sanctuary checks, canonical audit before release, and withholding on audit or policy failure. Prove no canonical writes through the read port, apart from required local audit and release bookkeeping. |
| 8D · Replica and deny propagation | Add a disposable encrypted replica, atomic snapshot install, cleanup directives, offline gating and simulated loss/recovery. | Reject stale or conflicting snapshots, corrupt or incomplete transfers, unauthorized continuations, backup restores and mixed epochs. Verify withdrawal and deletion ordering, idempotent cleanup, lost-device uncertainty, expiry and suspend/resume. Prove neither removal nor re-enrollment revives a revoked grant. |
| 8E · Platform and transport qualification proposal | In a separately approved lab profile, evaluate a named local transport, device custody and recovery stack with synthetic records. | Establish channel identity and privacy, bounded parser behavior, trusted time and liveness, storage and key disposal, cancellation, outage containment, upgrade or rollback refusal, and platform behavior under crash, power loss and restore. Verify local-only operation with internet and cloud services unavailable. |

## Cross-stage verification

- Run the full suite at each approved stage. Verify package and import boundaries and preserve existing local operation registrations. Installation or feature disablement must leave existing local operation behavior and independent protective paths intact.
- Exercise invalid and foreign device keys, replayed pairing attempts, swapped authority identity, wrong context, expired grants and sessions, stale or invalid privacy frontiers, and duplicate or conflicting messages. Require zero deny-to-allow regressions.
- Prove that a release ordered after canonical withdrawal or deletion withholds content. Exercise interruption between audit commit and handoff, in-flight release, offline reconnect, lost acknowledgments, and lost devices. Show that independent canonical protections still complete during companion, transport or cache loss.
- Verify approved content schemas and byte limits, no plaintext durable replicas, absence of payloads and credentials in diagnostics, bounded cache disposition across stores and backups, and truthful pending status for unreachable copies. Confirm that initial foreground sync generates no notifications and respects Sanctuary.
- Assert zero peer commands, authority transfer, production event or ontology wiring and execution calls. Require an offline wheel review before proposing any shipped activation surface.

## Evidence required before an activation proposal

Approve the precise operation registry, data class, context, assurance floors, user ceremony, projection and retention limits. Qualify the authority's independently durable continuity across identities, epochs, lifecycle, consent, revocations and deletion. Prove safe custody and recovery on the selected platforms, measured freshness and outage behavior, canonical audit and cleanup guarantees, and a tested rollback boundary. Rollback closes sync and retains denial and disposition records. Recovery resumes only from verified current authority. Production event and ontology activation retain separate approval gates. [Pass 7 verification](MICROKERNEL_VERIFICATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Pass 8A validation

The isolated Python 3.12 baseline passed **463 tests**, with zero failures or skips and 114 existing deprecation warnings. Existing integration fixtures used local loopback. The only workspace additions for Pass 8A are the four design documents. Both root charters were verified byte-for-byte. No commit or push was made.

**Stop for architectural approval before implementing Pass 8B.**
