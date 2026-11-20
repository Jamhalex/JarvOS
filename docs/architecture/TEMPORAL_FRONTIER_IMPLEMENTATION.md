# Pass 10E.4B · Disposable temporal frontier persistence

## Scope and authority

This pass adds an explicit repository for disposable canonical SQLite installations. No production launcher, route or default `LocalEnforcementStore` constructor selects it. The store's `_SCHEMA` and all authorization consumers remain unchanged. The repository stores evidence and technical dispositions; it has no permission-granting or recovery method. [Approved design](TEMPORAL_CONTINUITY_DESIGN.md), [Temporal source contract](TRUSTED_TIME_CONTRACT.md), [Canonical time integration](CANONICAL_TIME_INTEGRATION.md)

## Exact schema and encoding

Only `TemporalFrontierRepository.initialize_fresh()` creates the following table, inside an already admitted canonical `BEGIN IMMEDIATE` transaction:

```sql
CREATE TABLE temporal_frontier (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    payload TEXT NOT NULL
)
```

The single row has `id=1`. `payload` is UTF-8 JSON generated with sorted keys, ASCII escapes and compact separators; decoding rejects any noncanonical serialization, duplicate fields, unknown fields or unknown enum values. Its exact top-level keys are `version`, `installation_binding`, `accepted_sequence`, `observation`, `disposition`, `reason` and `recovery_reference`. The observation keys are `wall_utc_ns`, `monotonic_ns`, `suspend_aware_ns`, `boot_identity`, `wall_status`, `monotonic_status`, `suspend_status`, `boot_status`, `uncertainty` and `uncertainty_ns`. UTC wall time is stored as integer nanoseconds exactly derived from Python's microsecond-resolution `datetime`; decoding rejects non-microsecond representable values. Elapsed observations and uncertainty bounds use integer nanoseconds. A missing suspend-aware source remains `null` with `unavailable` status. No float timestamp or invented source value is stored.

`FrontierRecord` and `InstallationBinding` are frozen typed records. Version 1, a lowercase 64-hex SHA-256 installation-key digest, a positive signed 64-bit accepted sequence and a complete explicit accepted wall/monotonic/boot observation with `NONE_CLAIMED` fixture uncertainty are required. `NONE_CLAIMED` is a source assertion, not proof of clock accuracy. `ACTIVE` carries no reason or recovery reference; `SUSPENDED` requires a typed reason; `RECOVERY_PENDING` additionally requires an exact 32-hex opaque reference. Transitions are only `ACTIVE → SUSPENDED → RECOVERY_PENDING`. There is no automatic or repository-level path back to `ACTIVE`. [Record contract](../../src/jarvos/temporal/frontier.py), [Repository](../../src/jarvos/infrastructure/storage/temporal_frontier.py)

## Transaction and installation behavior

Every repository call requires the caller's open canonical SQLite transaction. The repository checks the exact single `installation_key` row and matches its SHA-256 digest to the supplied typed binding. Initialization additionally requires no existing frontier object and no owner, session, receipt, challenge, claim, privacy, journal or lifecycle-disposition records. It does not silently initialize a populated root, repair a malformed table or replace missing key material. The caller must independently validate the installation marker, root and UID; this fixture repository verifies the canonical key binding but is **not** a substitute for installed preflight.

`load()` refuses absent, ambiguous, malformed, unsupported-version or differently bound state. `stage_accept()` requires the caller's exact current `FrontierRecord`, an `ACTIVE` disposition and room for one more sequence number. It stages one caller-approved observation by compare-and-swap on the stored payload. The repository deliberately does not classify temporal progression; that policy belongs to 10E.4C. `stage_disposition()` preserves the accepted sequence and observation while staging only the two fail-closed transitions. Both methods participate in the caller's transaction. SQLite rollback, interrupted initialization, audit-insert failure or frontier persistence failure leaves the prior committed row unchanged. `BEGIN IMMEDIATE` serializes independent connections; each caller must reload after admission. No process-local cached record is authoritative.

## Verification

The approved baseline was 673 passing tests. A fresh disposable checkout matched SHA-256 hashes for **329 of 329** source and test files. Python 3.12 installed the approved build, runtime and test locks from the local wheelhouse, installed that checkout's candidate offline, and passed `pip check`. The frontier contract, repository and test module imported from the disposable checkout. Pytest collected **694 tests**. The focused frontier and temporal contract suites passed **37 tests** (21 new frontier tests and 16 existing temporal tests). The complete suite passed **694 tests, zero failures and zero skips**, with 114 existing UTC deprecation warnings. The isolated environment was first on `PATH` so child fixtures used the same candidate. No host clock was changed.

## Limits and Pass 10E.4C requirements

The repository is an explicit disposable fixture API, and the default production schema still lacks `temporal_frontier`. It does not read a platform source, compare adjacent observations, authorize a session or protected read, verify a native marker, implement a recovery ceremony, witness rollback independently or prove delivery. A malicious restore of the database and marker together can restore an old locally consistent row. Native time and independent witness qualification remain required. [Disclosure boundary](PROTECTED_DISCLOSURE_IMPLEMENTATION.md), [Runtime root contract](RUNTIME_ROOT_CONTRACT.md)

Pass 10E.4C must: (1) select this repository only in an explicit disposable canonical composition; (2) bind the marker and root to the canonical key before use; (3) compare a fresh source observation with the committed record inside each admitted transaction, stage advancement only for allowed classifications and commit it with existing audit; (4) fail closed on source loss, reboot, regression, mismatch, missing row and interrupted persistence without reviving revoked or consumed evidence; (5) exercise independent processes, concurrent writes, restart, rollback, recovery dispositions and protected disclosure with injected clocks; and (6) retain default production behavior and all current half-open validity windows. No automatic return to `ACTIVE` or production activation is authorized by this pass.
