# Pass 10E.2 · Shared temporal source contract

## Purpose and boundaries

The temporal package records observations and compares successive observations. It does not authorize operations, persist a frontier, change a canonical store, or select an expiry policy. No caller may treat an observation or a `TimeAssessment` as a grant. Pass 10E.3 owns canonical integration and policy behavior. Existing authorization windows and legacy expiry comparisons are unchanged. [Time dependency inventory](TIME_DEPENDENCY_INVENTORY.md)

## Types

`ClockReading` is an immutable record containing a UTC-aware wall observation, monotonic elapsed nanoseconds, optional suspend-aware elapsed nanoseconds, opaque boot identity, availability for each source and explicit uncertainty. An available source must contain a value. An unavailable source must contain none. Durations use nonnegative integer nanoseconds. Estimated uncertainty requires an explicit bound in nanoseconds. `NONE_CLAIMED` represents only the caller's source claim. It is not proof of accuracy or independence. `UNKNOWN` and `ESTIMATED` remain explicit evidence conditions.

`TemporalSource.observe()` is the narrow read-only protocol. `DeterministicTimeSource` returns a supplied immutable sequence and refuses after exhaustion. `LinuxTemporalSource` reads wall time, monotonic time, Linux `CLOCK_BOOTTIME` when available, and the kernel boot ID when readable. Failed reads produce `UNAVAILABLE` without a fabricated value. The Linux adapter reports uncertainty as `UNKNOWN`, since it has no qualified accuracy source. [Domain contract](../../src/jarvos/temporal/contract.py), [Linux adapter](../../src/jarvos/infrastructure/temporal/linux.py)

`TimeAssessment` carries a classification and observed deltas. `assess(previous, current)` is pure. It distinguishes an initial observation, consistent progression, wall regression, unexpected forward movement, missing observations, boot identity change, elapsed inconsistency and uncertain evidence. It sets no drift tolerance. Missing boot identity across a pair is missing evidence. A changed known boot ID is a reboot boundary. Available suspend-aware elapsed duration records a suspend-inclusive measurement when that platform source exists. The evaluator does not infer a suspend event or distinguish harmless delay from clock fault when evidence cannot support that conclusion.

## Source assumptions and limits

UTC wall time describes the host's current absolute-time claim. Monotonic time measures elapsed duration within a boot according to the operating system clock. Linux `CLOCK_BOOTTIME` is sampled as suspend-aware evidence where the Python runtime and kernel expose it. `/proc` boot identity is an OS-provided identifier. None is independently rollback-resistant. A software source cannot prove that the kernel, host, hypervisor, boot identity or persisted data has not been manipulated. The Linux adapter is not selected by production authorization and does not alter host time.

The evaluator uses exact comparison to identify observed regression, negative elapsed progression and forward movement beyond the measured monotonic delta. These are classifications, not qualified judgments of acceptable drift. It intentionally has no production tolerances. Uncertain input is classified before computing temporal deltas. Missing wall or monotonic observations cannot be interpreted as continuity. Reboot evidence separates boot-local monotonic epochs and cannot be joined into a trusted cross-boot interval by this contract.

## Corrected defects

Focused tests first exposed a `TypeError` when the evaluator attempted to order absent uncertainty bounds. It now computes the maximum only from present bounds and represents no bound as `None`. The other two failures were invalid test vectors: the helper replaced missing values with `None`, so both the wall-unavailable and monotonic-unavailable cases actually satisfied the availability invariant. The vectors now deliberately pair an unavailable status with a present value. Runtime validation was retained.

## Verification

The original corrected full run reported 623 tests, but its disposable checkout had the latest temporal test file and lacked the temporal source package. Pass 10E.2-R created a fresh checkout from the current complete worktree and verified SHA-256 parity for `src/jarvos/temporal/{__init__.py,contract.py,testing.py}`, `src/jarvos/infrastructure/temporal/{__init__.py,linux.py}` and `tests/unit/test_temporal_contract.py`. The package directories and test file were present. A fresh Python 3.12 environment installed the current candidate offline. `jarvos.temporal`, `jarvos.temporal.contract` and `jarvos.infrastructure.temporal.linux` resolved from that disposable checkout's `src` tree.

The first pytest invocation omitted the checkout root from Python's import path. Existing integration tests use `from tests.helpers...`, while pytest's console entry point did not add the project root in this environment. Collection therefore produced 55 `ModuleNotFoundError: No module named 'tests'` errors after collecting 303 tests. No repository files were changed to address this. Running `python -m pytest` with both the checkout root and its `src` directory on `PYTHONPATH` resolved test helpers from the disposable checkout and application modules from its installed editable candidate. Collection found **623 tests**. The focused temporal suite passed **16 tests**. The full suite passed **623 tests, zero failures and zero skips**, with 114 existing UTC deprecation warnings. No host clock was changed.

## Pass 10E.3 requirements

1. Integrate one captured temporal observation into canonical session, receipt, confirmation and claim checks without changing persisted formats, authorization windows or legacy equality semantics absent separate review.
2. Define conservative freshness behavior for regression, forward movement, source loss, suspend/resume, process restart and reboot. Local software readings and local persisted evidence alone do not establish rollback resistance.
3. Preserve revoked and consumed canonical evidence independently of clock correction. Uncertain freshness must not revive expired or withdrawn evidence. Preserve independently valid protective operations under their existing preconditions.
4. Add deterministic injected-clock tests for exact expiry, pre-issuance, concurrent release, audit failure, restart and interrupted transactions. Keep tests separate from host clock manipulation and document unresolved causes of the Pass 9B intermittent `ACTOR_UNVERIFIED` outcomes.
5. Qualify drift and source tolerances on the named physical Ubuntu profile before selecting them. Keep durable cross-installation continuity, independent witness and restore qualification in Pass 10F.
