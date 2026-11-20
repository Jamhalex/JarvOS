# Architecture Pass 4 · Lifecycle design

Proposed for approval. The [state machine contract](state_machine_contract.md) is authoritative. The [governance design](GOVERNANCE_DESIGN.md) defines the decision and evidence contracts. The [migration plan](RUNTIME_CONSOLIDATION_PLAN.md) separates compatibility work from enforcement changes.

## Current authority and state

`governance/kernel/state_machine.py::StateMachine` owns the transition table, guard functions, status/read policy and pending effect records. `application/lifecycle.py::build_state_machine` composes instances with local snapshot and audit-tail readers, a guarded transition-record writer and rejection audit. Dashboard status, audit and effects are read-only lifecycle projections. Agent Smith intake routes lifecycle proposals to the machine. The event server's process-local Sanctuary flag, heartbeat turn tracking, stored operating mode and Airlock plan statuses are separate state with distinct writers and semantics. None conveys permission to change the system lifecycle.

```mermaid
stateDiagram-v2
    [*] --> INIT
    INIT --> AUTHORITY_CONFIRMED: confirm_authority
    AUTHORITY_CONFIRMED --> LIMITS_DEFINED: save_limits
    LIMITS_DEFINED --> RELATION_MODE_SET: set_relation_mode
    RELATION_MODE_SET --> MINIMAL_CORE_ACTIVE: activate_minimal_core
    MINIMAL_CORE_ACTIVE --> OPERATIONAL: enter_operational
    note right of PAUSED
        Human pause where admitted.
        Human resume uses history and the prohibited-edge table.
    end note
    note right of REVOKED
        Human revocation where admitted.
        Blocks operations and retains audit access.
    end note
    note right of ERROR_SAFE
        Internal containment.
        Forward operations blocked.
    end note
```

The onboarding guards require authority acknowledgment, memory/automation/external-model limits, a recognized relation mode, and prerequisite context flags for activation. The transition catalog also contains wildcard pause, revoke and error-safe events, plus resume from `PAUSED` through history. Preserve the table's explicit prohibited edges, including `PAUSED → OPERATIONAL`. Recovery needs an explicit commands path under the contract. Treat the diagram's containment notes as the intended authority, with the following implementation gaps subject to cutover approval.

| Concern | Current implementation | Proposed authority |
| --- | --- | --- |
| Actor and consent | Actor and auth context key presence is checked. User type is checked for pause, resume and revoke. Receipt fields are checked structurally. | Bind human power to a trusted local principal or explicit established channel. Agent proposals go through the same command validation and cannot exercise user/system authority. System-generated IDs and safety evidence are reserved for internal containment. |
| Terminal handling | Wildcard transitions lack a blanket terminal guard. Direct rollback uses history, and direct effect helpers validate envelope shape independently. | Enforce terminal and prohibited edges across every entry point. `REVOKED` permits authorized audit access. `ERROR_SAFE` permits contract-consistent diagnostic access and explicit guarded recovery, with no forward operational transition. Any proposed new recovery edge needs separate approval. |
| State reads | Some status checks authorize against the instance snapshot before loading fresh state. Dashboard also reads policy definitions and limits directly. | Read and authorize against the same loaded revision and project only authorized fields. Keep existing restricted response shapes. |
| Replay | Persistent `event_dedup_index` stores processing/processed markers and cached snapshots. Same ID and different event type rejects. Processed same-type replay returns the cached snapshot, with a compatibility fallback for older entries. Rejected proposals have a separate audit path. | Bind new IDs to actor and normalized event fingerprint, including type and target. Existing IDs preserve cached replay for authorized callers. Conflicting reuse refuses, replay never stages or dispatches effects, and historical results never imply current authority. Record durable new event dispositions with idempotent audit. |
| Durability | Normal transitions save a processing marker, then a processed snapshot with staged effects, then write the transition record. A failure after snapshot persistence can leave an audit gap. Rollback, effect completion and compensation write records before the snapshot. Invalid-state fallback writes an `ERROR_SAFE` snapshot before its transition record. | Commit state, dedup result, effects and mandatory audit record or durable audit intent as one local serialized revision. Reconcile repository projections by ID on restart. Block dispatch while required durability is uncertain. |

The lifecycle snapshot lives under `OMNISYSTEM_RUNTIME_DIR/jarvos_state_machine/state.json`, defaulting to repository `omnisystem/.runtime`. Preserve current/last-valid state, history, context, consent envelope, timestamps, pending effects, stable effect IDs and dedup entries. Transition records remain available in the existing guarded record store. Existing `pending`, `success` and `failed` effect statuses and compensation links remain readable. Corrupt or conflicting evidence can be preserved for local diagnosis and cannot bootstrap a fresh operational state.

## Proposed interfaces and dependencies

```text
submit(event: LifecycleEvent, actor: VerifiedActor) -> TransitionResult
current() -> LifecyclePolicyView                 # internal trusted use
read(view, actor, limit) -> AuthorizedProjection
recover(command, actor, consent_ref) -> TransitionResult
report_effect(effect_id, claim_id, outcome, actor) -> TransitionResult

LifecycleStore.load() -> VersionedSnapshot
LifecycleStore.commit(expected_revision, snapshot, replay, effects, audit_records) -> CommitResult
LifecycleStore.reconcile() -> RecoveryStatus
```

```mermaid
flowchart LR
    App[Dashboard and intake use cases] --> Gov[Governance boundary]
    Gov --> Life[Lifecycle authority]
    Life --> Rules[Transition rules and state policy]
    Life --> Ports[Lifecycle store and audit ports]
    FS[Local storage adapters] -. implement .-> Ports
    App --> Existing[Existing effect handlers where already wired]
    Existing --> Report[Application outcome reporting]
    Report --> Gov
```

One durable writer protocol, enforced across local processes, provides the lifecycle revision. A single in-process singleton would leave CLI/API races unresolved. Mode, Sanctuary, heartbeat and plan stores retain independent ownership. Governance reads their applicable restrictions alongside lifecycle policy; resetting a turn, switching mode or approving a plan cannot alter lifecycle state. Authorization applies all required guards for the operation. State read and action policy comes from the same lifecycle definitions used to project API status. Resolve read/action classification in the operation registry before enabling it for a path.

A transition stages descriptors only. Application may execute an already-wired effect after a current governance claim and reports its outcome to the authority. No new consumer automatically drains historical pending effects. Use effect and claim IDs to prevent duplicate dispatch and reconcile completion. A rollback validates target, actor, evidence, reversibility and resulting context; compensation remains a distinct linked command and must have existing handler support to dispatch. If dispatch may have occurred and a result is missing, hold it for local reconciliation rather than retrying an uncertain effect. Serialize revocation and execution claims at the authorization boundary. Already-started operations may be irreversible and must retain truthful outcome records.

## Acceptance criteria

- Preserve tested onboarding, guards, pause/resume restrictions, state read projections, pending IDs and snapshot replay across restart.
- Verify direct, proposed, recovery and effect paths against the same actor and terminal-state policy at enforcement cutover.
- Exercise stale revision, concurrent duplicate events, wildcard attempts from terminal states, stale status reads, invalid snapshots and failure between snapshot, transition audit and effect bookkeeping.
- No CLI, dashboard, event bus, mode change or Airlock approval can silently restore operational authority or replay an effect.
