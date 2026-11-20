# JarvOS

JarvOS is a local-first, governed desktop project. The existing runtime exposes a narrow set of native-owner operations. The v0.1.0 candidate is a single-owner native Ubuntu desktop using Tauri 2 and Python 3.12. Production release, field qualification and the complete owner journey remain pending. [Constitution](Constitution.md), [Manifesto](Manifesto.md), [v0.1.0 MVP](docs/product/MVP_V0.1.0.md)

## Current technical references

- [Architecture baseline](docs/architecture/ARCHITECTURE_BASELINE.md)
- [Canonical operation inventory and refusals](docs/architecture/OPERATION_INVENTORY.md)
- [Release boundary and packaging prerequisites](docs/architecture/RELEASE_BOUNDARY.md)
- [Runtime root contract](docs/architecture/RUNTIME_ROOT_CONTRACT.md)
- [Production readiness and roadmap](docs/architecture/PRODUCTION_ENGINEERING_ROADMAP.md)

The installed owner CLI, dashboard, Heartbeat and narrow local policy/settings paths are described in the operation inventory. Legacy event commands and the cleartext event listener refuse protected operations. The desktop development hosts, browser extension and synthetic ontology, events, microkernel and interoperability profiles are outside the production selection.

## Development

Use Python 3.12 and an isolated development environment with no owner data. Install test dependencies from an approved local package source or wheelhouse, then run the suite. Existing integration fixtures use local loopback.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q
```

This is a development install. Native owner enrollment, key and TLS setup, and the installed application remain subject to the release and platform gates. WSL is for development only. [Consolidation findings and Pass 10 backlog](docs/architecture/CONSOLIDATION_REPORT.md)

## Historical material

The [Open House demo](docs/product/MVP.md), [legacy event architecture](docs/architecture/current_system.md), [action flow examples](docs/operations/FLOWS.md) and [old smoke checklist](docs/operations/TESTING.md) describe earlier behavior. Their event commands and demo responses are retained as historical evidence. Follow the current operation inventory for supported use.
