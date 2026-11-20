# Architecture Pass 10A · Offline dependency foundation

Pass 10A begins M2 with a read-only inventory, a scoped Python dependency update, two isolated offline build and install runs, and deterministic clock diagnostics. Native platform qualification remains open. No host packages, real credentials, owner data, desktop runtime changes or mutable runtime-root integration were involved. [Platform inventory](PLATFORM_INVENTORY.md), [Dependency manifest](DEPENDENCY_MANIFEST.md), [Offline build procedure](../operations/OFFLINE_BUILD.md), [Production roadmap](PRODUCTION_ENGINEERING_ROADMAP.md)

## Implemented and verified

- Project metadata now admits only Python 3.12 and declares cryptography as a runtime dependency. Pytest remains a test extra. Separate build, runtime and full-test locks record exact wheels and hashes for the reviewed Linux x86-64 profile.
- Recovered approved local input bytes from the distro pip wheel and retained PyPI wheel response bodies. No artifact was downloaded. Both clean source builds and their separate install venvs ran under denied IPv4 and IPv6 sockets. Both wheels had SHA-256 `42a748f3d6849c68901d3f3f2925056a012b2891fe24e782a49540d40ec1312c` and matched byte-for-byte. The current build is `0.0.0`; the installed VERSION resource remains `0.1.1-mvp`.
- Both fresh installs resolved and ran cryptography from verified runtime inputs and passed `pip check`. From two unrelated working directories, installed console and module checks verified all seven commands and eight delegates, package fixture exclusions, and immutable VERSION, policy packs, dashboard assets, domain schemas and flow resources. Verified owner and Heartbeat help, missing-credential dashboard preflight, legacy command refusal and inert event listener refusal. Neither smoke check started a network service, created runtime state, or selected a synthetic subsystem.
- Comparing wheel contents with Pass 9B found only the dependency metadata and its RECORD entry changed. All packaged runtime code and assets matched.
- Tauri prerequisites and stale configuration are recorded. Rust/Cargo, exact npm/Cargo locks and native build closure are unavailable or unresolved. The complete signed Ubuntu package/image snapshot is also missing. The native artifact is blocked pending approved acquisition and qualification. [Desktop prerequisites](PLATFORM_INVENTORY.md#tauri-prerequisite-and-configuration-audit)

## Authentication reliability

Pass 9B recorded two intermittent `ACTOR_UNVERIFIED` outcomes at different existing fixture paths. One replaced the expected `HISTORICAL_EVENT` after an interrupted lifecycle transition. The other arose during setup of the exact-read expiry comparison before reaching the target receipt-expiry assertion. A later passing run sampled three host wall-clock regressions. Those observations establish that the host clock can regress. They do not show what time either failing check sampled. [Pass 9B validation](CONSOLIDATION_REPORT.md#validation)

The canonical enforcement store defaults to `time.time` and accepts an injected clock. Owner verification requires enrolled identity and provenance, an unrevoked session and a wall time in the half-open validity window `issued <= now < expires`. A session failure yields `ACTOR_UNVERIFIED` before the receipt or lifecycle disposition check. The lifecycle recovery fixture provisions an owner using the real clock. The exact-read comparison issues its native fixture session first and freezes a later wall-time sample for grant and read checks. A regression or forward jump can explain the observed refusal class, among other conditions. The earlier runs did not record per-check clock evidence.

Three injected-clock diagnostics inspect pre-issuance and exact session expiry, distinguish receipt expiry from session refusal, and verify revocation survives time moving backward within a validity window. They preserve existing expiry, identity and authorization semantics. A passing rerun supplies regression evidence only. Trusted-time implementation remains in Pass 10E. [Clock diagnostics](../../tests/unit/test_owner_clock_diagnostics.py), [Canonical session checks](../../src/jarvos/infrastructure/storage/enforcement.py)

## Pass 10B implementation backlog

| Order | Implementation target | Acceptance and limits |
| --- | --- | --- |
| 1 | Establish one shared installed-runtime resolver and document its source and development entry. Resolve the approved absolute root from the selected native account context. Feed the same path to active adapters through the existing compatibility parameter. | Tests using disposable homes and two unrelated working directories resolve the same root for all canonical reads, writes, locks and key paths. No new public interface, no authority selection by the renderer, and no production startup until its separate gate. |
| 2 | Remove current-directory and alternate historical defaults from the installed profile. Keep immutable packaged assets on the separate installed resource path. | Seed conflicting legacy paths and show no runtime read, write, discovery or migration touches them. Retain the existing tests and expected developer fixture behavior. |
| 3 | Add fail-closed root preflight in the installed composition and document supported failure states. Validate owner/modes, file types, traversal, root identity, and partial or conflicting state without rewriting it. | Synthetic cases cover unsafe owner and permissions, links, missing prerequisites, interrupted or partial setup, root mismatch and supported fresh-root validation. Existing credentials and live state are never silently regenerated. Bootstrap, hardware provisioning and custody changes require their own approvals. |
| 4 | Rebuild and verify the candidate from the 10A locks and record the root behavior evidence. | Offline two-install checks, 550-test regression floor plus accepted additions, no deny-to-allow change, installed refusal parity and preserved fixture/package boundaries. Stop for approval before additional milestones. |

[Runtime root contract](RUNTIME_ROOT_CONTRACT.md), [Previous milestone backlog](CONSOLIDATION_REPORT.md#pass-10-implementation-backlog)

## Validation

- The unchanged isolated baseline reproduced **550 passing tests**, with zero failures or skips and 114 existing deprecation warnings.
- The three injected-clock diagnostics passed in the focused test run.
- The first full run in the locked test venv reported **549 passed, four skipped**, with no failures. A passive observer sampled three wall-clock regressions. The test venv initially used only source PYTHONPATH. Legacy child processes that replace PYTHONPATH require the isolated source to be installed in the venv. The offline verification procedure now records that setup step. No fixture or test assertion was suppressed.
- The final full run from the locked venv with the isolated checkout installed passed **553 tests**, with zero failures or skips and 114 existing deprecation warnings. The observer sampled two wall-clock regressions. No authentication failure occurred in either 10A full run after the dependency change. The cause of the earlier 9B intermittent refusals remains unverified.
- Verified local documentation links, `git diff --check`, and byte-for-byte preservation of both root charters. No commit or push was made.

**Stop for architectural approval before Pass 10B.**
