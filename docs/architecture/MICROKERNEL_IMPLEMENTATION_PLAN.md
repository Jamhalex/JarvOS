# Architecture Pass 7A · Microkernel implementation plan

**Status · Proposed for architectural approval.** Pass 7A supplies design only. Treat later stages as review proposals. Each needs approval of its scope and exit criteria. Existing production entry points, operation registrations and refusal behavior define the compatibility baseline. [Microkernel design](MICROKERNEL_DESIGN.md), [Subsystem contracts](SUBSYSTEM_CONTRACTS.md), [Governance verification](ARCHITECTURE_VERIFICATION.md)

| Stage | Proposed scope | Acceptance criteria |
| --- | --- | --- |
| 7B · Pure contracts and graph validation | Add immutable manifest types, versioned Python service interfaces, typed binding requirements and a pure graph validator. Use a closed synthetic profile only. | Test deterministic dependency resolution, provider ownership and ties, duplicate and unknown IDs, invalid configuration, missing dependencies, optional absence, cycles and incompatible versions. Validate before any factory call. Verify that registry entries confer no authority and prevent import strings, discovery and dynamic loading. |
| 7C · Synthetic composition lifecycle | Implement explicit factory binding and process-local readiness, admission and shutdown using inert local fixture services. | Providers start before dependents. Shutdown and startup unwind use reverse dependency order and stop partially initialized modules safely. Test timeouts, health faults, concurrent admission/stop and stale handles. Independent protective paths remain reachable. No external activity or automatic work begins. |
| 7D · Existing read-only compatibility slice | Exercise one current scoped read through an opt-in synthetic composition, using the existing authority, storage guards and interface shapes. The candidate is a single exact Data Core item read. It uses synthetic records and no new route. | Compare current and candidate results and audits with equivalent freshly initialized fixtures. Verify owner identity, finite matching receipt, context isolation, lifecycle restrictions, expiry, audit failure, identical denial behavior and no alternate read on dependency failure. Preserve the existing production composition. |
| 7E · Synthetic projection binding and containment review | Bind the Pass 6 synthetic canonical lifecycle history through a projection-only protocol. Verify failure containment against the original paths. | Verify no raw event access or command reachability. Test changed privacy state before release, stale generation, event-store outage, dormant replay at startup and canonical withdrawal and system revocation throughout. Require architectural approval before proposing any deployment change. |

Any later cutover proposal must name the existing operation, installed entry point, reviewed composition profile and rollback boundary. Review each slice individually. Production ontology and event activation remain independently gated. Existing treatment of synthetic and historical inputs supplies no authority. [Event coordination review](EVENT_COORDINATION_IMPLEMENTATION.md), [Ontology readiness](ONTOLOGY_READINESS_REPORT.md), [Historical migration implementation](HISTORICAL_MIGRATION_IMPLEMENTATION.md)

## Verification and compatibility gates

| Area | Evidence required before moving a slice |
| --- | --- |
| Package and composition | Assert inward domain and governance dependencies, no business implementation imports from the kernel, and concrete wiring only from reviewed roots. Build the wheel offline, check existing CLI/module entry points and package assets, and verify installed paths cannot select synthetic fixtures or load arbitrary modules. |
| Governance and privacy | Compare decisions, audit commitments and result shapes for current and candidate profiles using independent synthetic fixture stores. Exercise forged identities, unknown operations, exact scope, revoked or expired consent, audit failure, lifecycle transitions and terminal privacy rights. Run mutating scenarios once per isolated fixture to avoid replay or a second effect. |
| Lifecycle and failure | Inject startup failures at each dependency boundary, partial initialization, health faults, contention, stop failures and stale or concurrently acquired handles. Check closed admission and deterministic cleanup order. An optional subsystem or event outage must preserve independent verified audit, withdrawal, system revocation and approved deletion. |
| Projection safety | Test canonical source and witness faults, projection freshness and consent races, context separation, withheld pagination and diagnostic redaction. Verify that manifest claims, cached handles, historical records and replay grant no authority and invoke no commands or effects. |
| Operational parity | Run the full suite at each approved stage. Preserve dashboard route restrictions, native session and evidence requirements, CLI exit codes, compatibility launchers and existing installed-package refusals. Include operation inventory and known limitations in the stage report. |

## Cutover and recovery boundaries

A future review may consider an opt-in approved composition for a single compatible slice. Keep one active canonical authority and one writer for each protected store. Compare behavior in separate synthetic runs and prevent dual effects against a shared runtime. Require a reviewed way to withdraw the optional binding and fall back to the existing composition at a verified process boundary. Reverify durable state, running claims, policy and privacy before reopening. A configuration fallback never rewinds receipts, tombstones, audit history, backups or lifecycle. Treat an ambiguous outcome as uncertain and use only existing canonical reconciliation.

Platform-specific isolation, multi-process services, automatic restarts, dynamic plugins, autonomous execution and external execution are outside the proposed stages. A later proposal involving any of these requires separate approval.

## Pass 7A validation

The unchanged baseline reproduced **381 passed, 0 failed, 0 skipped** in an isolated Python 3.12 copy. It reported 114 existing deprecation warnings. Integration fixtures used local loopback. This pass adds the three design documents only. Existing production source, tests and both root charters were preserved. Nothing was committed or pushed.

**Stop for architectural approval before implementing Pass 7B.**
