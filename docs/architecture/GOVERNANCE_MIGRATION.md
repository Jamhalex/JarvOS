# Architecture Pass 4B · Governance and lifecycle migration

This implementation follows the compatibility stages of the [governance design](GOVERNANCE_DESIGN.md), [lifecycle design](LIFECYCLE_DESIGN.md), [consolidation plan](RUNTIME_CONSOLIDATION_PLAN.md) and [state machine contract](state_machine_contract.md). Stage 4 enforcement is pending separate approval.

## Implementation summary

- The governance service accepts typed requests for registered policy families and returns a correlated decision with outcome, reason code, explanation and optional legacy audit ID. Compatibility adapters preserve existing dictionaries, bus payloads, permission exceptions and CLI/API response formats. Unknown policy families and unavailable required evaluation inputs refuse. Compatibility policy inputs still come from the originating use case.
- Governance owns the persistence contracts. Runtime JSONL consent has a local adapter behind the original imports. The confirmation and data consent registries accept an injected JSON map store and keep their existing formats, clocks, channels and locations. Their map writes use atomic replacement. Lifecycle composition supplies a local writer, audit append/tail and the existing guarded transition projection. The execution claim port remains inactive.
- The lifecycle adapter serializes mutations across composed instances and local processes with a SQLite writer lock next to the legacy snapshot. The snapshot remains JSON and is atomically replaced. A committed revision includes replay, staged effects and the audit intent. The next writer repairs a pending projection before proceeding. A composed read refuses while the intent is pending. Readers project status, effects and audit using policy from fresh lifecycle state. Cached event replay reconstructs the event's original result without regenerating effects.
- Projection retains the existing core-access check, encrypted items and manifest and index formats. A retry uses the same record ID and completes missing projection entries. No background consumer dispatches staged effects.

```mermaid
flowchart LR
    UI[CLI, dashboard and event API] --> A[Use cases and compatibility adapters]
    A --> G[Governance service]
    G --> P[Legacy policy families]
    A --> L[Lifecycle authority]
    L --> G
    L --> LP[Lifecycle and audit ports]
    P --> EP[Consent, confirmation and policy inputs]
    S[Local infrastructure] -. implements .-> LP
    S -. implements .-> EP
    A --> E[Existing guarded executors]
```

## Baseline and operation inventory

Python 3.12 with the Pass 3 virtual environment on `PATH` reproduced **143 passed, 0 failed, 0 skipped** before edits. Dashboard integration uses loopback HTTP/TLS fixtures and mock automation. External services stayed inactive.

| Entry points | Migrated authority | Existing compatibility checks and limits |
| --- | --- | --- |
| Event API `POST /event`, legacy event CLI and ActionGate | Final constitutional authorization uses the common boundary. Confirmation and data receipts use the injected legacy map adapter. | Event schemas, Sanctuary, resonance, channel matrices, receipt requirements and challenge sequencing remain in ActionGate. `GET /state`, `/events`, and `/audit` retain their local legacy projections. |
| Dashboard status, effects and audit under `/api/`; Agent Smith lifecycle proposals | Composed lifecycle writer, fresh snapshot policy decisions and owned status projection. | Transition catalog, legacy actor/consent envelope, rollback and stored effects remain compatible. Dashboard rendering continues to supply existing response fields. |
| Heartbeat CLI and registered local actions | Shared privilege and event policy, JSONL consent lookup and grant. | Input classification, handler preflight, turn state, dual audit and filesystem sandbox stay in the existing orchestration and adapters. |
| Dashboard `/jarvos/action`, `/mode`, query CLI exports/templates | Common action authorization with existing mode, role, consent and confidence logic. | Fixed operation dispatch and actions-enabled configuration remain at entry points. |
| Dashboard `/jarvos/query` and query CLI | Existing source rule now uses common authorization. | Source is a compatibility label. Data Core access and storage token remain independent. |
| Agent Smith CLI and `/agent/submit-event`, folder/archive import, negotiation and DSAR | Common event policy, folder policy including mode/scope rules, and JSONL consent access. | Intake keeps ownership calculation and event routing. Local inventory, guarded vault copy, draft DSAR and artifact persistence retain their existing boundaries. |
| Dashboard and CLI Airlock draft, preview, approve, execute, cancel and plan reads | Shared approve and execute policy, target allowlist decision and automation execute preflight. | Plan progression and dispatch remain in application. Capability, token text, role, allowlist, risk, session and submit constraints remain in effect. |
| Dashboard consent API, twin/memory reads and analysis/build routes | Common receipt status decisions and compatibility consent grant/revoke methods. | Each route keeps its prior distinction between optional and required receipts. Memory/reputation/intervention and twin feature policies remain route-specific. |
| Dashboard `/audit` and `DELETE /audit/{id}` | Deletability uses the common authorization result. | Listing and deletion remain on legacy JSONL projections. The route retains transport guards and existing missing-record handling. |

## Remaining compatibility paths

