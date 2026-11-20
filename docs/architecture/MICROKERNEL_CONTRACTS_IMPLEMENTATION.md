# Architecture Pass 7B · Microkernel contracts and graph validation

Pass 7B implements a static composition planner in `jarvos.application.microkernel`. The only profile exercised is synthetic and lives in the unit tests. Existing entry points, production composition, governance code, and both root charters were preserved. [Microkernel design](MICROKERNEL_DESIGN.md), [Subsystem contracts](SUBSYSTEM_CONTRACTS.md), [Implementation plan](MICROKERNEL_IMPLEMENTATION_PLAN.md), [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md)

## Contracts

| Contract | Implementation |
| --- | --- |
| Subsystem manifest | Frozen declarations pin schema v1, a namespaced subsystem ID, and a three-component implementation version. They declare offered services, named dependency slots, capability metadata, configuration, and a core or optional startup class. |
| Service contract | A namespaced service ID and exact major/minor version identify a Python `Protocol` interface. The synthetic label reader uses frozen request and result records. |
| Dependency and binding | Each slot names an approved provider and service, accepted versions, and whether the dependency is required. The profile can pin one exact provider and version per slot. The plan records either a typed service contract or an explicit absence reason. |
| Closed composition profile | A frozen allowlist contains subsystem manifests, explicit callable references with factory versions, binding pins, and reviewed capability declarations. Configuration can supply declared option values and disable declared optional subsystems. |
| Configuration | Option names, required fields, exact scalar types, and declared choices are checked before planning, including for disabled entries. String options require a reviewed choice list. The plan snapshots accepted values in immutable tuples. |

Tuple-valued declarations snapshot their input collections. Validation accepts one profile supplied directly by reviewed code. The synthetic profile has no configuration-driven loader or connection to a production launcher. [Contract definitions](../../src/jarvos/application/microkernel/contracts.py), [Synthetic fixture](../../tests/unit/test_microkernel_graph.py)

## Graph validation

1. Validate manifest identity, versions, factories, configuration and capability metadata. Reject duplicate subsystem IDs, slot names and pins, unknown referenced subsystem IDs and pins for unknown slots. A service ID has one provider across the entire profile, including disabled entries. The same provider may offer several distinct versions.
2. Resolve each pin against the reviewed provider, declared accepted versions and exact offered version. A pin cannot select a different provider or negotiate a different version. Reject a cycle over any resolved bindings, including optional edges and declarations for disabled subsystems.
3. Walk the graph provider-first. Record direct absence as a missing binding or incompatible contract. Mark a resolved slot whose provider is unavailable as provider unavailable. A required failure makes the consumer unavailable and propagates to its required dependents. Optional absence leaves the consumer eligible. Each slot keeps its own result, and the subsystem status uses the first failed required slot by slot name unless that subsystem was explicitly disabled.
4. Topologically order the available graph using the lexicographically smallest ready subsystem ID at each step. Shutdown reverses that order. The resulting orders describe the available static subset and carry no runtime readiness guarantee.

Structural violations and invalid configuration raise `InvalidComposition` before the planner returns. Missing or incompatible dependencies appear explicitly in the result and exclude affected required consumers from both orders while independent subsystems remain eligible. [Graph validator](../../src/jarvos/application/microkernel/graph.py)

## Authority and limits

Capability declarations are reviewed metadata. The validator matches each declaration to its exact reviewed metadata and verifies that the declaring subsystem owns the service. Availability and binding decisions do not use capability metadata as evidence. Canonical governance retains responsibility for permission, identity, lifecycle, consent, confirmation, claims, privacy and audit at the existing guarded boundaries. [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

Validation invokes no factory and opens no resource. Protocol references describe expected interfaces. Runtime adapter conformance, factory invocation, resource management, readiness, admission, failure recovery and cleanup are outside Pass 7B. Protected operation mappings and event or projection bindings have no active profile in this pass. There is no dynamic loading, generic dispatch, autonomous execution, external execution, or production ontology or event activation.

## Validation results

- Pre-change baseline in an isolated Python 3.12 copy passed **381 tests**, with zero failures or skips and 114 existing deprecation warnings. Existing integrations used local loopback.
- The **29 synthetic cases** cover valid graphs and exact typed pins, required and optional cycles, provider ambiguity, missing required bindings, explicit optional absence, incompatible contract versions, transitive unavailability, invalid configuration, deterministic ordering, immutable snapshots, closed profile declarations, and capability review. The synthetic factories fail the test if called.
- The full Pass 7B suite in the same isolated Python 3.12 environment passed **410 tests**, with zero failures or skips and the same 114 deprecation warnings.

**Stop for architectural approval before Pass 7C.**
