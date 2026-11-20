# Architecture Pass 4C.4 · Historical migration and data integrity

**Status** · Proposed for architectural approval. This pass designs a future local import and reconciliation process. No migration, rollback, compensation or source-record modification is authorized by this document.

Approved dependencies are the [Enforcement Specification](ENFORCEMENT_SPECIFICATION.md), [Enforcement Implementation](ENFORCEMENT_IMPLEMENTATION.md), [Governance Design](GOVERNANCE_DESIGN.md), [Lifecycle Design](LIFECYCLE_DESIGN.md), and [state machine contract](state_machine_contract.md).

## Authority and data flow

Import produces a separate, read-only historical projection. The live governance store remains the only authority for current sessions, consent, confirmations and claims. The lifecycle authority keeps its current snapshot and revision. Historical evidence can impose an integrity hold when it shows an unresolved revocation or contradiction. It cannot grant a permission, change operational state or trigger a handler.

```mermaid
flowchart LR
    S[Quiescent sources and verified backups] --> C[Read-only capture and manifest]
    C --> N[Format validation and provenance]
    N --> Q[Restricted quarantine]
    N --> T[Staged history and suppression records]
    L[Canonical revocations and tombstones] --> V[Cross-check and reconcile]
    T --> V
    V --> R[Verified owner history projection]
    V --> H[Integrity hold for unresolved authority conflict]
```

Use one manifest per source set and a separate staging transaction journal per import run. Neither store implements the live receipt, session, confirmation, claim or lifecycle writer ports. Runtime authorization may consult an approved deny-only suppression or integrity decision; the import adapter cannot invoke a live grant, replay, effect execution or lifecycle transition. Historical reads retain existing actor, state, visibility, scope and redaction rules, including the narrowly defined owner privacy rights in `REVOKED`. Production Airlock and external execution remain disabled for capture, replay validation and eventual activation.

## Sources, provenance and identity

Discover source paths from the frozen writer configuration and known compatibility defaults, including `OMNISYSTEM_RUNTIME_DIR`, repository `.runtime`, repository `omnisystem/.runtime`, and explicit or working-directory-relative legacy log paths. Inspect declared installation roots only. Record unresolved paths as gaps. A missing file, stale backup or incomplete source set is not proof of deletion, expiry, or lack of revocation.

| Source family | Capture and reconciliation |
| --- | --- |
| Consent | `logs/consent_store.json`, runtime `consent.jsonl`, applicable backups and existing canonical receipt/revocation rows. Preserve raw encoding and source order. Separate data-source receipts, operation consent, and lifecycle consent envelopes. |
| Confirmation and approval | `logs/confirm_store.json`, Airlock `airlock/plans.jsonl`, and linked audit references. Capture access-controlled metadata and graph links. Sanitize secret-bearing fields before indexing or projecting. Canonical sessions, active confirmations and claims stay in their authoritative store. |
| Audit | Legacy text `logs/audit.log` and explicitly configured Heartbeat paths, each runtime `audit.jsonl`, guarded transition items, manifests and indexes, and the existing canonical journal. Record original timestamps and their precision, visibility, deletability, and known projection relationships. |
| Deletion and retention | Canonical `privacy_deletions` and its audit intents/completions, explicit legacy deletion audit, session index and artifacts, and any trusted retention/hold metadata. Keep identifiers and version evidence while suppressing payloads. |
| Lifecycle and effects | `jarvos_state_machine/state.json`, pending audit intent, transition records, dedup entries and cached results, Airlock artifacts, and canonical claims/outcome records. Keep current state separate from archived versions and historical event observations. |
| Ownership and personal data | Guarded Data Core items, authenticated encrypted files, manifests/indexes, applicable DSAR, memory and vault metadata, and ownership evidence referenced by them. Preserve record provenance and links without assuming that a local file or caller label proves personal ownership. |

Assign a source namespace from installation identity, logical writer stream and schema family. A backup of an established stream carries its provenance link and capture generation. An unknown copy remains separate until lineage is established. Physical path, filesystem owner, mtime and payload similarity alone do not establish that two roots belong to one writer. Reject or quarantine path escapes, symlinks outside the verified capture, unbounded inputs and unverifiable encrypted data. Capture sidecars or use the storage format's consistent backup API where needed. Never open a live canonical database for an importing write.

