# Pass 10E.3B · Transaction-scoped temporal abstraction

## Implementation

`LocalEnforcementStore` accepts an optional `temporal_source` implementing the existing `TemporalSource.observe()` protocol. When absent, the established `clock=time.time` composition and transaction behavior remain unchanged. No authorization helper reads the new context in this pass.

When explicitly supplied, the store enters a `TransactionTemporalContext` only after SQLite `BEGIN IMMEDIATE` succeeds. The context captures one immutable `ClockReading`, binds it through a `ContextVar` to the active execution context, and clears it on normal return, exception, source failure or transaction rollback. It belongs to exactly one transaction, cannot be nested or reused, and raises outside its active lifetime. Other threads have isolated context values. `refresh()` explicitly requests and replaces the active reading. Source exceptions propagate and the encompassing SQLite transaction rolls back. Missing or uncertain readings remain represented exactly as supplied. The context never classifies evidence as authorization or changes the legacy clock callable.

This is a transaction observation container only. It does not yet make existing session, receipt, challenge, claim or audit helpers consume that observation. It does not yet establish temporal consistency, freshness, uncertainty disposition or a persistence frontier. Those decisions belong to Pass 10E.3C and later continuity work. [Transaction map](CANONICAL_TIME_TRANSACTION_MAP.md), [Temporal source contract](TRUSTED_TIME_CONTRACT.md)

## Inventory correction

The canonical challenge lifetime is **300 seconds**, as `_issue_challenge` stores `expires = now + 300`. The earlier time dependency inventory's 60-second value was inaccurate. The inventory now records the implementation value. The transaction map already reflected the 300-second value. No lifetime or expiry rule changed.

## Verification

Started with the verified 623-test Pass 10E.2-R baseline. A fresh disposable checkout was copied from the current working tree. SHA-256 parity passed for the temporal contract source, canonical enforcement source, both temporal test modules and the corrected inventory. The offline locked environment installed the candidate. Python resolved both `jarvos.temporal` and `jarvos.infrastructure.storage.enforcement` from that checkout's `src` directory. Pytest collected **630 tests**, comprising the 623 baseline and seven new transaction-context tests. The focused temporal contract and context tests passed **23 tests**. The full suite passed **630 tests, zero failures and zero skips**, with 114 existing deprecation warnings. `git diff --check` passed, and both root charters remain byte-for-byte unchanged. The host clock and default production composition were not changed.

## Pass 10E.3C backlog

1. Add a selected temporal source to the canonical disposable composition and consume one transaction reading consistently in authorization helpers without changing persisted formats, policy windows or legacy expiry semantics.
2. Define explicit dispositions for missing evidence, unknown uncertainty, wall regression, forward movement, elapsed inconsistency and boot change. Do not select drift tolerances without platform evidence.
3. Preserve session identity, receipt scope, lifecycle rules, revocation, withdrawal, challenge consumption and mandatory audit. Evidence uncertainty must never grant permission. Keep independently authorized protective operations available under their existing requirements.
4. Obtain a fresh observation at each transaction and at protected release boundaries that require revalidation. Do not reuse observations across transactions. Keep any observation refresh explicit and test its position relative to SQLite commit.
5. Add disposable tests for exact session, receipt, challenge and claim boundaries, source classifications during authorization, audit rollback, concurrency and release revalidation. Verify that legacy `clock` callers and production constructors preserve behavior.
6. Repeat fresh-checkout source/test hash parity, offline installation, module-origin verification, complete collection, focused and full suites, package boundaries, documentation references, `git diff --check` and charter byte comparisons. Keep persistent continuity and recovery in Pass 10E.4.
