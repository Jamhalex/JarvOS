# Pass 10D · Native identity and enrollment

## Native account and canonical owner

The runtime path resolver and PAM adapter obtain the account through the same Linux account lookup. It requires a non-root real UID equal to the effective UID, a matching password database entry, and an absolute native home. JarvOS represents that account as `uid:<uid>`. The canonical marker binds the native UID and root to the digest of the installation key in SQLite. The single enrolled owner row lives in that database. Resolving a UID, opening the root, or verifying a key supplies no JarvOS authority on its own. [Runtime root contract](RUNTIME_ROOT_CONTRACT.md)

Existing owner commands require an interactive terminal. Native presence verification additionally requires the foreground terminal process group, refuses the SSH environment indicator, and admits only the selected native owner principal over the native channel. The adapter uses the host PAM `login` service with authentication and account approval, disallows null authentication tokens, and requires the final PAM username to match the selected account. It closes the PAM transaction after a successful start. The foreground and SSH checks are software evidence. The physical host must separately establish that the session is local and that its PAM policy requires the intended presence ceremony. [Native owner adapter](../../src/jarvos/infrastructure/auth/local_owner.py), [Native platform qualification](../operations/NATIVE_PLATFORM_QUALIFICATION.md)

## Enrollment and request admission

1. Ordinary preflight checks the initialized installation. An ownerless enrollment candidate requires the existing genesis layout and canonical evidence checks. Bootstrap alone writes no owner, consent, session or claim.
2. Deliberate enrollment requires fresh PAM approval for the exact native account. The existing SQLite transaction serializes enrollment, refuses replacement, and commits the owner row, session verifier, owner provenance and both mandatory audit records together. An interrupted transaction or failed audit cannot return a session token. A later session issuance requires the already enrolled principal and a separate verification.
3. The token is issued only after commit. Canonical request admission rechecks the local verifier, enrolled principal, owner provenance, role, validity window and revocation before applying each registered operation's lifecycle, consent and confirmation requirements. One installation cannot use another's token even if both fixtures model the same UID. Existing issuance and expiry checks retain their current clock behavior.
4. Enrollment leaves lifecycle at its exact prior snapshot. Moving from genesis toward operation requires the existing separately authorized lifecycle steps. The owner commands and operation registrations retain their existing boundaries. [Canonical store](../../src/jarvos/infrastructure/storage/enforcement.py), [Operation inventory](OPERATION_INVENTORY.md)

## Custody and TLS boundaries

Installed guard and Data Core reads identify the exact resource purpose and check the bytes they consume against the installation marker. Validation of one resource cannot satisfy another resource's identity. Canonical audit and session revocation retain their existing independent checks when unrelated Data Core material is missing. Ordinary startup performs no key generation, recovery or rotation.

Pass 10D adds a private contract for explicitly pinned local TLS and exercises it in disposable bootstrap and in-memory TLS tests. The contract verifies the installation, pinned leaf, endpoint SAN and matching private key. The candidate client must complete certificate and hostname verification and compare the negotiated leaf with the pinned one before sending protected data. Dashboard startup loads the pair before binding its listener. The desktop handoff remains a separate Pass 12 integration. [Key custody contract](KEY_CUSTODY_CONTRACT.md), [Platform qualification](../operations/NATIVE_PLATFORM_QUALIFICATION.md)

## Verification

The unchanged baseline passed 591 tests with zero failures or skips and 114 existing deprecation warnings. The first focused collection stopped on a governed memory adapter import left over from the old key loader. It was moved to the shared loader. The next focused run passed all 54 identity, bootstrap and runtime-root cases. The complete final suite passed 607 tests with zero failures or skips and the same 114 warnings. No intermittent regression failures were observed.

Two independently built and installed offline wheels were byte-identical. Candidate wheel SHA-256 was `6a9e5773e50512c12b72babe956f44cbe17460aca199ffa3ce11b49fddb0fd52`. Both installations verified all seven console commands, eight compatibility aliases, package boundaries, immutable resources, refusal smoke checks and disposable bootstrap, identity and TLS verification from unrelated directories. The PAM libraries were loaded without opening a PAM transaction. Documentation references and `git diff --check` passed. Both charters match the baseline byte-for-byte.

## Pass 10E backlog

1. Define a trusted-time interface for canonical session, receipt and confirmation windows. Inventory issuance, admission, database timestamps, audit ordering and TLS validity consumers. Preserve the current expiry boundaries and refusal semantics unless separately approved.
2. Keep wall time for absolute timestamps and validity checks, and qualify monotonic or suspend-aware elapsed evidence where applicable. Specify what can be established after rollback, forward jumps, suspend, reboot or loss of a time source. Avoid silently extending a validity window or treating a successful rerun as a diagnosis.
3. Define fail-closed behavior and observable diagnostic classifications for uncertainty. Qualify continued independent protective operations when their own prerequisites remain valid. Ensure revocation stays monotonic across time faults. Keep whole-installation restore continuity in Pass 10F.
4. Add injected-clock tests at issuance, exact expiry, rollback across issuance, simultaneous revocation, suspension and restart. Reproduce prior intermittent identity symptoms if possible and distinguish observed clock changes from established causes. Run full regressions and both offline installations before requesting approval.
5. Publish repeatable physical-host test steps and evidence requirements for the selected Ubuntu profile. Keep actual enrollment, hardware provisioning, desktop credential handoff and production release subject to their existing gates.
