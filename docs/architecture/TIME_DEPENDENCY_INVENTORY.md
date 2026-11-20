# Pass 10E.1 · Time dependency inventory

## Baseline

The approved offline Python 3.12 environment at `/tmp/jarvos-10d-final.HHKIbH` completed the baseline suite with **607 passed, zero failed, zero skipped** in 53.20 seconds. It reported 114 existing deprecation warnings, all from `datetime.utcnow()` in canonical audit and policy timestamps. The suite ran in an isolated Pass 10D checkout with the existing test environment and disposable pytest directory. No host clock was changed.

## Active runtime time consumers

| Consumer | Clock and purpose | Injection and coverage |
| --- | --- | --- |
| Canonical owner sessions | `LocalEnforcementStore.clock`, default `time.time`. Writes issuance, expiry and audit epoch seconds. Admission is `issued <= now < expires`; revoked sessions refuse independently of time. Session lifetime is 300 seconds. | Injected callable supports deterministic tests. `test_owner_clock_diagnostics.py` covers pre-issuance, exact expiry, just-before expiry and revocation after clock regression. Production authorization and owner/session tests cover identity and expiry behavior. |
| Canonical consent receipts | Same store clock. Grants require `now < expires`; admission requires `issued <= now < expires`, with expiry distinguished as `CONSENT_EXPIRED`. Session validity is evaluated first. | Same injection. Diagnostics distinguish receipt expiry from session refusal. Existing receipt tests cover revocation, scope and consent. |
| Confirmation challenges | Same store clock. Challenges have issued/expiry timestamps, a **300 second** validity window (`expires = now + 300` in `_issue_challenge`), declaration timestamp and one-time consumed flag. Level 3 requires a five-second difference between declaration and confirmation. Claims have a ten-second deadline. Comparisons use `issued <= now < expires`; reserved claims refuse once `now >= expires`. | Same injection through enforcement store. Existing tests cover confirmation, replay and expiry. There is no separate monotonic or suspend-aware timer. |
| Canonical audit | Same store clock for SQLite journal creation; ordering uses transaction/database sequence and identifiers as well as timestamps. Secondary JSONL audit uses `datetime.utcnow()` rendered with a `Z` suffix. | Canonical audit timestamps inherit store injection. Secondary journal writer has no injected clock. Tests verify records and mandatory audit rollback, not wall-clock accuracy. |
| Lifecycle persistence | Snapshot `updated_at` uses `datetime.now(timezone.utc)`; lifecycle revision and canonical transaction order establish transition sequence. | No clock injection for snapshot timestamp. Lifecycle tests cover revisions, interruption and ordering, not temporal continuity. |
| Policy and diagnostic timestamps | Policy timestamp uses naive `datetime.utcnow()`. Dashboard/API status timestamps and owner/heartbeat records use UTC-aware wall-clock values. | No shared injected clock. These are descriptive observations, not current canonical admission inputs. |
| Local TLS | Certificate validity uses wall-clock validation performed by the TLS stack. Pass 10C fixture certificates are generated with a short validity interval. | No injected TLS clock in current runtime. TLS fixture tests validate identity and certificate pairing, not system-time trust or rollback. |
| Session vault | Vault records store UTC `created_at`/`last_used` values and an ISO `expires_at`. Loading refuses when `datetime.now(UTC) > expires_at`. | No clock injection. This storage is a legacy connector credential vault and is separate from canonical owner-session validity. |

## Other time-bearing code

The following runtime modules stamp UTC wall-clock fields or derive local expiry-like dates, but are not active canonical authorization inputs in the supported operation profile: consent ledger compatibility storage, DSAR local case timestamps, records ingestion timestamp, memory log timestamp, mode state, reputation, interventions, immune state and triggers, Heartbeat state, Airlock plans, and ownership observations. Their timestamp creation has no shared injected clock. Any policy interpretation of those values requires its own operation and release-boundary review.

The synthetic event replay coordinator accepts `clock=monotonic` for process-local elapsed ordering. Ontology SQLite accepts an injected clock for synthetic coordination. Neither establishes production trusted time or is selected by production composition. Synthetic microkernel, event, ontology and interoperability paths remain disabled. Desktop/browser timeout code and examples are outside the active installed runtime profile.

## Time meanings and current semantics

