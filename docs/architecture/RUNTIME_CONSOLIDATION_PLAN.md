# Architecture Pass 4 · Runtime consolidation plan

Proposed for approval. This pass delivers design only. [Governance design](GOVERNANCE_DESIGN.md) describes the decision boundary and evidence. [Lifecycle design](LIFECYCLE_DESIGN.md) describes the lifecycle authority and durable transition protocol.

## Desired execution sequence

```mermaid
sequenceDiagram
    participant I as HTTP or CLI adapter
    participant A as Application use case
    participant G as Governance
    participant S as Local lifecycle, evidence and audit stores
    participant E as Existing executor
    I->>A: Translate intent and actor context
    A->>G: Authorize registered operation and phase
    G->>S: Read current inputs and record decision
    G-->>A: Result and obligations
    opt Executable phase with obligations satisfied
        A->>G: Claim dispatch for exact operation
        G->>S: Revalidate and reserve with durable audit
        G-->>A: Allow claim or refuse
        opt Claim granted
            A->>E: Invoke existing guarded handler
            E-->>A: Return outcome
            A->>G: Report correlated outcome
        end
    end
    A-->>I: Project legacy result
```

## Implementation stages after approval

| Stage | Work and dependency direction | Exit criteria |
| --- | --- | --- |
| 0. Baseline and operation registry | Capture exact Pass 3 environment, launchers, endpoint/verb and CLI operations, event types and subscribers, use-case/handler calls, policy ownership, feature switches and required evidence per phase. Record runtime roots, installed paths, audit/deletion policy and fixture hashes. Build a compatibility matrix from the inventory, including direct admin and read paths. | Reproduce 143 passed, zero failed/skipped. Every side effect and protected read has a registered existing owner and documented deny/degrade/challenge path. Tests use isolated runtime/keys and mocked or loopback fixture connectors. |
| 1. Ports and compatibility adapters | Place contracts in governance and pure evidence records in domain. Inject local storage ports at application composition. Wrap existing readers, stores and both audit formats with their current defaults, including access token checks. Adapt application authorization and legacy bus facades to the common result vocabulary while preserving existing outward forms. | Legacy files round-trip, IDs resolve, no increased allows and no side-effect or audit-count drift. Compare evaluators against captured inputs and a fixed clock using read-only comparison, with no token issuance, receipt mutation, reputation initialization or dual dispatch from the comparison path. |
| 2. Lifecycle writer and read projections | Introduce one revisioned writer protocol and coordinated persistence using existing lifecycle rules and ports. Migrate dashboard/Agent Smith lifecycle entry points, move status authorization into one snapshot read, and reconcile incomplete legacy records locally. Keep historical effects inert. | Transition, replay, view and failure-injection tests pass. Cached historical snapshots preserve existing shapes. Process crash and retry cannot duplicate transition, audit ID or staged effect. Reconciliation never launches an effect. |
| 3. Governance routing | Route event-bus actions, dashboard/CLI actions, Heartbeat, Agent Smith and DSAR, query/export, Airlock and admin paths through registered operations one group at a time. Move policy predicates out of orchestrators only after matching behavior. Retain path, token and transport checks in infrastructure/interfaces. Airlock maintains plan-state progression in application and rechecks current permission before connector dispatch. | All legacy request and response shapes, feature switches and existing denial behavior survive. Every dispatch has exactly one authority and an audit correlation. Read and proposal routes cannot be repurposed as execution routes. |
| 4. Approved enforcement cutover | Activate operation-specific lifecycle policies, trusted actor bindings, strict evidence semantics, replay protections and mandatory audit/claim durability. Keep adapters for legacy wire shapes and old history. Require renewed user evidence where an old record cannot safely establish the new contract. | Formal review of every expected allow-to-deny or challenge difference. Zero deny-to-allow regressions, no change to valid lifecycle paths or required confirmation, and full suite still passing. If a baseline test conflicts with the authoritative contract, stop the cutover and seek approval for reconciliation before changing the expectation. |
| 5. Retire duplicate authority | Remove alternate internal decision writers once direct callers, CLI delegates, dashboard/desktop and browser event clients have migrated. Keep authorized history projections and the supported launch/transport contracts. | Call graph and integration traces show one governance decision owner, one lifecycle writer protocol and no bypass through legacy or direct application entry points. |