For each observation, record namespace, capture digest, source cursor or byte range, original identifier and type, raw-content digest, parser/transform profile version, verification status and reconciliation decision. Distinguish byte identity from semantic object identity:

- A capture-scoped observation key identifies a specific immutable source position. Retrying that position does not duplicate it. A verified stream identity and stable record position link identical observations across successive captures. Identical lines at different positions remain separate when they could be distinct events.
- A logical record reference consists of installation, source stream, record kind and original ID. Canonical aliases are recorded only after proof of the same object. Retain independent source observations even when one historical projection represents them.
- A same-ID/different-content conflict inside a namespace is quarantined with both source references. Conflicts across namespaces remain distinct. Where competing records might represent the same revocation or deletion scope, suppress the potentially affected projection or authorization until the link is resolved. No cross-namespace authority is inferred from a matching bare ID.
- For legacy text without IDs, use a stable local keyed reference to the captured stream position. Keep original source timestamps and sequence. A parsed timestamp does not establish global order. For guarded records, verify encrypted bytes and the applicable original ID algorithm. Join summaries or indexes only to validated items.

A digest detects changes relative to a known capture. It does not authenticate a historical human grant, prove a timestamp, or prove that an externally edited legacy source was correct.

## Consent, confirmation and revocation

Import consent as historical observations with a projected status of recorded, expired, revoked, or unverified. Keep the original declared purpose, scope encoding, retention, grant source and times where known. Label payload-derived grants and shape-only transition envelopes as historical evidence. Unknown retention and missing or zero expiry remain unknown. A bounded historical timeout may inform owner review and can only shorten any approved re-attestation period. Re-attestation, if later supported, requires the verified owner ceremony and a new canonical receipt ID, exact scope, purpose, source, duration and current policy. It cannot renew a revoked receipt.

Revocation folds monotonically within a proven receipt identity. A verified revocation supersedes any earlier or later duplicate grant for that ID, regardless of capture order or timestamp gaps. Record revocations with no known grant as non-authorizing tombstones. A malformed entry that might carry a relevant revocation is an integrity hold for the affected stream or identity. Imported observations never update canonical receipt state directly. Where verified evidence provides a precise link to an existing canonical receipt, suppress authorization until reviewed and reconciled through the current authority's revocation contract. Preserve any revocation already in the canonical store as the minimum effective restriction. A later import cannot clear it.

Confirmation records retain only sanitized metadata, including known privilege, dates, declaration status and linked action identity. Use a keyed historical alias for secret-bearing original token IDs where needed. Tokens, raw declaration text, challenge verifiers and credentials never appear in the browse projection or import report. A cached challenge, recorded approval, approval string, apparent prior consumption or missing confirmation row cannot start, reserve or re-create a claim. Unknown consumption stays unknown. Pending historical challenges and Airlock approvals have no authority and must go through a new verified flow if that flow is approved later.

## Audit, tombstones and ownership

Keep the canonical write journal separate from imported records with historical status. Preserve legacy IDs, source order, documented reset or rotation boundaries, and original visibility and deletability flags. Missing flags, dates, actors or correlation links remain unknown. Redact sensitive fields using an explicit projection allowlist before writing derived rows, diagnostics or indexes. Keep only a protected reference to original material where evidence retention is authorized. Never copy cookie data, credential material, raw claims, prompts or deleted payload into an ordinary audit projection. Correlation does not create a fabricated audit event.

Reconcile deletion intents and tombstones before any history is visible:

| Evidence | Handling |
| --- | --- |
| Canonical or otherwise verified explicit deletion | Preserve the minimum tombstone and exact identity/version scope. Block every stale projection and backup copy within that scope. Never import the deleted payload into staged browse data, indexes or reports. |
| Durable deletion intent without verified completion | Continue suppressing the affected payload. Represent it as pending reconciliation. Recheck only the targeted version; a replacement record needs its own decision. No background deletion or dispatch from the historical importer. |
| Legacy deletion observation with valid exact ID and provenance | Preserve as a suppression candidate. Activate a deny-only tombstone only after matching the correct stream, identity and version where required. Keep unresolved matches hidden or quarantined. A stream gap, absent row or orphaned index entry does not prove deletion. |
| Backups and restored media | Preserve only approved, owner-controlled backups with an explicit retention policy. They are not browse sources. Any future restore must reapply the latest verified tombstone/revocation ledger before access. Retention or eventual purge of backup bytes requires a separate owner-approved action. |

