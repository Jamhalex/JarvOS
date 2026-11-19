# Target Architecture

The [Directory Map and Cleanup Plan](../DIRECTORY_MAP.md) defines migration ownership. See the [current system](current_system.md) for the event kernel in this checkout.

```text
JarvOS/
├── Constitution.md
├── Manifesto.md
├── README.md
├── pyproject.toml
├── config/
│   └── policy_packs/
├── docs/
│   ├── architecture/
│   ├── development/
│   ├── history/
│   ├── operations/
│   ├── policy/
│   └── product/
├── apps/
│   ├── desktop/
│   └── browser/
├── src/
│   └── jarvos/
│       ├── domain/
│       │   ├── ontology/
│       │   ├── consent/
│       │   └── actions/
│       ├── application/
│       ├── governance/
│       ├── infrastructure/
│       │   ├── storage/
│       │   ├── ingestion/
│       │   ├── connectors/
│       │   └── models/
│       └── interfaces/
│           ├── api/
│           └── cli/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── end_to_end/
│   └── fixtures/
├── scripts/
└── examples/
```

- Domain owns pure models and invariants, including consent and actions. Ontology semantics still need a design for claims, entities, relations, context, time and provenance.
- Application owns use cases and orchestration.
- Governance owns policy, risk, confirmation, consent enforcement and audit decisions. Consequential actions pass through governance before connector execution.
- Infrastructure owns encrypted storage adapters, ingestion, connectors and optional model adapters.
- Interfaces translate requests into application calls and present results. The desktop hosts and shared UI belong under `apps/desktop/`, and the Agent Smith extension belongs under `apps/browser/`.
- Tests and fixtures live outside production packages.
