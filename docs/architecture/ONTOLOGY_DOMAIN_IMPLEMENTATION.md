# Architecture Pass 5B · Personal ontology domain implementation

**Scope · Stage 1 pure domain.** The domain lives in `src/jarvos/domain/ontology/`. It does not load records, validate permissions or connect to the runtime. Stage 2 remains gated on architectural review. [Approved design](ONTOLOGY_DESIGN.md), [Approved schema](ONTOLOGY_SCHEMA.md), [Approved implementation plan](ONTOLOGY_IMPLEMENTATION_PLAN.md)

## Models and invariants

| Module | Implemented behavior |
| --- | --- |
| `models.py` | Frozen entity, context, claim, evidence, provenance, data-control, assessment, disposition and tombstone records. References include the owner/context partition and, where applicable, exact record version. Identifiers have distinct type annotations and bounded opaque string representations. Tuples keep nested collections immutable. A display label or external ID cannot establish a shared entity identity. |
| `predicates.py` | Read-only registry for the four proposed foundation predicates at version 1. Validation checks subject and target kinds, literal values and units, qualifiers, relation direction and canonical symmetric endpoints. Unknown predicate versions and unregistered values refuse. A symmetric relationship preserves two separate entities. |
| `temporal.py` | Caller-supplied UTC-normalized recording instants and positive recording sequences. Valid time supports points, half-open intervals, approximate bounds, explicitly open bounds and unknown bounds. Matching returns definite, possible or none. Naive timestamps and definitely empty or reversed intervals are invalid. |
| `history.py` | An immutable, validated history for one partition. Referential checks require exact entity and evidence versions. Every evidence dependency precedes its consumer in recorded sequence, which rejects self-reference and indirect cycles without a recursive graph walk. Each claim has required supporting evidence of its stated origin. Optional and challenging evidence cannot substitute for that support. |
| `history.py` | Deterministic conflict pairs for validated revisions. Different positive values conflict only for single-valued predicates within the same subject and qualifier scope. Exact opposing propositions may also conflict. Definite and possible overlap stay distinct. No confidence, origin or recency rule chooses a winner. |

Observed, declared and inferred origins are explicit. A declaration requires attribution. An inference requires a versioned method, exact input references and limitation codes where applicable. A source version cannot silently change attribution or origin within a history. An assessed inference cannot exceed the lowest assessed required input. A required unassessed input means the result must remain unassessed. Source integrity and epistemic assessment are separate fields.

Recording order is partition-local. Equal wall-clock timestamps do not merge records. `History.applicable_claims` evaluates a valid instant separately from the recorded cursor. The caller can supply unavailable exact versions even when the recorded cursor is old. Suppression of required evidence or a required input withholds dependent assertions transitively. New assertions cannot depend on input that was already unavailable through a disposition when they were recorded.

## Correction, change over time and retraction

- **Correction** appends the next revision of the same subject and predicate lineage and an explicit supersession of the expected head. Both share one recorded position. A prior cursor can still see the previous assertion where the supplied exclusions permit it. Reapplying an identical correction is idempotent. A stale or inconsistent replacement refuses.
- **Change over time** records a different assertion under a new lineage for a definitely later, disjoint valid period. The earlier assertion remains part of the history. When the former interval was open or uncertain, the recorded boundary needs an explicit revision before the separate later assertion can be recorded through this helper.
- **Retraction** disposes of the expected head without a replacement. An identical retraction is idempotent. The lineage cannot be reopened by correction. A separately supported new assertion uses a new lineage.

The domain result is a new immutable history value. Atomic persistence, concurrent compare-and-set, durable idempotency keys and audit remain later-stage work.

## Design choices and deviations

- The approved schema sketches are implemented as Python types with runtime validation. Cross-record checks run when constructing `History`. Predicate version compatibility is exact because there is no approved mapping beyond version 1. Domain records therefore cannot silently migrate definitions.
- A replacement and its supersession share the same recording sequence and timestamp so a cursor cannot split the correction. Other claim/evidence records and standalone retractions have distinct sequences. Context and entity recording envelopes remain a persistence concern, as described by the schema.
- The closed registry currently admits the synthetic `writing` activity qualifier. `focused_minutes` requires an exact interval, which is part of its comparison scope. Distinct windows can coexist even when they overlap. Symmetric references must be in canonical endpoint order when submitted to a history.
- Corrections and retractions use their full immutable values for exact in-memory retry equality. Transactional retry identifiers, retention-clock enforcement, normalization of future external records, and current governance checks are outside this slice.
- The domain exposes only internal history views. They retain original provenance links, including optional evidence references. Stage 2 must construct a separate authorized projection and filter hidden evidence, entities, metadata and cursor positions before release. The caller-supplied exclusion set is a domain input, not proof of authorization or privacy state.

## Verification

The unchanged Pass 5A baseline reproduced **199 passed, 0 failed, 0 skipped** in an isolated Python 3.12 runtime. The final suite reported **232 passed, 0 failed, 0 skipped**. Both runs emitted the same 114 preexisting legacy deprecation warnings. The new synthetic suite adds 33 cases for malformed records, immutability, temporal edges and independent cursors, predicate constraints, cross-context and cross-owner identity, contradictory claims, deterministic ordering, exact provenance, ordinal uncertainty, dependency cycles, and revision behavior. Static checks restrict ontology imports to standard library and its own modules and check for implicit clock reads.

## Remaining work

Stage 2 would add inward application ports and synthetic command/query composition only after review. A later adapter must establish transaction and privacy frontier semantics, current consent and lifecycle checks, authorized projections, retention and deletion enforcement, and recoverable audit. No storage implementation, policy registration, interface route, historical admission, personal-data import or external execution was added. The root charters remain unchanged.