Separate ownership, retention, confidentiality, and deletion eligibility in the model. An owner-only directory or encryption key proves installation custody. It does not establish that every record represents the enrolled owner's personal data. Record subject, provenance and owner claim separately, with evidence and confidence retained as observed. Preserve explicit hold, deletion flag, retention basis, start and expiry fields. A configured hold, uncertain ownership, unknown retention or incomplete copy/version coverage blocks deletion eligibility. Legacy `deletable=true` is a necessary flag where applicable and cannot supply missing ownership or hold evidence. Import never auto-deletes data because a timestamp has passed. An old claim or scope label cannot prove present read/write access.

## Lifecycle and effect lineage

Archive snapshots without advancing lifecycle. Capture them under quiescence and retain source epoch/revision, state, history and context, last consent reference, event dedup entries, pending effects, and linked audit projection intent. Record whether the source was structurally valid, consistent with neighboring transitions, and complete. Bound traversal of nested cached snapshots. Keep a pointer to validated snapshot identity in the projection rather than duplicating every nested cache. Treat missing snapshots, malformed revisions, incomplete committed-audit projections and contradictory terminal history as evidence gaps. Do not infer INIT or OPERATIONAL from absence or reconcile physical stores by writing an inferred snapshot.

Build a historical lineage graph whose edges carry their own evidence and confidence:

| Edge | Required link |
| --- | --- |
| Prior snapshot → transition → resulting snapshot | Proven same writer epoch, event ID, predecessor/result revision or content hash, verified transition record, and state/context consistency. Timestamp adjacency alone is insufficient. |
| Transition → staged effect | Matching linked event, effect ID and descriptor; stable IDs identify staging only. |
| Effect → reservation/start → outcome | Exact claim/effect/resource/version correlation and authoritative durable start/outcome evidence. A staged, approved or recorded intent does not prove execution. Missing outcomes after a verified start are uncertain. |
| Effect → artifact or compensation record | Verified artifact ID and version, or explicit linked-effect reference and associated outcome. Artifacts and existing records are read-only evidence. A compensation link is not a handler or proof of reversibility. |

Eligibility review may classify a lineage as insufficient, conflicted, or a candidate for later verified recovery. A candidate requires an authenticated exact pre-image, known writer lineage, one unambiguous reversible transition, a validated target with consistent context that is non-operational, complete effect outcomes, and no uncertain or irreversible downstream effect. Verify that any later recovery would preserve all current revocations, tombstones and claims and still satisfy the current terminal rules. `REVOKED` is never an exit candidate. `ERROR_SAFE` only admits the separately specified owner recovery policy. A historical reversible flag, index entry or result snapshot cannot independently meet these requirements. Eligibility review confers no live recovery consent or dispatch. No rollback or compensation is implemented or run in this pass.

## Migration protocol and interruption recovery

