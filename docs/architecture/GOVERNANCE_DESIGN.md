# Architecture Pass 4 · Governance design

Proposed for approval. The [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md), [Directory Map](../DIRECTORY_MAP.md), [target architecture](target_architecture.md), [module map](MODULE_MAP.md), [repository migration](REPOSITORY_MIGRATION.md), and [state machine contract](state_machine_contract.md) govern this design. See the [lifecycle design](LIFECYCLE_DESIGN.md) and [migration plan](RUNTIME_CONSOLIDATION_PLAN.md) for activation and validation.

## Current authorization paths

Paths below are relative to `src/jarvos/`. Each row describes a separate entry or enforcement point. Being local or passing an infrastructure guard is insufficient evidence of user authority.

| Entry or enforcement point | Decision and dependencies | Result and persistence |
| --- | --- | --- |
| `interfaces/api/event_server.py` → `application/event_bus.py` → `governance/kernel/gate.py::ActionGate` | Loopback HTTP publishes arbitrary event names to an in-process subscriber bus. Action requests check schema and process-local Sanctuary, then level 2+ request channel, resonance and data-source receipts. Levels 0–1 reach constitutional policy directly. Level 2 requires a confirmer channel and one-shot confirmation. Level 3 adds explicit declaration and delay. Finalization consumes the token before rechecking constitutional policy and currently does not rerun the original receipt or Sanctuary checks. | Bus outcome names and payloads carry the result. `ACTION_EXECUTED` is emitted by the gate when policy passes and is not evidence of a connector call. `/state` exposes Sanctuary, `/audit` tails `logs/audit.log` and `/events` exposes a volatile 50-entry cursor buffer. Public publishing can also reach outcome subscribers. |
| `governance/kernel/policy.py` and `policy_gate.py` | `PolicyEngine` validates privilege 0–3 and refuses privilege 2+ confidence below 0.5, with confidence inferred from uncertainty or defaulted. `evaluate_event` checks Sanctuary category coverage and high-stakes user role, refuses high stakes below 0.8 and degrades ordinary events below 0.5. `PolicyGate` checks state action and read definitions, refuses unknown states, prioritizes deny lists, and treats empty allowlists as unrestricted by that list. | Boolean decision object, event decision dictionary, and exception-based state guards respectively. These evaluators have no independent durable result contract. |
| `application/action_authorization.py` → `governance/kernel/action_gate.py::evaluate_action` | Compounds consent validity, optional case-insensitive substring scope, Sanctuary tags, user-only mode changes and high-stakes actions, and mode-adjusted confidence. Application supplies mode, active pack, allowlist and site/reputation readers for the gate family. Callers include export/template use cases, query CLI actions and dashboard mode changes. | `ALLOW`, `DEGRADE`, `REFUSE` dictionaries with reason and JSONL audit ID. Consent uses the runtime JSONL ledger. This service supplies dependencies and exposes evaluators. |
| `application/heartbeat.py` and heartbeat CLI/composition | Classifies text, synthesizes privilege, validates intent, checks sensitive/high-stakes consent and uses both policy evaluators. An explicit consent flag can create a receipt before preflight; a supplied ID is checked for revocation and validity, with scope used for event policy. Ordinary input can proceed without a receipt. Only allow dispatches to the local registry, whose preflight/handlers keep existing filesystem and feature constraints. | Handler refusal can become the turn's final `REFUSE`. JSONL plus legacy text audit, followed by heartbeat turn snapshot. Preserve write-content redaction, CLI exit/output and `last_audit_id`. |
| `application/airlock/engine.py` → `evaluate_airlock_action` | Draft creation and preview stage a plan. Approval currently accepts draft or previewed state. Gate checks pack capabilities/categories, required plan and receipt scopes, capability role, Sanctuary, target allowlist and risk/mode-adjusted confidence. Approval requires a nonempty token and specific NANNY/high-risk acknowledgments as applicable. Execution requires approved state, a stored approval, and re-evaluation with linked receipt and Agent Smith role for external actions. Engine also checks automation navigation, session scopes/preferences, mode, TTL and submit risk before dispatch. | Plan statuses, approval entries, linked IDs and audit IDs persist in `airlock/plans.jsonl`. Connector outcomes and artifacts are separate from gate allow. Maintain session restrictions, redaction, cancellation and failure records. |
| `governance/kernel/state_machine.py` via `application/lifecycle.py` | State transition and read/action checks use lifecycle definitions and injected local storage and audit ports. Transition consent is structurally validated. Agent Smith may submit proposals through intake. | Snapshot, dedup, pending effects, transition records and rejection audit. See lifecycle design for current ordering and gaps. |
| `application/agent_smith/intake.py`, `application/dsar/workflow.py`, guarded ingestion and data-core access | Intake checks event policy, ownership, receipt requirements and pack/reputation inputs where applicable, then routes proposal, negotiation, folder/archive import or DSAR workflow. DSAR creation checks valid consent, ownership and event policy. Artifact and status operations use case/storage constraints. Guarded ingestion and core storage retain path and core-access-token enforcement. | Legacy event outcomes, DSAR case/artifact and data records, minimized evidence and JSONL audit. Preserve proposal/draft semantics and copy/read constraints. Keep core token separate from user consent. |
| `interfaces/api/dashboard.py` | Loopback plus TLS transport controls. Lifecycle `/api/status`, `/api/audit`, `/api/effects` use state read checks; `/audit` and `/consents` use direct storage projections. Agent event submission and Airlock endpoints delegate to their workflows; `/jarvos/action` adds an actions-enabled switch and fixed dispatch surface. Query and item reads use their existing application/storage limits. Twin/memory handlers vary between optional receipt validation and required receipts for build/analyze/reconstruct. | Persist through the corresponding service. Preserve HTTP and response shapes, including restricted status and audit/effect projections. Audit delete checks `deletable` in the route before calling a storage delete that checks ID existence. |
| Dashboard and CLI administrative paths | Consent grant/revoke, preference, policy pack, session, reputation, immune controls, mode, local model management and memory writes have route-specific validation and direct use-case/storage calls. Several depend on transport or local CLI context without a shared governance decision. | Retain role, route, consent and configuration constraints and local storage ownership. Enumerate each operation in the cutover registry, including reads and deletes. Do not derive actor authority from a body role, a channel string, a storage token or a generic loopback request. |

