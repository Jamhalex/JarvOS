# Architecture Pass 6D · Synthetic event replay, privacy and recovery

**Status · Ready for architectural review.** Replay reconstructs one local synthetic occurrence projection from fixed committed stream prefixes. A test policy supplies current privacy state and a test witness supplies independent checkpoint continuity. No production runtime, worker or interface registers either adapter. [Architecture](EVENT_ARCHITECTURE_DESIGN.md), [Event contracts](EVENT_CONTRACTS.md), [Implementation plan](EVENT_IMPLEMENTATION_PLAN.md), [Pure event contracts](EVENT_DOMAIN_IMPLEMENTATION.md), [Transactional delivery](EVENT_DELIVERY_IMPLEMENTATION.md), [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Replay boundaries

| Boundary | Implemented behavior |
| --- | --- |
| Scope | A closed, exact subscription set of up to 16 streams shares an installation, namespace, context, consumer, purpose and projection version. The adapter resolves scope from fixture composition and requires an exact matching policy view. It refuses mixed-context plans. |
| Source | Start pins a deterministic stream vector of allocated tails and ciphertext anchors. New appends are outside the generation. Scan verifies the Stage 6C event, source mutation and audit intent in stream order. Release checks the pinned tails, anchor continuity and contiguous position counts. A generation has at most 1,024 input positions. |
| Work limits | The authenticated plan fixes a record, byte and elapsed-time budget per step. Byte accounting charges the ciphertext of each event, source mutation and audit intent. The elapsed-time check is cooperative at record boundaries and before replacement. SQLite lock acquisition has its own bounded timeout. Source anchor checks, checkpoint I/O and final graph verification have separate fixed size bounds. |
| Projection | The candidate stores bounded staging data separately from the active generation in an authenticated replay state row. Completion resolves the causal graph, then replaces the active generation and clears the candidate in one SQLite transaction. An older candidate cannot publish after supersession. A repeated completion can acknowledge the same active generation after current checks. |
| Schema | The closed replay profile accepts lifecycle v1 and privacy suppression v1 and v2. Translation explicitly maps the latter's v1 frontier revision to the v2 privacy revision without adding meaning, changing identity or changing the stored original. Checkpoints pin the translation profile version. Unsupported or incompatible shapes refuse. |

[Replay contracts and translation](../../src/jarvos/application/events/replay.py), [Replay adapter](../../src/jarvos/infrastructure/storage/event_replay.py)

## Privacy and release

The injected policy serializes an exact operational lifecycle, scoped consent and current privacy frontier through each commit or release. The fixture must advance the frontier on lifecycle, consent, visibility, retention-policy or suppression changes and supply trusted UTC time. The adapter requires an explicit allowed visibility reference and finite retention proof for each otherwise admitted event. Visibility ends at the retention deadline. The active generation is withheld as soon as a visible input expires or the privacy frontier changes. A new replay derives the view using the current restrictions.

Suppression uses exact event IDs within the current partition. Causation references are treated as dependencies. The graph propagates withholding across descendants, including across streams in the same partition. Missing dependencies, cycles and inconsistent input block replacement. Stage 6D consumes the policy's existing restrictions. Historical suppression and transition facts confer no privacy or lifecycle authority. Replay does not issue commands or change the source, audit, request or authority tables.

The released page contains only admitted opaque event IDs and kinds. Causal dependencies precede their dependents, and ready entries use the fixed stream order as a deterministic tie-breaker. Counts, offsets and continuation flags are computed after filtering. Withheld inputs contribute no identifiers, sequence offsets, expiry hints or diagnostic fields to the page. A protected read without sufficient proof yields a generic unavailable result. Generation IDs and pause/completion status are internal controls for the trusted test driver. Pages use visible offsets and each read is independently guarded. There is no cross-generation snapshot cursor.

## Checkpointing and recovery

Replay uses a separately versioned table in the synthetic Stage 6C database. It seals the scope-bound replay state with the approved authenticated encryption helper. The state includes the fixed input vector, offsets, original fact versions in staged records, limits, policy frontier and active or pending generation. The independent witness commits to the exact state. It detects restoration of an older authentic database or checkpoint when it still holds the current commitment. Witness and source verification also reject a current checkpoint paired with a restored source below its recorded watermark.

The lock order is the injected policy guard, SQLite writer transaction and then the independent witness. The witness remains held through SQLite commit and finalization. A fault before witness preparation rolls back and can be retried from the prior checkpoint. After SQLite commits, a matching preparation can be finalized on reopen. A prepared witness paired with a prior SQLite image is ambiguous and stays closed. The synthetic adapter does not clear that preparation automatically. The prior active generation can serve during a rebuild only while its own privacy, witness and source check remain valid.

The witness fixture is independently held in memory and survives adapter reopen during tests. Production restart, power-loss durability, witness loss, a joint rollback of SQLite and its witness, and source changes outside observed prefixes still require qualification. Source rows are authenticated when scanned. Release checks the witnessed replay result and source prefix anchors and counts under the Stage 6C append-only assumption. A fresh full audit of the source remains separate. This stage also leaves production key custody, trusted clocks, canonical coordination and approved repair of ambiguous preparations for future review.

The Stage 6C raw delivery API remains a static synthetic fixture. The Stage 6D projection interface exposes no raw delivery rows or execution ports. Production ontology and external execution remain disabled.

## Validation

The unchanged baseline reproduced **339 passed, 0 failed, 0 skipped**. The final isolated suite passed **363 tests, with zero failures or skips**. Both full runs reported 114 existing deprecation warnings. The focused replay, delivery, contract and boundary run passed **65 tests**, including 24 new replay cases. The tests cover fixed watermarks, restart and completion retries, record/byte/time limits, lifecycle and consent changes, retention expiry, transitive suppression, context isolation, hidden-page equivalence, stale restores, gaps and missing dependencies, conflicting identities, atomic replacement and zero command or execution calls. [Replay tests](../../tests/unit/test_event_replay.py)

Both root charters were preserved. Nothing was committed or pushed. **Stop for architectural approval before Pass 6E.**
