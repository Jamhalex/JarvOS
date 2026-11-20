# Pass 10E.3C · Session and consent temporal integration

## Composition boundary

`LocalEnforcementStore` accepts the previously approved optional `temporal_source`. This pass adds `temporal_validation=True` for an explicitly selected disposable fixture composition. The flag requires a source. Production constructors omit it, so their existing `clock=time.time` behavior remains the default. The optional source without validation retains the Pass 10E.3B observation-container behavior. No installed entry point selects the validating composition.

After `BEGIN IMMEDIATE`, a validating fixture captures one immutable `ClockReading` for the transaction. Session issuance, owner-session issuance, session admission, receipt issuance and receipt validation consume that reading's UTC timestamp through `_authorization_now()`. Session and receipt checks in the same transaction therefore see the same time. The 300-second session lifetime and half-open `issued <= now < expires` checks are unchanged. Receipt scope, purpose, session binding, lifecycle rules and finite caller-supplied expiry remain the canonical checks. Legacy default composition continues to call its injected wall clock.

The fixture rejects missing wall, monotonic or boot evidence and any observation whose uncertainty is not `NONE_CLAIMED`. It compares successive local readings and accepts only an initial reading or consistent progression. Wall regression, unexpected forward movement, negative elapsed movement and boot identity change refuse the fixture transaction. These are software classifications; `NONE_CLAIMED` is a fixture assertion, not a proof of independent accuracy. There is no configured drift tolerance, automatic recovery or persisted temporal frontier. The in-memory prior reading belongs to one store instance and cannot prove continuity across processes, restart or restore.

## Authorization and mixed-clock boundary

Canonical identity, owner provenance, session revocation, receipt withdrawal and mandatory audit remain enforced by the existing SQLite transaction. A revoked session and withdrawn receipt are represented by durable flags, so a later clock correction cannot clear them. An uncertain observation refuses the validating transaction before positive authorization. Protective operations retain their existing independent requirements when supplied with valid fixture evidence.

Confirmation challenges, claim reservations and starts, and canonical journal timestamps still use `self.clock()`. In the validating fixture they may therefore observe a different wall-clock value from session and receipt checks in the same transaction. This mixed behavior is an explicit remaining limitation and cannot be used for protected production release. Their migration, including fresh release checks and audit timestamp coherence, is the Pass 10E.3D boundary. Legacy kernel expiry comparisons are unchanged. [Transaction map](CANONICAL_TIME_TRANSACTION_MAP.md), [Temporal contract](TRUSTED_TIME_CONTRACT.md)

## Verification

The approved baseline was 630 passing tests. One initial focused collection failed because an `ESTIMATED` synthetic observation omitted the contract-required uncertainty bound. The fixture now supplies a deterministic bound of 1,000,000 nanoseconds; runtime validation was unchanged. Subsequent focused failures exposed incorrect synthetic boundary inputs and the need to keep the Pass 10E.3B optional source behavior when validation is not selected. Those fixtures and the explicit validation switch were corrected. No authorization lifetime was changed.

A fresh disposable checkout copied the complete working tree. SHA-256 parity passed for canonical enforcement, the temporal contract, the session/consent integration tests and both earlier temporal test modules. The candidate installed using the approved offline dependency locks. Python resolved the temporal contract, enforcement module and `tests` package from the checkout. Pytest collected **645 tests**. The focused suite passed **38 tests**. The full suite passed **645 tests, zero failures and zero skips**, with 114 existing UTC deprecation warnings. No intermittent failures were observed.

## Pass 10E.3D backlog

1. Integrate confirmation challenge issuance, declaration and validity, one-time consumption, claim reserve/start deadlines and canonical journal timestamps with transaction-scoped readings. Preserve all existing windows, ordering, policy checks and audit atomicity.
2. Revalidate freshness at each protected release or claim start. Record the boundary between a canonical start disposition and any downstream external effect. Keep production composition unselected until native qualification.
3. Add deterministic tests for challenge and claim exact boundaries, level 3 delay, expired/consumed confirmation, concurrent reservation, audit rollback, and uncertainty between reservation and release.
4. Verify independent protective operations under their existing identity and lifecycle requirements. Retain the current in-memory continuity limitation; persistent frontier, cross-process/reboot recovery and independent witness remain later work.
5. Repeat fresh-checkout source and test hash parity, offline installation, module-origin checks, complete collection, focused and full regressions, documentation links, package boundaries, `git diff --check` and charter byte comparisons.
