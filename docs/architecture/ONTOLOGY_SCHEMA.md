# Architecture Pass 5A · Personal ontology schema

**Status · Proposed logical schema.** Field names and Python signatures are design examples. They specify domain and port behavior for review. [Ontology design](ONTOLOGY_DESIGN.md), [Implementation plan](ONTOLOGY_IMPLEMENTATION_PLAN.md)

## Identity and relationships

```mermaid
erDiagram
    OWNER ||--o{ CONTEXT : controls
    CONTEXT ||--o{ ENTITY : scopes
    ENTITY ||--o{ CLAIM : subject_of
    CLAIM ||--|{ CLAIM_REVISION : has
    PREDICATE_DEFINITION ||--o{ CLAIM_REVISION : constrains
    CLAIM_REVISION ||--|{ EVIDENCE_LINK : cites
    EVIDENCE_VERSION ||--o{ EVIDENCE_LINK : supports_or_challenges
    ENTITY o|--o{ CLAIM_REVISION : relationship_target
    CLAIM_REVISION ||--o{ REVISION_DISPOSITION : affected_by
    CONTEXT ||--o{ TOMBSTONE : contains
```

Every lookup and reference uses the owner/context partition and exact object ID and version when an object can change. References to evidence and assertion revisions do not follow mutable heads. IDs are opaque locally assigned identifiers with no semantic payload. They are never recycled. A bare external ID is insufficient for identity or deduplication. Evidence sources use a provenance namespace and a stable opaque record/version key where established. Source cursors and original timestamps retain source-local meaning.

A claim ID groups revisions of one subject and predicate in one context. The subject, predicate key and context are immutable across the lineage. A predicate version can change only through an explicitly compatible registered definition. Correction can revise the value, qualifiers, polarity, validity, origin or evidence. A change to the subject, predicate key or context requires a separate lineage and appropriate disposition of the former one. Within one lineage there is one current head and a strictly increasing revision number. A retracted head is terminal for that lineage. A renewed assertion uses a new claim ID. Assertion history contains objects still permitted by current privacy policy.

### Predicate registry

| Synthetic predicate | Shape | Type and comparison rule |
| --- | --- | --- |
| `prefers_environment@1` | Attribute | Person → bounded enum `quiet` or `lively`. Single-valued for the same registered activity qualifier (for example, `writing`) and context. |
| `member_of_project@1` | Directed relationship | Person → Project. Multiple concurrent targets allowed. A negative statement targets the exact membership proposition. |
| `same_referent_as@1` | Symmetric relationship | Person ↔ Person in one context. Canonical endpoint ordering prevents duplicate keys. Self-links are invalid. Propagation, identity merging and transitivity are unavailable. |
| `focused_minutes@1` | Attribute | Person → nonnegative integer minutes for an explicitly identified observation interval. The predicate describes a bounded recorded signal. |

Predicate definitions specify the canonical literal encoding and unit, permitted subject/target kinds, qualifier keys and types, comparison semantics and version. Unknown definitions, qualifiers, units and out-of-range values refuse validation. Use closed registered shapes and bounded UTF-8 strings where a text-valued predicate is approved. Reject raw secrets, unstructured blobs, arbitrary JSON and implicit unit conversions. Canonical encoding is versioned. Stable fingerprints use registered canonical values and keyed digests when a digest could disclose private material. Payload similarity alone does not authorize an alias.

## Proposed Python shapes

Examples use frozen dataclasses, enums represented here by short string codes, and immutable tuples. The future implementation should use distinct identifier types and validated constructors, including validation where Python hints alone cannot enforce shape.

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple, Union


@dataclass(frozen=True)
class Partition:
    owner_id: str
    context_id: str


@dataclass(frozen=True)
class VersionRef:
    partition: Partition
    record_kind: str
    record_id: str
    version: int


@dataclass(frozen=True)
class EntityRef:
    partition: Partition
    entity_id: str


