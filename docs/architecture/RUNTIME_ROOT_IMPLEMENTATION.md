# Pass 10B · Canonical runtime root integration

## Installed and development profiles

Installed Python entry points share one resolver. On Linux it requires a non-root native account with matching real and effective UIDs, resolves the home from the system account database, and selects `<native account home>/.local/state/jarvos`. The installed profile ignores HOME and the working directory. It treats `OMNISYSTEM_RUNTIME_DIR` as a compatibility assertion of the exact canonical path and refuses alternative paths. Source launches retain historical development defaults and explicit absolute fixture roots. The resolver performs no initialization or historical directory discovery. [Runtime root contract](RUNTIME_ROOT_CONTRACT.md), [Shared resolver](../../src/jarvos/paths.py)

| Runtime concern | Installed binding |
| --- | --- |
| Owner identity, sessions, consent, confirmation, canonical audit and privacy | `governance/enforcement.sqlite3` under the selected root. Existing-store mode requires the canonical schema and binding key and opens the database without creation. |
| Lifecycle and secondary audit | The existing snapshot, SQLite writer lock and secondary journal stay under the same root. Lifecycle operations require the existing snapshot and lock. |
| Data Core and governed access | Existing objects, encrypted manifest, indexes, blobs and guard credentials use the selected root. Active writes require provisioned Data Core directories. |
| Governed memory and case reads | Existing receipt-bound readers use the root's derived memory log and DSAR case file. |
| Settings and session vault | Mode state, active policy selection, session preferences, encrypted vault and its key use the same private root. |
| Dashboard and key resources | The installed dashboard selects the canonical root and checks its marked key resources before TLS startup. Data Core rechecks its protected key resources at use. |
| Packaged defaults, schemas, VERSION and dashboard | Immutable resources resolve from the package independently of the working directory and mutable root. |

Protected executable paths keep their existing operation registrations and authorization gates. Base preflight precedes protected store access. Canonical audit and consent withdrawal retain their independent paths when lifecycle or Data Core resources fail. Existing event and compatibility refusals remain in effect. [Operation inventory](OPERATION_INVENTORY.md), [Release boundary](RELEASE_BOUNDARY.md)

## Read-only preflight and failure boundaries

Preflight checks the absolute account-derived path and its ancestors, native ownership, private application directories and files, expected file types, and hardlink and symlink refusal. Version 1 of `installation.json` records the UID, exact root, canonical installation-key digest and digests of the core-access token, Data Core key and TLS pair. The canonical database must already exist with its required tables, installation key and matching native principal if enrolled. A read-only SQLite identity inspection avoids sidecar creation and recovery writes. WAL-format databases and WAL/SHM sidecars refuse. The dashboard checks key fingerprints and expected credential shapes before loading the TLS pair. First enrollment additionally requires ownerless canonical evidence at genesis, an initialized lifecycle snapshot and lock, and preexisting Data Core directories. Scope-specific checks let operations refuse on their own missing prerequisites while unrelated protective operations remain available. [Preflight implementation](../../src/jarvos/infrastructure/storage/runtime_root.py)

Callers receive a refusal for absent, mismatched, unsafe or incomplete prerequisites. Preflight performs no permission repair, key generation, schema creation or recovery. The fingerprint record checks consistency among local resources under private native-account custody. Detecting coordinated substitution by the same account, mixed restore and rollback requires additional controls. Metadata checks also leave same-account concurrent path replacement outside the qualified threat model. Native Linux storage, filesystem durability, TLS trust, key custody, recovery and trusted time remain qualification work. [Production readiness matrix](PRODUCTION_READINESS_MATRIX.md)

## Verification

- The unchanged baseline passed 553 tests. The complete final suite passed 567 tests. Both runs reported 114 existing UTC deprecation warnings, zero failures and zero skips. The focused final run passed 14 root integration tests and three package-boundary tests. Four earlier focused failures came from the synthetic fixture's unmapped sandbox ancestor UID. The fixture now models root ownership for those two ancestors.
- Two independent locked, offline Python 3.12 wheel builds produced identical candidate artifacts. SHA-256 was `7400c5f54da4d9807cae3939ff196c7f8636b7b68bc1956e1abf32e5a14563a5`. Both installs passed dependency checks, all seven console commands and eight alias bindings, entry-point refusal smoke tests and resolution of the canonical root, VERSION, five policy packs, seven schemas and two dashboard pages from unrelated directories. The inert event server smoke check used a substituted listener to verify refusal behavior without opening a socket. [Offline build procedure](../operations/OFFLINE_BUILD.md)
- Disposable fixtures exercised separate installation roots, conflicting historical directories, rejection without initialization, stable root selection, guarded reads and writes, and independent protective operations. The checks used no owner data or native keys. Twenty local documentation references, `git diff --check` and byte-for-byte charter comparisons passed.

## Pass 10C approval backlog

1. Define the deliberate, local bootstrap workflow for a verified fresh native root. Refuse occupied, conflicting and partially initialized roots unless they match a specifically approved resume state. Keep historical paths outside bootstrap and recovery.
2. Establish private owner-controlled directories, canonical schema and installation binding key, genesis lifecycle snapshot and lock, and the initialized Data Core directory layout. Preserve the existing storage formats and canonical enrollment procedure.
3. Establish separate custody for the guard credential, Data Core key and local TLS pair. Define first-use TLS trust and key verification. Write the versioned installation marker last after verifying the initialized resources.
4. Specify atomic initialization and interruption recovery, including exclusive bootstrap ownership, crash boundaries and a refusal to regenerate missing resources in a completed installation. Verify that restart preserves binding and canonical evidence.
5. Exercise each creation and crash boundary using disposable fixtures and both installed builds. Demonstrate fresh readiness, repeatable recovery, refusal of unsafe and existing roots, continued access to independent protective operations, and unchanged authority and compatibility refusals. Record native platform qualifications still required before production approval.