| Path | Why it remains and what cutover needs |
| --- | --- |
| Event API transport and arbitrary event names, ActionGate challenge issuance and confirmation consumption | The HTTP bus still accepts legacy names and payload metadata. The legacy gate still owns channel checks, the delay, and its in-memory token/receipt cache. Reserved outcome publication and trusted channel identity require approval before enforcement. |
| Dashboard local health/static/model routes, policy and session settings, session and reputation deletion, memory writes and immune administration | These use the existing loopback/TLS check and route-specific validation. Several lack operation-level user evidence. Add fixed operation registrations with approved authority before routing them through executable claims. |
| Direct audit/consent list and old audit writers | JSONL, legacy text, and lifecycle transition records remain distinct physical formats. Several writers and audit readers use different default runtime roots. Per-operation audit already in place remains mandatory where it was mandatory. Canonical timestamp/ID rollout, deletion atomicity and a common writer require additional work. |
| Low-level direct callers | Direct kernel policy functions remain available as compatibility evaluators. A caller constructing bare `StateMachinePorts` retains the traditional load/write protocol. Production composition uses the serialized adapter. Data Core and local connector/handler checks still enforce their existing defense-in-depth restrictions. |
| Evidence and effect persistence | The JSON map adapters preserve cache and load/save semantics. They do not provide cross-process compare-and-consume. Airlock still uses its existing plan store. An execution claim cannot currently be issued. |

## Proposed enforcement changes for review

| Current behavior or conflict | Proposed Stage 4 decision |
| --- | --- |
| Loopback, event payload actor context, channel strings, role and source labels can be treated as authority by legacy rules. | Establish verified local user, agent and internal contexts. Restrict public publication of reserved outcome events. Define migration for dashboard, desktop, browser, CLI and headless callers. |
| Lifecycle state policy applies only where currently invoked. A broad default `INIT` overlay could block existing bootstrap and ordinary local commands. | Approve an operation-by-phase matrix for onboarding, diagnostics, reads, writes and dispatch. Preserve human pause/resume and all permitted transitions including historical replay. |
| Wildcard transitions and recovery/effect methods can bypass terminal-state coverage. Lifecycle receipt validation currently checks shape. | Close bypasses consistently. Keep authorized audit access in `REVOKED`, preserve explicitly authorized `ERROR_SAFE` recovery, validate authoritative receipt evidence and reserve internal fallback for containment. |
| JSONL receipts rely on status and descriptive retention. Some policies use substring scopes, optional receipt checks or current-event grant creation. | Define exact scope/source matching, purpose and retention checks, expiry, explicit grants and revocations. Agree on eligible legacy evidence and require renewed consent where necessary. Preserve per-source isolation and distinguish receipt revocation from system revocation. |
| Legacy Level 2/3 confirmation validates channel labels and delay. Initial state and receipt checks may be stale by finalization. | Bind challenge to principal, operation fingerprint and receipt. Require atomic consumption, apply the original delay and held channel constraints, and recheck lifecycle, revocation and policy before dispatch. |
| Airlock approves draft or previewed plans using recorded roles and nonempty or policy-specific token strings. Risk, mode and session exceptions can change between approval and execute. | Review preview requirements independently. Bind approvals to plan revision and verified evidence, define reapproval requirements and revalidate policy and session obligations at dispatch. |
| Replay uses event ID and type with structural actor checks, and rejected proposals can log each attempt. | Bind new event IDs to verified actor and content. Define authorization for historical results and idempotent rejected dispositions. Do not dispatch from replay. |
| Legacy formats mix decision records with execution summaries, and audit delete has a check/write race. | Adopt one versioned envelope and correlation contract. Reserve and audit before dispatch. Require user-authorized deletion with an atomic minimal tombstone, preserve legacy deletion and visibility, and redact before persistence. |
| Heartbeat and other paths may audit after an existing local operation. Connectors cannot always report whether a failed attempt had an effect. | Approve mandatory pre-dispatch durability per operation and define uncertain outcomes that cannot be retried automatically. No new effect consumer or external capability. |

## Unresolved risks

- The pending transition intent is in the owner-only lifecycle snapshot until projection completes. It includes legacy transition evidence, including the actor envelope. Review encrypting the intent and minimizing actor context before enforcement. Arbitrary metadata accepted by the legacy lifecycle wrapper may contain sensitive values.
- A partially written encrypted projection line can block recovery until locally repaired. Verification covers missing index projection and idempotent retry. Power-loss across multiple stores and recovery of pre-existing unaudited history need separate validation. Older executables cannot coordinate with the writer lock and require quiescence plus verified reconciliation before rollback.
- Scope parsing, storage root selection, policy defaults, audit redaction and clock meanings still vary by legacy operation. There is no authoritative per-record migration for ambiguous historical grants or approvals.
- Legacy bus publication, separate JSON caches, policy input changes, audit deletion and plan status can race across actors or processes. Active revocation versus dispatch needs an approved claim protocol. Same-ID/different-payload legacy replay remains a compatibility issue.
- The operation inventory describes current policy families and entry points. Stage 4 needs a reviewed per-operation allow/refuse/challenge matrix and stable per-rule reason codes. This pass does not establish an enforcement decision for routes with only transport-level restrictions.

## Verification

The final full suite reported **149 passed, 0 failed, 0 skipped**. It includes the 143 original tests and six new regressions covering unknown operations, unavailable consent storage, mandatory audit failure, stale status policy, concurrent duplicate submission and interrupted encrypted transition projection. No external connectors are enabled by the migration.