@dataclass(frozen=True)
class Entity:
    ref: EntityRef
    kind: str


@dataclass(frozen=True)
class Context:
    partition: Partition
    context_kind: str


@dataclass(frozen=True)
class Recorded:
    at: datetime
    sequence: int


@dataclass(frozen=True)
class TimeBoundary:
    kind: str  # exact, approximate, unbounded, unknown
    earliest: Optional[datetime]
    latest: Optional[datetime]


@dataclass(frozen=True)
class ValidTime:
    kind: str  # point, interval, unknown
    start: Optional[TimeBoundary]
    end: Optional[TimeBoundary]


@dataclass(frozen=True)
class DataControls:
    basis_refs: Tuple[str, ...]
    purpose_ids: Tuple[str, ...]
    scope_ids: Tuple[str, ...]
    retention_rule_ref: str
    retain_until: datetime
    custody_class: str
    eligibility_ref: Optional[str]


@dataclass(frozen=True)
class SourceRef:
    namespace: str
    record_key: str
    source_version: str
    source_time: Optional[TimeBoundary]
    precision: str
    integrity: str  # verified, unverified, conflicted


@dataclass(frozen=True)
class Derivation:
    method_id: str
    method_version: str
    required_inputs: Tuple[VersionRef, ...]
    limitation_codes: Tuple[str, ...]


@dataclass(frozen=True)
class EvidenceVersion:
    ref: VersionRef
    recorded: Recorded
    origin: str  # observed, declared, inferred
    source: Optional[SourceRef]
    attributed_actor_ref: Optional[str]
    derivation: Optional[Derivation]
    controls: DataControls


@dataclass(frozen=True)
class EvidenceLink:
    evidence: VersionRef
    relation: str  # supports, challenges
    required_for_use: bool


@dataclass(frozen=True)
class Literal:
    type_id: str
    value: Union[str, int, bool]
    unit: Optional[str]


@dataclass(frozen=True)
class Assessment:
    band: str  # unassessed, low, moderate, high
    reason_codes: Tuple[str, ...]


@dataclass(frozen=True)
class ClaimRevision:
    ref: VersionRef
    subject: EntityRef
    predicate_key: str
    predicate_version: int
    value: Union[Literal, EntityRef]
    qualifiers: Tuple[Tuple[str, Literal], ...]
    polarity: str  # affirm, deny
    origin: str  # observed, declared, inferred
    evidence: Tuple[EvidenceLink, ...]
    validity: ValidTime
    recorded: Recorded
    assessment: Assessment
    controls: DataControls


@dataclass(frozen=True)
class RevisionDisposition:
    target: VersionRef
    kind: str  # superseded, retracted
    replacement: Optional[VersionRef]
    recorded: Recorded
    decision_ref: str


@dataclass(frozen=True)
class Tombstone:
    partition: Partition
    version_match_key: str
    disposition: str  # suppressed_pending, erased, anonymized
    decision_ref: str
    recorded: Recorded
