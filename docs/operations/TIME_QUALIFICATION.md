# Native trusted-time qualification plan

## Scope and decision

This is a **future physical-host procedure**, not evidence of qualification. Pass 10E software tests use disposable installations and injected observations. Run this plan only after approval for a named native Ubuntu 24.04 LTS x86-64 host and its recovery setup. WSL, a software clock, and a restored local SQLite frontier cannot establish independent current time or rollback resistance. Do not activate the selected temporal composition on production entry points until the recorded evidence and architectural gate pass. [Trusted-time review](../architecture/TRUSTED_TIME_VERIFICATION.md), [Native platform plan](NATIVE_PLATFORM_QUALIFICATION.md)

## Evidence record

Record host and installation identifiers, OS and kernel builds, firmware, boot identity, Python and OpenSSL versions, storage/filesystem/mount options, time service configuration, clock source provenance, suspend policy, key custody and witness identity, and exact software artifact hashes. Use synthetic owner and data fixtures. Keep raw timestamp traces and monotonic/boottime readings with UTC units, uncertainty, test step, expected disposition, actual disposition and audit reference. Exclude credentials and personal data.

## Qualification exercises

| Exercise | Required observation and acceptance condition |
| --- | --- |
| Source accuracy and tolerance | Compare native UTC observations with an independently characterized reference over startup, idle and load. Record error bounds, resolution and source loss. Choose and review forward/regression thresholds from measured distributions before activation; no fixture constant is a production threshold. Unknown accuracy withholds positive authorization. |
| Issuance and expiry | At exact `issued_at` and `expires_at` boundaries, confirm the existing half-open window and unchanged session, receipt, challenge and claim lifetimes. A correction must not revalidate revoked, withdrawn, consumed or expired evidence. |
| Suspend and resume | Measure wall, monotonic and suspend-aware elapsed behavior across multiple suspend lengths and source disruptions. Record whether `CLOCK_BOOTTIME` and boot identity remain available. Withhold protected release if evidence is missing, divergent or uncertain under the approved policy. |
| Clock correction and reboot | In a separately authorized disposable lab, exercise backward and forward corrections, time-service interruption, process restart and reboot. Observe classification, persisted frontier, denial, journal and recovery state. Never change the host clock as part of this documentation pass. |
| Cross-process continuity | Run concurrent native processes against the same disposable installation. Verify lock ordering, sequence monotonicity, one accepted frontier per committed transaction and rollback on mandatory audit or persistence failure. Test crash and power-loss boundaries on the chosen filesystem. |
| Independent rollback witness | Place an authenticated monotonic witness outside the installation root and its backup set. Restore stale and mixed snapshots and alter/miss the witness in disposable trials. Every stale or unverifiable restore must refuse protected use. A local marker and digest alone are inadequate. |
| Durable suspension and recovery | Fault the suspension write and restart. Demonstrate a durable or independently witnessed refusal, and an explicit owner-approved recovery ceremony using current independent evidence. Recovery must not extend deadlines, regrant consent, undo revocation or silently set `ACTIVE`. |
| Protective operations | For clock, key, witness, audit and storage faults, record which existing revocation, withdrawal, privacy and audit operations remain available under their own identity and lifecycle requirements. No clock-uncertainty bypass may confer authority. |
| Protected response handoff | Exercise the real local exact-item read, serialization and TLS handoff under withdrawal, expiry, privacy denial, audit failure and connection interruption. Record authorization, retrieval, final release and delivery separately. Do not label an authorization journal row as confirmed delivery. |
| TLS validity | Check local certificate identity, installation binding, validity window and refusal when native time is uncertain. Do not introduce an insecure fallback or alter system trust stores. |

## Approval evidence and limits

Provide complete traces, failure classification, reproducible scripts and artifact hashes for each exercise. Report all failures, skips and intermittent outcomes; an isolated passing rerun does not erase an earlier failure. Security review must approve measured thresholds, witness custody, suspension durability and owner recovery, followed by architectural approval before any production composition change. Whole-installation storage continuity belongs to Pass 10F. [Continuity design](../architecture/TEMPORAL_CONTINUITY_DESIGN.md), [Key custody](../architecture/KEY_CUSTODY_CONTRACT.md), [Runtime root](../architecture/RUNTIME_ROOT_CONTRACT.md)
