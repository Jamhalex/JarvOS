# Architecture Pass 8A · Read-only synchronization design

The authority produces a bounded, complete snapshot of one approved projection. A companion pulls it explicitly in the foreground and keeps at most a disposable encrypted replica. The initial slice has no deltas, peer transfer, raw event feeds, uploads, backups of replica data, or offline protected viewing. [Interoperability design](INTEROPERABILITY_DESIGN.md), [Device trust contracts](DEVICE_TRUST_CONTRACTS.md)

## Release and installation

1. Open the authenticated local channel. Request the fixed approved projection with a fresh challenge bound to the device session. The authority resolves the context, scope and purpose from canonical evidence. Treat any replica metadata as an optimization hint only.
2. Under a reviewed canonical consistency boundary, resolve the source version and validate the current device, lifecycle, policy, consent, privacy and retention. Apply suppression and deletion before selecting entries or deriving visible counts and ordering. Incomplete or uncertain sources withhold the snapshot.
3. Recheck authority at release and commit mandatory canonical audit for the exact response while serialized with deny-only changes. Only then may the authority hand the response to the authenticated transport. Attach a short, bounded release deadline at or below the earliest underlying deadline. Keep delivery and cleanup outcomes distinct from release authorization. A transfer already authorized and handed off can race with a later withdrawal.
4. Bind authenticated encrypted content to the installation and epoch, device generation, grant and context, projection/schema, source and privacy frontiers, request challenge and deadline. Use reviewed secure-channel protection in transit and qualified, separately scoped cache encryption at rest. Persist ciphertext only. The companion's enrollment key authenticates the session and cannot unlock the replica by itself. Any replica unlock material comes through a freshly authorized release for the exact snapshot and stays transient with plaintext. If a platform cannot qualify these cache boundaries, the initial view is memory-only. A restored cache supplies no authority or reusable release proof.
5. Verify exact response binding, integrity, schema and freshness before installing atomically. Incomplete delivery preserves denial and withholds any partial result. Bound snapshot size, retention and processing. Old cached content stays hidden unless current canonical verification authorizes that exact version. First-version transfers can replace the whole snapshot.

## Freshness and offline handling

Each foreground presentation requires current online canonical verification bound to that session, request and snapshot. A connection or an earlier successful read cannot authorize another presentation. Keep a short, reviewable liveness deadline on open views, stop rendering on observed disconnect, expiry, lock, backgrounding, clock uncertainty or deny, and clear transient state. A disconnect that has not yet been detected leaves a bounded exposure window. Timer and key behavior across suspension and restarts require platform qualification. No protected view opens or resumes offline, including from a valid-looking older snapshot. A companion may display neutral local status and discard its cache. It cannot mint consent, compute current canonical authority, or queue commands.

The authority offers no new release after committed revocation. Transport and display are separate boundaries. Already transmitted material, an open view before invalidation is observed, screen captures, and unmanaged copies are outside an instantaneous recall guarantee. Canonical unavailability closes protected release and leaves independently available protective operations under existing rules.

## Versions and conflicts

| Field or condition | Rule |
| --- | --- |
| Protocol and projection schema | The first profile pins exact versions. Unknown versions withhold. A later reviewed compatibility path must preserve privacy, identity and refusal semantics. |
| Snapshot ordering | Use authority epoch plus a monotonically ordered projection revision within the scoped replica. Authenticate its source and privacy frontiers and content digest. Keep an independent local high-water mark where qualification allows. A new epoch requires verified continuity or a new enrollment and empty cache. |
| Exact duplicate | Same scoped version, digest and frontier is idempotent after current authorization and fresh response verification. Duplicate delivery cannot extend expiry. |
| Same version with different content or frontier | Treat as inconsistent. Quarantine the replica, withhold and require explicit authorized reconciliation. |
| Older version, interrupted transfer or newer data | Never replace a newer accepted version with an older one. Discard incomplete transfers. Replace atomically with the authorized newer complete version after verification and cleanup of superseded material. |
| Local divergence | The companion has no edit or merge surface. Discard or quarantine altered replicas. An explicitly authorized full refresh is the only recovery. Authority-side source conflicts remain with canonical owners. |

## Revocation and deletion propagation

Canonical grant withdrawal, device removal, system revocation or a source privacy disposition first advances the applicable deny or privacy frontier. Subsequent releases incorporate the new state or refuse. Eligible deletion follows the canonical owner and retention/hold rules. The companion never decides canonical deletion eligibility. The first slice invalidates and purges the entire affected scoped replica when any included item must be suppressed, then obtains a newly authorized filtered snapshot if access remains eligible. No pre-suppression count or ordering is exposed.

Generate authenticated, idempotent cleanup directives for the affected replica, scoped by installation, device generation, cache scope and monotonic disposition revision. Use opaque scope references and include no payload or unrelated context information. Deliver and apply deny instructions before using a replica on reconnect. Process higher revisions first where applicable and reject stale or conflicting directives. A companion atomically records the deny floor and quarantines content before cleanup. Cleanup includes relevant keys, ciphertext, indexes, temporary files and other qualified derivatives. Preserve canonical tombstones and device-side deny floors across restore or force a cold, newly authorized initialization. Refuse if either side's continuity is uncertain.

Track retryable, acknowledged, verified and unknown disposition separately. An authenticated acknowledgment may support a bounded claim about the companion's processing. Completed erasure requires evidence for the exact approved copies and keys. Offline or lost devices remain outstanding. The owner can remove a pairing without the device, and removal never clears the canonical deny floor. [Canonical privacy rules](ENFORCEMENT_SPECIFICATION.md)