```

Context and entity creation also carry recorded position and data controls in their persistence envelopes. Labels, if retained, have their own projected visibility. Controls contain opaque references to their validated basis and retention policy. The application resolves current ownership, custody, consent, holds, deletability and copy/version coverage separately. A finite `retain_until` is required for usable foundation records. Unknown retention or basis can appear only in isolated, withheld evidence outside the live foundation. Deadlines are distinct from receipt expiry. Hold and consent state are current overlays and cannot be changed by updating a record.

### Validation rules

- A point has one recorded occurrence boundary. An interval has two boundaries. Unknown validity has neither. An exact boundary has equal earliest/latest values. An approximate boundary has a finite range in increasing order. Unknown and unbounded boundaries have no timestamps. A point cannot be unbounded. Unbounded start and end denote deliberate openness in the corresponding direction. Unknown never means unbounded.
- A definitely empty or reversed validity interval is invalid. Approximate intervals with credible but indeterminate ordering yield possible applicability. Half-open endpoints exclude the end instant. Convert timezone-aware instants to UTC without inventing day-level or source precision. Reject naive datetimes at the live boundary. Query two axes independently. `Recorded.sequence` orders committed positions within a partition even if timestamps coincide or a source clock is wrong. Application supplies trustworthy recorded time. Uncertain time blocks decisions that require a reliable deadline. Sequence values are internal and must not leak invisible writes through gaps in a caller-facing page.
- An observed revision requires a supporting observation. A declared revision requires supporting declaration provenance with an attributable actor. An inferred revision requires a supporting derivation with a versioned method and one or more exact required input revisions. Challenge links can describe conflicting evidence and do not substitute for the required foundation. An inferred input stays inferred throughout use. Inputs and evidence are partition-local and the derivation dependency graph is acyclic.
- A correction refers to the current head and a new revision of the same lineage. Both the replacement and supersession entry commit atomically. Retraction has no replacement. Revisions remain linked by reference. Deletion may remove prior payloads and mask their existence from ordinary projections. An authorized audit view can report only the permitted minimized history.
- Ownership and visibility apply to relationship targets and evidence too. Queries do not return an edge when its target is unauthorized. Scope and authorization are evaluated again before any protected projection is released. Redacted contexts cannot influence difference messages, counts or conflict markers.

## Synthetic example

The following YAML illustrates logical records. IDs, actors, source names and values are invented. `partition` and `controls` are shared example bindings, not implicit defaults in stored records. Exact version references in the shorthand expand to the indicated partition and record kind.

```yaml
partition: {owner_id: own_demo, context_id: ctx_demo_work}
controls:
  basis_refs: [basis_demo]
  purpose_ids: [local_demo_review]
  scope_ids: [demo_work_preferences]
  retention_rule_ref: retention_demo
  retain_until: 2034-06-30T00:00:00Z
  custody_class: owner_controlled
  eligibility_ref: null

entities:
  - {id: person_demo_work, kind: person}
  - {id: project_demo, kind: project}

evidence:
  - id: ev_declared_quiet
    version: 1
    origin: declared
    attributed_actor_ref: actor_demo
    source: {namespace: demo.declaration.v1, record_key: statement_demo_a, source_version: "1", source_time: null, precision: unknown, integrity: verified}
    recorded: {at: 2034-06-01T09:00:00Z, sequence: 4}
  - id: ev_timer
    version: 1
    origin: observed
    source: {namespace: demo.timer.v1, record_key: sample_demo_a, source_version: "1", source_time: null, precision: minute, integrity: verified}
    recorded: {at: 2034-06-01T09:02:00Z, sequence: 6}
  - id: ev_inferred_lively
    version: 1
    origin: inferred
    derivation: {method_id: demo.rule, method_version: "1", required_inputs: [claim_demo_observation@1], limitation_codes: [single_session]}
    recorded: {at: 2034-06-01T09:03:00Z, sequence: 8}

claim_revisions:
  - id: claim_demo_quiet
    version: 1
    subject: person_demo_work
    predicate: prefers_environment@1
    qualifiers: {activity: writing}
    value: {type_id: environment, value: quiet}
    origin: declared
    polarity: affirm
    evidence: [{version_ref: ev_declared_quiet@1, relation: supports, required_for_use: true}]
    validity: {from_exact: 2034-06-01T00:00:00Z, until_exact: 2034-06-15T00:00:00Z}
    recorded: {at: 2034-06-01T09:00:01Z, sequence: 5}
    assessment: {band: unassessed, reason_codes: [self_report]}
  - id: claim_demo_observation
    version: 1
    subject: person_demo_work
    predicate: focused_minutes@1
    qualifiers: {}
    value: {type_id: nonnegative_integer, value: 4, unit: minute}
    origin: observed
    polarity: affirm
    evidence: [{version_ref: ev_timer@1, relation: supports, required_for_use: true}]
    validity: {from_exact: 2034-06-01T08:55:00Z, until_exact: 2034-06-01T09:00:00Z}
    recorded: {at: 2034-06-01T09:02:01Z, sequence: 7}
    assessment: {band: low, reason_codes: [single_session]}
  - id: claim_demo_lively
    version: 1
    subject: person_demo_work
    predicate: prefers_environment@1
    qualifiers: {activity: writing}
    value: {type_id: environment, value: lively}
    origin: inferred
    polarity: affirm
    evidence: [{version_ref: ev_inferred_lively@1, relation: supports, required_for_use: true}]
    validity: {from_exact: 2034-06-01T00:00:00Z, until_exact: 2034-06-02T00:00:00Z}
    recorded: {at: 2034-06-01T09:03:01Z, sequence: 9}
    assessment: {band: low, reason_codes: [single_session]}
