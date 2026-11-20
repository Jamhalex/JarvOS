# Pass 10E.3D · Confirmation and claim temporal integration

## Implementation boundary

The existing `LocalEnforcementStore` temporal validation flag remains available only through an explicitly selected disposable composition. This pass makes confirmation issuance, challenge validity, Level 3 declaration, the five-second declaration delay, claim reservation expiry, and claim start deadline checks use the transaction's captured UTC observation. Each independent SQLite `BEGIN IMMEDIATE` captures its own immutable observation. The default production path continues to use the injected legacy clock callable and is unchanged by this selection.

The challenge still expires 300 seconds after issuance. A claim remains reserved for ten seconds. The challenge and claim checks retain their existing half-open boundary. Session, receipt, lifecycle and exact binding checks run in the same canonical transaction. One-time challenge consumption and claim creation commit together with the mandatory audit record. `start` is a separate transaction and rechecks session, receipt, lifecycle, claim deadline and policy using a fresh fixture observation. This pass does not activate any execution path.

## Verified invariants and limits

The fixture rejects missing or uncertain temporal evidence, boot identity changes, wall-clock regression, unexpected forward movement and elapsed inconsistency before positive admission. Durable `revoked` and `consumed` flags remain independent of clock correction. Concurrent reservations serialize through SQLite, so only one can consume a challenge. An audit write failure rolls back consumption and claim insertion.

The prior observation is process-local and does not prove continuity after restart or across separate processes. `NONE_CLAIMED` is a fixture assertion and does not prove native clock accuracy. The canonical journal still uses the legacy clock callable, so its audit timestamp can differ from the transaction observation. Audit migration and coherent audit time belong to Pass 10E.3E. The current confirmation and claim paths remain inaccessible from production temporal composition. [Transaction map](CANONICAL_TIME_TRANSACTION_MAP.md), [Session and consent integration](SESSION_CONSENT_TIME_IMPLEMENTATION.md)

## Verification

The approved Pass 10E.3C baseline was 645 passing tests. Focused tests passed after the confirmation and claim clock reads were migrated. A fresh disposable checkout matched SHA-256 hashes for the canonical enforcement module, temporal contract, new confirmation/claim tests, and preceding session/consent and temporal tests. The candidate installed using the approved offline dependency locks. Python resolved enforcement, temporal contract and repository test helpers from the disposable checkout. Pytest collected **652 tests**. The focused suite passed **29 tests**. The complete suite passed **652 tests, zero failures and zero skips**, with 114 existing UTC deprecation warnings. No intermittent failures were observed. The host clock and both root charters were left unchanged.

## Pass 10E.3E backlog

1. Migrate canonical journal timestamps to the transaction observation in the selected fixture composition. Preserve audit schema, mandatory atomicity, operation order, and legacy default behavior.
2. Verify that an audit failure rolls back confirmation consumption, claim reservation/start, consent decisions and protective dispositions. Test consistent timestamps where authorization and audit share a transaction.
3. Review the boundary between claim `start` and any later protected effect. Require fresh evidence at each actual release boundary before production activation. Keep all execution dispatch inactive here.
4. Add deterministic tests for audit clock uncertainty, concurrent writes, interrupted transactions and independently valid protective operations. Define what can be established before a persisted temporal frontier exists.
5. Repeat the fresh-checkout parity and origin checks, offline install, full collection, focused and complete regressions, documentation checks, package boundary checks, `git diff --check` and charter comparisons before requesting approval.
