# Architecture Pass 7D · Existing read-only service integration

Pass 7D binds one existing exact Data Core item read through a test-only composition. The slice corresponds to the existing `GET /data-core/items/{64-hex-id}` operation. Dashboard routing, CLI entry points, production composition, and the canonical governance implementation were preserved. [Microkernel design](MICROKERNEL_DESIGN.md), [Subsystem contracts](SUBSYSTEM_CONTRACTS.md), [Implementation plan](MICROKERNEL_IMPLEMENTATION_PLAN.md), [Pass 7B contracts](MICROKERNEL_CONTRACTS_IMPLEMENTATION.md), [Pass 7C lifecycle](MICROKERNEL_LIFECYCLE_IMPLEMENTATION.md)

## Service binding and admission

`data-core.item-read` v1.0 is a runtime-checkable Python protocol with one method, `read_item`. Its frozen request carries the exact record ID and request-scoped bearer and receipt fields. The result retains the existing status and body, including the canonical audit ID on success.

The synthetic profile pins the façade's required reader slot to one governed provider at v1.0. Both the façade and the provider acquire generation-bound leases at entry. The provider takes the existing lifecycle writer lock, resolves the bearer and current lifecycle state, and calls the existing `_read_resource` use case with the fixed item prefix. It passes through the returned status and body or the original exception. [Read port](../../src/jarvos/application/data_core_item_read.py), [Synthetic profile](../../tests/helpers/microkernel_item_read.py), [Governed read](../../src/jarvos/application/local_reads.py)

A disabled provider excludes the dependent façade from readiness. A handle from a shut-down generation refuses even after a replacement starts. Both cases are checked before authorization or storage access, and the composition has a single path to the read use case.

## Governance and behavioral parity

The current dashboard handler and candidate ran against independently initialized installations with separate encrypted record stores, keys, verified owner sessions, receipts, and audit journals. The comparison exercised the protected handler under its existing writer lock. It matched returned statuses and record payloads, exact refusal and failure exceptions, storage calls, and canonical audit kind, actor and receipt linkage. Each successful response's audit ID was verified against its own journal before comparing the two installations.

| Boundary | Evidence |
| --- | --- |
| Identity, scope and isolation | Exact owner reads succeed. Forged identity, a different session, a foreign installation's credentials or receipt, an incorrect resource, and a different scope refuse. The foreign installation contains the same record ID. |
| Consent validity and lifecycle | Missing, expired and withdrawn receipts refuse. A previously successful handle rechecks withdrawal on its next call. PAUSED, REVOKED, and invalid operational context withhold the record. |
| Mandatory audit and storage | The storage spy verifies the canonical audit row is committed before record access. A SQLite journal insert failure withholds the record before storage access. Removing the Core access token preserves the existing guarded storage failure. An authorized missing item preserves the 404 body. |
| Independent canonical protections | With the read dependency disabled or the read handle stale, the existing owner transition still revokes the system. In REVOKED, canonical owner audit, consent inspection, receipt withdrawal and eligible vault deletion remain available. The terminal privacy operations leave the lifecycle snapshot unchanged. |

Readiness and service generation carry no permission evidence. The profile delegates existing consent lifetime, lifecycle, installation isolation, and storage controls to the same canonical boundaries. Synthetic tests observed zero execution claims. [Enforcement specification](ENFORCEMENT_SPECIFICATION.md), [Parity tests](../../tests/integration/test_microkernel_item_read.py)

## Validation and limitations

- The pre-change suite reproduced **431 passing tests**, with zero failures or skips and 114 existing deprecation warnings.
- Added **20 synthetic cases** consisting of 17 paired behavior and audit comparisons, two fail-closed and protective-operation cases, and a live-handle consent recheck.
- The full suite passed **451 tests**, with zero failures or skips and the same 114 deprecation warnings.
- The wheel built and installed offline. All seven existing console targets imported successfully, the dashboard asset and new port were packaged, and the synthetic composition was absent from the wheel.

The comparison covers the existing protected handler's result and exception boundary. TLS, native request handling, and error rendering remain in the existing dashboard path. The slice has no candidate route. Context coverage is the current installation, session, resource and lifecycle isolation. The existing exact-item path checks receipt validity and guarded storage access and exposes no separate record-level retention or ontology-context policy to this composition. This pass adds no new policy, retention evaluator, collection read, or event or ontology binding.

Both root charters were verified byte-for-byte. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

**Stop for architectural approval before Pass 7E.**