```

The rule is intentionally weak. It cannot establish the preference it proposes. Both visible claims have overlapping validity on June 1. The projection can say the owner declared a preference for quiet and a low-confidence inference disagreed. It cannot settle the question by treating the inference as fact. A declared `member_of_project(person_demo_work, project_demo)` would use the same revision shape with an entity reference as its value. Neither sample asserts a relationship to a similarly named entity in another context.

If a verified owner corrects `claim_demo_quiet@1`, the journal appends `claim_demo_quiet@2` with new declaration evidence and a `superseded` entry targeting version 1. A later authorized deletion of version 1 suppresses its value and evidence links even in an older recorded-time view. The tombstone contains only its masked version match key and minimal disposition data.

## Proposed application storage interfaces

The domain imports none of these ports. Infrastructure implements them behind application. Types such as `AuthorizedView` and `WriteGuard` are proposed internal application values. Only trusted composition constructs them after a current governance decision. There is no caller-supplied permission flag.

```python
from typing import Optional, Protocol


class OntologyReadPort(Protocol):
    def project(self, request: "AuthorizedView") -> "ScopedProjection": ...


class OntologyWritePort(Protocol):
    def load_head(self, guard: "WriteGuard", claim_id: str) -> Optional[VersionRef]: ...
    def commit(self, change: "ValidatedChange", guard: "WriteGuard") -> "CommitResult": ...


class OntologyPrivacyPort(Protocol):
    def suppress(self, intent: "VerifiedPrivacyIntent") -> "SuppressionResult": ...
    def finish_cleanup(self, intent_id: str) -> "CleanupResult": ...


class OntologyEventPort(Protocol):
    def read_committed(self, cursor: "ScopedCursor", limit: int) -> "EventPage": ...
```

| Contract | Required behavior |
| --- | --- |
| Authorized projection | Use the exact owner/context, permitted resource versions, purpose, valid-time selector and recorded cursor from the request. Read one consistent snapshot. Validate current governance and privacy generations before release and persist the mandatory read decision. Return only scoped values and a scoped cursor. Reject mismatched or stale cursors. |
| Atomic commit | Under the approved serialization protocol compare expected head and current policy, lifecycle, evidence and privacy revisions. Bind the same normalized request to an opaque idempotency key and verified principal. Dedup compares content fingerprints. Commit assertion/disposition, dependency index, minimum audit or durable audit intent, and any outbox intent together. A stale revision or persistence failure exposes no partial result. |
| Privacy suppression | In the same authorized transaction persist exact version-bound suppression, advance the privacy frontier and withhold dependent projections. The cleanup worker can finish only that intent, in accordance with holds and retention. Added or changed versions require independent authorization. |
| Replay and outbox | Read committed references and versions only through scoped internal composition. Consumers revalidate current policy and frontier. Replaying an event never repeats a governance decision, creates authority or starts an effect. |

Current policy/revocation checks, clock inputs, canonical audit, key handling, backup custody and the physical adapter are integration responsibilities. An adapter must prove that revocation or suppression committed before the write/release boundary blocks that operation. If coordinated persistence cannot be demonstrated, the operation remains disabled.