## One governance boundary

```mermaid
flowchart LR
    UI[HTTP and CLI adapters] --> App[Application use cases and event adapters]
    App --> Gov[Governance service]
    Gov --> Life[Lifecycle authority]
    Gov --> Rules[Policy, risk, mode, Sanctuary and channel rules]
    Gov --> Domain[Domain evidence and action types]
    Gov --> Ports[Governance persistence and policy input ports]
    Storage[Local infrastructure adapters] -. implement .-> Ports
    App --> Exec[Existing infrastructure executors]
```

Application composition supplies ports to governance. Governance owns evaluation, evidence validation, decision audit and the lifecycle policy view. Application assembles requests, sequences work and reports effects. Infrastructure owns guarded I/O. Domain stays pure. Keep everything in-process and retain local storage. New adapters wrap existing execution paths and cannot register new operations.

```text
authorize(request: AuthorizationRequest) -> AuthorizationResult
claim_execution(decision_id, operation_fingerprint, actor) -> AuthorizationResult
grant_consent(declaration, actor) -> ConsentReceipt
revoke_consent(receipt_ref, actor) -> ConsentStatus
submit_confirmation(challenge_ref, response, actor) -> AuthorizationResult
```

Requests carry a registered operation and phase (read, propose, preview, approve, execute, administer or recover), request/correlation ID, trusted actor context, normalized resource and operation fingerprint, purpose, typed scope, retention, confidence and evidence references. Legacy entry adapters select the registered policy by operation. The caller cannot select a weaker evaluator. An execution claim checks a fresh lifecycle revision, consent, confirmation or approval, and current policy before granting a narrowly scoped, one-shot dispatch. Reads apply the same classification discipline and can use a point-in-time decision. Unknown operations and missing, stale or unparseable required inputs refuse. Known legacy policy defaults stay explicit during compatibility.

| Outcome | Meaning |
| --- | --- |
| `ALLOW` | The specified phase is allowed. Only a durable, current execution claim authorizes dispatch for an execute phase. |
| `REFUSE` | No dispatch. Includes failed guards and unavailable required state, policy, consent or audit storage. |
| `DEGRADE` | No dispatch for the original action. An acknowledgment or already-supported restricted fallback may be presented. A distinct operation requires its own authorization. |
| `REQUIRE_CONSENT`, `REQUIRE_CONFIRMATION` | No dispatch. Return bounded evidence requirements and an opaque challenge reference where applicable. |

Results include decision ID, stable reason code, safe explanation, request and phase correlation, obligations, evaluated policy and lifecycle revisions, and audit ID when durable. Delivery and execution outcomes carry separate correlation records. A failed mandatory audit yields an unavailable/refusal response without an invented audit ID. Legacy adapters project dictionaries, events, reasons, booleans or exceptions only as required by the original callers.

## Evidence and persistence

