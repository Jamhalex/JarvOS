# Pass 10C · Safe installation bootstrap

## Composition and authority

The private `FixtureBootstrap` composition requires an explicit owner-private disposable Linux workspace and a caller-held 32-byte recovery key. The wheel contains the implementation for installed-package verification. No production launcher imports or selects it. Installation readiness reports `UNINITIALIZED`, `INITIALIZING`, `INITIALIZED`, `INCOMPLETE`, or `CONFLICTED`. These states are independent of the canonical lifecycle. Bootstrap creates a canonical `INIT` snapshot and an ownerless SQLite store containing its installation binding key and empty authority tables. Existing owner enrollment, operation registrations, approvals and canonical protective paths remain governed by their existing rules. [Operation inventory](OPERATION_INVENTORY.md), [Installation procedure](../operations/INSTALLATION.md)

## Transaction and verification

A nonblocking exclusive workspace lock coordinates initializers. A fresh run refuses any visible destination or existing stage. It creates private staging on the same filesystem and reuses the canonical enforcement store, lifecycle genesis builder, Data Core AES key generation and RSA/X.509 TLS primitives. The stage contains the governance DB, complete genesis snapshot, initialized SQLite writer lock, Data Core directories, guard token, encryption key and matching localhost TLS pair.

The stage is verified using the same installation validator as ordinary preflight, with an explicit fixture path policy and the intended final path bound into the candidate marker. Verification checks native UID binding, private resources, canonical evidence, genesis, required directories, lock integrity and TLS key/certificate consistency. The version 1 installation marker is written after those prerequisites pass. Synced staged files and directories are sealed with HMAC-SHA-256 over the expected exact inventory, UID, destination and file digests. The caller retains the HMAC key separately. The seal carries no canonical permission and remains a fixture-only receipt.

The visible completion boundary is a no-replace atomic rename within the workspace followed by a directory sync. A competing destination, even an empty directory, causes refusal. The final marker and all prerequisites become visible together. Before that boundary, explicit recovery can publish a fully sealed stage after revalidation. Unsealed, damaged or conflicting state stays in place. After publication, even a lost caller acknowledgement does not authorize another initialization. Ordinary startup uses read-only preflight and never resumes a stage. [Runtime root contract](RUNTIME_ROOT_CONTRACT.md), [Recovery procedure](../operations/INSTALLATION_RECOVERY.md)

## Version and distribution

Root `VERSION` remains `0.1.1-mvp`. Setuptools checks the Python declaration against the PEP 440 spelling `0.1.1+mvp` and checks Tauri npm, Tauri configuration, Rust crate, shared UI and distribution manifest declarations against the root product version. The candidate wheel carries root VERSION and the distribution manifest as immutable resources. Both were checked against installed metadata. Build checks run offline before wheel construction. Target release version `0.1.0`, historical Electron/browser versions, old-shaped Tauri configuration, missing desktop dependency locks and native bundle qualification remain separate from this alignment. No candidate is designated a production release. [Release boundary](RELEASE_BOUNDARY.md), [Dependency manifest](DEPENDENCY_MANIFEST.md)

## Verification

- The unchanged baseline passed 567 tests. The complete final suite passed 591 tests, including 24 new bootstrap and metadata cases. Both runs had zero failures, zero skips and 114 existing UTC deprecation warnings. No intermittent test failures were observed.
- Two independent offline builds and installs using the Pass 10A locks produced byte-identical wheels with SHA-256 `c50c99e98347031eb8ed0d3c32c6f27a853e74c90d7a6af4d8660bccb82589e7`. From unrelated working directories, both verified the seven console entry points, eight module aliases, refusal smoke checks, package boundaries, dependency availability, immutable resources and explicit bootstrap recovery using the installed package. The intentionally mismatched UI declaration refused during build.
- The first verification attempt completed one install and then stopped when its source archive encountered a concurrently changing test scratch directory. The corrected verification used only the declared source inputs. Both root charters match the baseline byte-for-byte. Local documentation references and `git diff --check` passed.

## Limits and Pass 10D backlog

The disposable composition assumes an owner-controlled workspace with Linux advisory locking, no-replace rename and directory sync support. Fault tests exercise software interruption boundaries. They leave power-loss durability, hostile same-account filesystem mutation, cryptographic rollback resistance and native credential custody unqualified. The fixture certificate is short-lived and self-signed. No trust store changes occur. The recovery seal authenticates the staged tree to the fixture holder and carries no independent rollback witness.

1. Qualify native Ubuntu 24.04 Linux ownership, filesystem and mount behavior, durable lookup and commit behavior, and rejection of unsafe or unsupported locations. Exercise crash/power-loss boundaries under approved disposable native qualification.
2. Approve the native initialization interface and authorization ceremony separately. Keep install, initialization, enrollment and launch independent. Establish an auditable operation and recovery procedure before any public entry point is considered.
3. Define custody and lifecycle for installation binding, guard and encryption material, plus local TLS identity and first-use trust. Qualify purpose separation, permissions, backup/restore, replacement and failure handling using approved native test credentials. Keep hardware provisioning gated on approval.
4. Define how native recovery authenticates interrupted initialization across restart and rejects stale or mixed restores. Establish criteria for suspect roots, preserve canonical denial and privacy evidence, and exercise missing-resource refusal without regeneration.
5. Repeat installed, canonical protective-operation and refusal regression tests against the qualified workflow. Gate actual owner enrollment, trusted-time work, desktop integration and release publication separately.