## Adapters and cutover controls

- **Legacy bus and event HTTP.** Preserve recognized request and outcome shapes, cursor and polling behavior and text audit projection. Map `ACTION_EXECUTED` to its established legacy policy success meaning. Treat the in-memory stream as status output and guard reserved outcome names from untrusted publication at enforcement cutover. Keep request/channel normalization and assurance explicit.
- **Dashboard and CLI.** Preserve loopback/TLS requirements where present, route and result codecs, dashboard restricted payloads and audit flags, launcher aliases, output redaction and exit behavior. Translate list/read/delete and settings changes into application use cases. Retain `ACTIONS_ENABLED` and existing operation allowlists.
- **Heartbeat and Airlock.** Preserve the distinction between turn outcome and system state, plan approval and dispatch, plan IDs and audit history. Maintain automation URL, session, manual confirmation, risk and redaction restrictions. Use mocked/inactive outbound connectors. Any already-existing loopback fixture remains isolated from external services.
- **Local storage.** Inventory and back up both actual runtime roots and legacy log files before writer changes. Validate IDs, dedup/effect state, receipt revocations and permissions. Import via idempotent checkpoint with source identity and per-record reconciliation. Use one active writer per record family and preserve a recovery journal. Readers can project old and new history without duplicate IDs or exposing deleted data.
- **Rollback.** Switch adapters only at quiescence after draining or isolating claims. Restore a previous writer only if it can read current state, revocations, consumed confirmations and audit, or after a verified lossless reconciliation. Otherwise hold in a non-operational safe state. Never restore an older snapshot over newer consent or dispatch records.

## Risks and verification

| Risk | Validation and acceptance criteria |
| --- | --- |
| Merging policies broadens permission | Golden decision matrix compares every API, CLI and bus route with matched actor/channel, scope, purpose, retention, confidence, mode, risk, allowlist, lifecycle and capability inputs. Cover malformed inputs and unknown operations. No weaker policy can be selected by client metadata or route choice. |
| Consent or confirmation is reused after revocation or edits | Test expiry, missing receipt, revocation between proposal/approval/claim, cross-plan and cross-source substitutions, wrong channel, level-3 early confirmation, duplicate token consumption and process concurrency. No automatic grant from historical payloads. |
| Lifecycle overlay blocks currently valid workflows | Explicitly review default `INIT`, workflow bootstrap, prior-state resume and direct versus proposed changes. Document which existing operations are classified as bootstrap, audit/read, or operational. Require approval for terminal/wildcard and trusted-actor hardening before enforcement. No synthetic operational bootstrap. |
| Audit gap, duplication or leakage | Inject append/commit/read failures, disk corruption and restart. Verify durable denial/allow/outcome correlation, recoverable projection, preserved deletability and redaction, and refusal when required audit persistence is unavailable. Verify user-owned audit access under the applicable terminal-state rules. |
| Retry repeats an external or local effect | Concurrent replay, duplicate claim and crash-after-dispatch tests demonstrate that completed or uncertain work is held for reconciliation. Detached outcomes never authorize a second attempt. Verify mocked connector invocation counts and zero external traffic. |
| Compatibility drift | Run `python -m pytest` in the Pass 3 test environment at each stage. Require all 143 baseline cases passing and zero skips, then add targeted contract and fault tests for these gaps. Compare API/TLS responses, CLI result codes, disk formats and read views with baseline fixtures. |

Approval is requested for the governance API and revisioned lifecycle store, phase-specific adapters, and staged cutover. Strict evidence conversion, actor binding and lifecycle coverage must have an approved behavior matrix before enforcement. Production changes, personal ontology, new execution capabilities, microservices and external activation are outside this design pass.