| Legacy evidence | Existing persistence and semantics | Canonical treatment |
| --- | --- | --- |
| `ConsentRegistry` | `logs/consent_store.json` map. Exact source/purpose/scope/retention match, expiry from positive seconds, revoke and expiry status mutations. | Namespaced receipt references and profiled parsing. Preserve exact source matching and expiry. Zero is a legacy encoding requiring explicit interpretation per operation. |
| `consent_audit.py` | `consent.jsonl` under `OMNISYSTEM_RUNTIME_DIR` or repository `.runtime`. Grants contain purpose/scope/retention/source. Revocation appends a status record, currently even for unknown IDs if the ledger exists. Validity looks at the last row and rejects revoked status. Dashboard listing merges rows. | Read both grant and revocation history. Revocation wins. Unknown revocations confer no authority. Preserve descriptive retention and legacy scope matching only within the original operation during compatibility. Numeric expiry and exact scope grants require an explicit policy and data migration. |
| Legacy state entry envelope | Snapshot and transition records carry ID/scope/purpose/retention, with no active ledger resolution today. | Legacy transition evidence stays transition-scoped. It cannot authorize access, a connector, or a new operation. Resolve authoritative evidence at the strict cutover and explicitly handle internal containment. |
| `ConfirmationManager` | `logs/confirm_store.json` map containing action, level, creation/expiry, declaration and timestamp. Default TTL 300 seconds and level-3 delay 5 seconds. Channel checks in gate, deletion on expiry/consume. | Challenge bound to immutable operation, actor context, allowed confirmer channels, required assurance, expiry and earliest confirmation time. Atomic one-shot consumption with revalidation, including revocation. Preserve existing requester and confirmer channel matrix and delay. |
| Airlock plan approval | Approval recorded on plan. Approval strings acknowledge policy conditions and are not signed or one-shot credentials. | Scope approval to a plan revision, initiator/approver evidence, receipt and policy obligations. Preserve existing requirements and surface any need to reapprove ambiguous legacy plans. Approval cannot be reused as a data receipt or legacy confirmation. |

New receipts record issuer and subject, explicit grant, resource/source, operation, exact scope, purpose, retention, validity timestamps, status and revocation provenance. No automatic grant from a prompt or replay. Consent governs access and use, confirmation governs a particular action, and Airlock approval governs progression of a particular plan. Revocation updates evidence and invalidates dependent pending claims. System-wide revocation is a separate lifecycle command whose relationship to individual receipts is explicit.

| Port | Required behavior |
| --- | --- |
| `ConsentStore` | Resolve namespaced evidence, append grants/revocations with version checks, expose a safe user history. |
| `ConfirmationStore` | Create/read challenges, store declaration, expire and compare-and-consume atomically. Never expose raw secrets in audits. |
| `PolicyInputs` | Read versioned mode, capability/pack, reputation, allowlist, Sanctuary and channel inputs. Make implicit defaults operation-specific. Keep reputation initialization in orchestration with existing ordering. |
| `ExecutionClaims` | Reserve once against evidence and lifecycle revisions, report outcome or uncertainty using the same operation identity. |
| `AuditJournal` | Append idempotently by record ID, query authorized projections, apply an authorized deletion with durable audit and reconciliation. |
| `LifecycleStore` | Version and commit snapshots, replay results, effects and audit intents as defined in the lifecycle design. |

## Audit contract

Use a versioned envelope with audit ID, timestamp, record kind, request/event/decision IDs, operation and phase, actor reference, reason code, confidence when applicable, outcome, policy/lifecycle revisions, minimized evidence references, visibility and deletability. Correlate authorization, transition, execution attempt/outcome, consent, confirmation and administrative records. An allow records permission; completion requires a distinct execution outcome. Mandatory records must be durable before releasing an execution claim. Store only necessary metadata, with secrets, action bodies, credential headers and sensitive payloads redacted before writing.

Existing writers use JSONL (`what`, `why`, `data_used`, `decision`, `confidence`, visibility, deletability, metadata and ID) and text (timestamp, event type, payload). Lifecycle also emits token-guarded transition records. Readers differ in default runtime roots: several writers default to repository `.runtime`, while lifecycle, audit access and Airlock default to `omnisystem/.runtime`. The explicit environment override aligns these paths. Inventory both roots and legacy text paths, preserve IDs/history/deletion semantics, and provide read projections. Single logical write ownership and idempotent projection prevent duplicate records. Deletion requires the user authority and deletability check at the boundary, with a minimal deletion record that preserves no deleted payload. Quarantine ambiguous evidence and retain audit access under the lifecycle read policy.
