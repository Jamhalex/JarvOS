# Architecture Pass 8C · Synthetic device enrollment and release

Pass 8C integrates the approved device trust model with the existing canonical SQLite enforcement transaction in disposable fixtures. It exposes one fixed projection of synthetic color swatches. The adapter and its fixture schema live under `tests/`. No production runtime, route, protocol registration or data source selects them. [Interoperability design](INTEROPERABILITY_DESIGN.md), [Device trust contracts](DEVICE_TRUST_CONTRACTS.md), [Synchronization design](SYNCHRONIZATION_DESIGN.md), [Implementation plan](INTEROPERABILITY_IMPLEMENTATION_PLAN.md), [Pass 8B implementation](DEVICE_TRUST_IMPLEMENTATION.md)

## Canonical boundary

The fixture acquires the existing lifecycle writer lock, then opens the enrolled-only canonical enforcement transaction. It pins the authority identity in the serialized model state and verifies that the canonical store belongs to the active disposable runtime. It uses existing canonical owner-session provenance, receipt binding, lifecycle and operation checks, and the canonical journal. This profile does not register a new governance operation. It intersects the existing read or consent rule with the explicit synthetic restrictions.

| Operation | Transaction guarantee |
| --- | --- |
| Pairing | Opening and completing pairing require a live enrolled native owner and separate exact local approvals in OPERATIONAL. Completion also verifies the candidate's exact device proof. Pending and completed states commit with their audit entries. A verified duplicate completion returns the existing enrollment with no second audit or grant. |
| Grant | A separate exact owner approval in OPERATIONAL commits the device grant and a unique mapping to a real fixture canonical receipt. The receipt binds the complete installation, device generation, context, projection, purpose and scope. It is bound to a pinned, live fixture owner session, which remains local to the authority. |
| Read | The adapter verifies current device and session proof, precise scope, grant validity, retention, current canonical receipt, lifecycle and Sanctuary. It builds the filtered result, then rechecks eligibility and clock freshness before audit. Mandatory audit, unique release bookkeeping and consumption of the request challenge commit together before the adapter returns a snapshot. |
| Withdrawal and retirement | Native owner deny-only changes use the existing consent withdrawal state rule. The fixture commits model tombstones, newly revoked linked canonical receipts and their audits atomically. Repeated denials are idempotent. Existing canonical withdrawal independently invalidates a linked receipt even if the fixture ledger has not recorded a separate deny transition. |

[Fixture adapter](../../tests/helpers/device_enrollment.py), [Canonical enforcement](ENFORCEMENT_SPECIFICATION.md)

## Projection and failure behavior

The source is bounded to 64 fixture entries and uses a fixed allowlist of two swatches. The adapter validates source shape and filters by exact context, visibility, suppression and retention before sorting or counting. The response digest covers the filtered result. A release uses a bounded five-second fixture deadline further limited by the grant, retention and session deadlines. Release references in the journal are keyed digests. The durable release table links the committed audit and request reference without storing the snapshot payload.

Canonical writer ordering defines the race outcome. A release that owns the lock first can commit before a concurrent withdrawal. Once withdrawal commits, later reads recheck current receipts and withhold the result. Audit or bookkeeping failure rolls back the release and leaves its request eligible to retry only under current checks. If the response is lost after commit, the same challenge refuses on reconnect. A new challenge requires fresh authorization. Handoff occurs after commit, so an already authorized response may still race with subsequent withdrawal.

A disconnected companion does not block canonical system revocation, owner audit, receipt inspection, withdrawal or eligible vault deletion. The independent operations run through existing local paths. The tests observed zero execution claims and used tripwires for execution and lifecycle-command reachability on the read path. [Integration tests](../../tests/integration/test_device_enrollment.py)

## Security assumptions and remaining limitations

- Native presence, companion proofs and the clock use fixture adapters. The pinned owner token never travels to the companion. The model checks the device separately and has no companion-facing owner API.
- Sanctuary checks the existing process-local flag at admission and before commit. Tests verify the change during snapshot construction. Cross-process Sanctuary serialization, authoritative time, device attestation and qualified key custody remain open.
- The in-memory transport uses a synthetic payload marker. It supplies no cryptography, secure channel, protected display, delivery guarantee or replica installation. Release revision is a fixture bookkeeping sequence. Versioned replica conflict handling, encrypted cache storage, deletion propagation and cleanup verification are outside this pass.
- Recovery exercises SQLite rollback and rebuilding the adapter over the same fixture database. An independently durable restore witness, whole-installation rollback protection and real-device recovery remain unqualified. The fixture records a clock high-water mark across modeled refusals, subject to these continuity limits.
- Production event and ontology wiring remain disabled. This pass supplies evidence for the synthetic profile only.

## Validation

- The isolated Python 3.12 baseline reproduced **512 passing tests** with zero failures or skips and 114 existing deprecation warnings.
- **20 new integration cases** cover explicit pairing, separation of grants, current consent and expiry, installation and context isolation, retirement and replacement, concurrent withdrawal, lifecycle and Sanctuary, mandatory audit failure, interrupted transactions, duplicate-safe recovery and protective paths during transport loss.
- The full isolated suite passed **532 tests** with zero failures or skips and the same 114 deprecation warnings.
- The offline wheel excluded the synthetic enrollment adapter and fixtures.
- Both root charters were verified byte-for-byte. No commit or push was made. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

**Stop for architectural approval before Pass 8D.**
