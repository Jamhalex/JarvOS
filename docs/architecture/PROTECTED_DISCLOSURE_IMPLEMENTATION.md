# Pass 10E.3F · Protected disclosure boundary

## Contract and selected composition

The [exact-item disclosure context](../../src/jarvos/application/temporal_disclosure.py) is an explicitly constructed, fixture-only application composition. No installed route, CLI or default runtime factory imports or selects it. The function requires a canonical `LocalEnforcementStore` with temporal validation enabled, an exact 64-hex Data Core item ID, an exact receipt, a current lifecycle state provider, an internal record reader and the existing writer-lock-shaped context manager. It adds no operation registration, permission or database column.

The stages are: (1) request admission validates the exact item identity and selects the fixture; (2) initial canonical authorization checks session, lifecycle, receipt and binding and commits its existing mandatory `data.read` audit; (3) the inert internal reader retrieves a candidate record, which is checked for exact identity and never handed to the caller yet; (4) a distinct canonical transaction obtains fresh temporal evidence and repeats the current session, lifecycle, receipt and binding checks; (5) its mandatory `data.read` audit commits; (6) the context yields the existing exact-item result shape for response handoff while the supplied writer lock remains held. Both journal rows represent authorization, not successful delivery. The second row's ID is returned as `audit_id`; no journal kind claims that a transport delivered bytes.

The writer lock is acquired before either canonical SQLite transaction, matching the existing dashboard order. Canonical transactions serialize session revocation and receipt withdrawal even when those operations do not themselves use the writer lock. The final check refuses if either change committed while internal retrieval was in progress. The fixture does not reuse the initial authorization as disclosure permission. The context is exited after the caller's handoff attempt, releasing the outer lock. [Canonical audit integration](CANONICAL_TIME_INTEGRATION.md), [Local read path](../../src/jarvos/application/local_reads.py)

## Verified refusal and containment

Deterministic fixtures verify fresh evidence at both checks, exact receipt expiry, consent withdrawal, session revocation, lifecycle restriction, missing evidence, wall regression and boot change. An internal storage exception or privacy guard refusal prevents final authorization and content handoff. A failed final journal insert prevents handoff even though the first authorization audit remains durably recorded. An identity mismatch in the retrieved record refuses. A concurrent protective operation using the same writer lock waits through handoff; direct canonical revocation or withdrawal committed before the final transaction is observed by the final check. The default composition cannot select this helper. All records are synthetic and no execution path is invoked.

## Limits and production blockers

The two `data.read` journal rows cannot distinguish a completed delivery from an attempted authorization. The context can prove that mandatory audit committed before it yielded data; it cannot prove that a caller or transport delivered, displayed or retained the bytes. The supplied reader must be internal, side-effect-free before return, and must preserve existing Data Core privacy and storage guards. The fixture tests use an inert reader and a writer-lock-shaped synchronization object; they do not qualify actual desktop, HTTP or filesystem handoff. A caller that releases the context before serialization or bypasses the supplied writer lock forfeits the lock guarantee. The current production `_read_resource` path is unchanged and retains the authorization-to-retrieval gap described in [Pass 10E.3E](CANONICAL_TIME_INTEGRATION.md).

The temporal source and prior reading remain process-local. There is no persisted frontier, independent rollback witness, qualified native clock tolerance or cross-process continuity. Production selection remains blocked pending those controls and review of a real response-handoff integration. No owner data was migrated, no host clock was changed, and neither root charter was changed.

## Verification

The approved baseline was 660 passing tests. A fresh disposable checkout matched SHA-256 hashes for **326 of 326** source and test files. Python 3.12 installed the approved build, runtime and test locks from the local wheelhouse, installed that checkout's candidate offline, and passed `pip check`. The disclosure module, canonical enforcement and test helpers all imported from the disposable checkout. Pytest collected **673 tests**. The focused disclosure, audit, session/consent and confirmation/claim suites passed **43 tests**. The complete suite passed **673 tests, zero failures and zero skips**, with 114 existing UTC deprecation warnings. The isolated environment was first on `PATH` so child fixtures used the same installed candidate. No host clock or root charter changed.

## Pass 10E.4 backlog

1. Define installation-bound, durable temporal continuity for all canonical authorization transactions, including interrupted writes, restart, reboot and concurrent processes. Do not claim independent rollback resistance from local state.
2. Refuse positive authorization when durable temporal evidence is missing, behind an established boundary or internally inconsistent. Preserve half-open expiry windows and monotonic revocation, withdrawal and consumption.
3. Qualify real protected response handoff and storage privacy checks on the approved native platform. The fixture's two audit entries are authorization evidence only; design any separate delivery evidence without treating network or UI success as certain from an audit precondition.
4. Qualify native time sources, suspend, corrections, reboot and operator-approved recovery; gate production temporal composition until platform and disclosure criteria are met.