1. **Freeze and capture.** Require explicit owner authorization before a future run. Quiesce legacy and canonical writers using an installation migration lock and verify no unresolved writer can append. Record the canonical generation and revocation/deletion high-water markers. Make a read-only capture with owner-only controls, storage fingerprints, format versions and cutover boundary. Validate consistent SQLite backups and encrypted-file/key references. No secrets or historical content enter ordinary diagnostics.
2. **Plan.** Parse and cross-check capture copies only, with schema/version pinning and bounded resource use. Produce a dry-run report of accepted observations, duplicates, reconciled aliases, suppressed records, quarantine classes and unresolved blockers. No source file, live authority, user-visible projection or external service is affected.
3. **Stage and checkpoint.** Write derived data to an isolated transactional store. Commit observations, their lineage edges, suppression decisions and the last durable cursor in the same batch. Scope retries to the immutable capture fingerprint and transform version. The same input yields the same logical identities and disposition counts. Changed capture or parser profile needs a new manifest or an explicit reviewed rebase.
4. **Verify.** Reconcile counts per source/record type and stable ID, sampled data digests and encrypted links, checkpoint ranges, rejection dispositions and all authoritative revocations and tombstones. Account for every input as accepted, duplicate, suppressed, malformed, or quarantined. Validate zero new live grants, sessions, claims, effects, or lifecycle revisions. Require a successful second dry run or import retry with zero net additions after reconciliation.
5. **Publish only after a separate approval.** Reconfirm owner approval, current lifecycle and authority generation, all writer locks, and the final revocation/tombstone frontier. If live markers advanced since capture, rebase suppression and integrity decisions and revalidate. Switch only the historical read projection, through an atomic version pointer. Readers see one verified generation or a restricted response. Preserve current write ownership and all existing physical keys and adapters.
6. **Recover locally.** On interruption, resume from the last complete batch after validating capture digests and lock status. Incomplete batches are discarded by the transaction. A failed projection switch keeps the prior generation or a restricted view. If later deactivating an import, revert the read pointer only after proving no revocation or tombstone disappears. Never restore an old live database or snapshot to make a historical view readable.

| Failure or contradiction | Required result |
| --- | --- |
| Source mutates, writer resumes, snapshot/backup changes or capture checksum fails | Invalidate the capture, stop import/publication and re-capture under quiescence. Retain an owner-visible integrity disposition. |
| Missing keys, malformed/truncated rows, unverifiable stream link or conflicting record versions | Quarantine without destructive repair. Restrict dependent views and keep authority closed where evidence is needed. |
| Crash before/after commit or interrupted projection switch | Resume by batch and original source cursor, with stable IDs and no duplicated transitions or tombstones. Never dispatch historical work. |
| Newer revocation, consumed-token marker, tombstone, or terminal state appears during review | Stop publication until the newer frontier is reconciled. Never let a stale generation make an earlier permission or deleted payload available. |
| Storage unavailable, audit/suppression verification fails, or source role is ambiguous | Preserve existing safe public liveness and independently verifiable owner privacy views. Withhold dependent historical results or authorization. |

## Compatibility and acceptance criteria

The baseline reproduced **178 passed, zero failed or skipped** on Python 3.12 in an isolated checkout with local test fixtures. No historical source data was used for test setup.

Legacy codecs may project approved historical IDs, date/status labels and audit fields. Always retain namespace disambiguation and historical status. No older consumer may route a historical receipt to validation, treat a historical `ACTION_EXECUTED` label as proof of dispatch, read raw quarantined data, or expose data hidden by a current tombstone. Preserve stable current audit, consent and status response contracts. Use restricted or empty views if a legacy codec cannot express the boundary safely. Keep older writers offline during any future run and publication. Account for user-visible retention or visibility changes in the approval report.

| Area | Required later verification |
| --- | --- |
| Capture and provenance | Exercise dual roots, relocated same-stream copies, bare-ID collisions, duplicate lines, invalid encodings and authentication failures, sidecar consistency, and bounded parsing. Manifests prove source bytes unchanged by import. |
| Consent and confirmation | Test earlier/later duplicate grants, unknown revocations, conflicting aliases, zero and positive legacy expiry, stale backup, missing consumption and payload-derived grant. Confirm no imported evidence can authorize a live operation. |
| Audit and deletion | Test pending/completed tombstones, stale indexes/backup copies, private visibility, missing deletability/hold and confused version identities. Verify that deleted or quarantined data never leaks through report, text, JSONL or archive projections. |
| Lifecycle and effect graph | Validate clean and corrupt snapshots, terminal contradictions, dedup collisions, missing projection, staged-only effects, verified start with unknown result, and ambiguous pre-images. Count zero lifecycle writes or dispatch from import. |
| Interruption and compatibility | Inject crashes around every checkpoint and publication commit. Verify idempotent retry, stable IDs, no reappearance of revoked/deleted evidence, compatibility response shapes, and zero fixture connector calls. Reproduce all 178 baseline tests before approval to implement or activate. |

Approval is requested for the separate historical projection, namespaced provenance and deny-only reconciliation rules, staged publication protocol, and rollback-candidate criteria. The next architectural decision is whether the proposed evidence links are sufficient to expose each historical view. This design grants no permission to start an import.