- **Wall-clock time** is used for persisted absolute epochs, ISO timestamps, consent retention deadlines, sessions, confirmations, claims and certificate validity. It represents an observation from the host clock. The code has no persistent uncertainty interval, source-quality record or rollback-resistant clock.
- **Elapsed time** is used for the five-second Level 3 delay and 10/60/300-second validity windows by subtracting or comparing wall-clock samples. These are not monotonic elapsed-time measurements in canonical enforcement.
- **Event ordering** comes from canonical SQLite transaction serialization, revisions, consumed flags, revocation flags and journal insertion, rather than timestamp order alone.
- **Authorization freshness** is currently decided by the host wall clock and durable revoked/consumed state. A backward correction can make an unrevoked expired timestamp compare valid again. A persisted revocation or consumed flag remains effective across that correction.
- **Suspend, restart and boot identity** have no canonical persisted representation. A process-local monotonic sample would not survive restart, and ordinary monotonic clocks may differ in suspend handling across platform APIs.

Session expiry follows the preserved half-open rule `issued_at <= now < expires_at`. Consent and confirmation expiry use their existing comparisons in the relevant code. In particular, legacy `ConsentRegistry` and `ConfirmationManager` expire only when `now > expires_at`, so equality is currently accepted there. The canonical store's receipt check uses a half-open window. This inventory records those differences without changing behavior.

## Clock injection and diagnostic coverage

The active canonical injection point is `LocalEnforcementStore(..., clock=...)`, defaulted to `time.time`. It controls owner session issuance/admission, receipt creation/admission, confirmation challenges, claims, revocation timestamps and canonical journal timestamps. Tests inject a mutable scalar clock, including `tests/unit/test_owner_clock_diagnostics.py`. The consent registry and confirmation manager in the governance kernel call `time.time()` directly. Lifecycle and the other wall-clock writers call `datetime.now()` or `utcnow()` directly. Vault expiry also calls UTC wall time directly. The injectable ontology and event replay clocks are confined to synthetic adapters.

## Pass 9B authentication reliability evidence

Pass 9B recorded two intermittent `ACTOR_UNVERIFIED` outcomes. One appeared where a lifecycle recovery test expected `HISTORICAL_EVENT` after an interrupted transition. The other arose in exact-read setup before the intended receipt-expiry assertion. Separate passive observations later sampled three host wall-clock regressions. The final Pass 10A run sampled two more regressions and had no authentication failure. No per-check timestamp was recorded during either 9B refusal. Therefore clock movement is a plausible cause, not an established diagnosis. Identity, fixture sequencing or another session-precondition difference also remains possible. The current 607-test reproduction passed and does not diagnose those historical events. [Pass 10A evidence](PLATFORM_FOUNDATION_IMPLEMENTATION.md#authentication-reliability)

## Pass 10E.2 implementation backlog

1. Define an injectable temporal source contract containing UTC wall observation, monotonic elapsed observation, suspend-aware elapsed evidence when the platform provides it, boot identity, observation uncertainty and source status. Keep raw host time observations distinguishable from verified freshness.
2. Preserve current persisted formats, policy windows and refusal semantics during integration. Keep the canonical half-open session and receipt boundaries, and explicitly retain or separately review the legacy kernel equality behavior. Do not silently convert stored wall timestamps into elapsed deadlines.
3. Route canonical session, receipt, confirmation and claim checks through one captured temporal observation per authorization transaction. Retain durable revocation, consumed and audit ordering as independent monotonic facts. If observation consistency or freshness cannot be established, refuse positive authorization while preserving independently valid protective operations.
4. Specify process restart, reboot, suspend/resume, wall-clock regression/forward jump and missing-evidence behavior. Local persisted evidence alone cannot prove rollback resistance. Leave independent hardware witness and whole-installation continuity for Pass 10F.
5. Add deterministic multi-process and interruption tests for issuance/expiry edges, receipts, confirmation consumption, claim deadlines, audit failure, clock uncertainty, suspend/reboot simulations and recovery. Add bounded diagnostics around authentication failures without recording secrets. Do not claim a cause for the 9B outcomes absent direct evidence.
6. Repeat the 607-test baseline, full regression suite, two locked offline builds/installs, seven CLI and eight alias checks, package-boundary checks, documentation references, `git diff --check` and byte comparisons of both charters. Update the native qualification procedure with measurable time-source and suspend/reboot evidence before requesting Pass 10E.2 approval.
