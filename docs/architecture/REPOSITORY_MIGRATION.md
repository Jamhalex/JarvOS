# Repository Migration

This is the implementation record for the approved [module map](MODULE_MAP.md) and [target layout](target_architecture.md). Historical paths in the module map are migration inputs.

## Changes

- Production Python modules now install from `src/jarvos/`. Domain owns pure action, event, consent and preference records. The ontology directory is reserved.
- Browser and desktop assets are under `apps/`. The Python dashboard serves its packaged static assets. The Flask and SQLite prototypes, including SQL, templates, static files and the tracked demo database, are under `examples/`.
- Policy-pack JSON is maintained under `config/policy_packs/` and installed with the wheel. Schemas live with domain and readonly flow definitions live with Agent Smith. Tests, test helpers and fixtures live under `tests/`.
- Lifecycle storage, action-policy inputs, heartbeat storage, query storage and Airlock connector execution use explicitly supplied dependencies. Filesystem handler registration runs in application composition. The migration preserved existing record encodings, guard checks, audit formats and side-effect ordering.
- Five tracked, zero-byte root files were preserved under `docs/history/root-placeholders/`. Git associates `0`, `2` and `3` with the Operator Mode commit `6a11e46` and `LIST_DIR` and `READ_FILE` with commit `781c0bf`. Their purpose was not established. The sample `sandbox/hello.txt` stays at the existing default sandbox path. Generated egg-info was removed from source control and is now ignored.
- Checkout-based runtime defaults retain their legacy locations. `OMNISYSTEM_RUNTIME_DIR` continues to override them. The wheel resolves bundled resource files from its installation.

## Compatibility launchers

| Legacy module invoked with `python -m` | Current target |
| --- | --- |
| `omnisystem` | `jarvos.interfaces.cli.heartbeat` |
| `omnisystem.packages.jarvos.heartbeat_cli` | `jarvos.interfaces.cli.heartbeat` |
| `omnisystem.packages.jarvos.cli` | `jarvos.interfaces.cli.query` |
| `omnisystem.packages.agent_smith.cli` | `jarvos.interfaces.cli.agent_smith` |
| `omnisystem.packages.core.clients.jarvos` | `jarvos.interfaces.cli.event_client` |
| `omnisystem.packages.core.interfaces.api.server` | `jarvos.interfaces.api.event_server` |
| `omnisystem.packages.data_core.api.http` | `jarvos.interfaces.api.dashboard` |
| `omnisystem.tools.init_security` | `scripts/init_security.py` in the checkout |

The compatibility namespace delegates to the current entry points. In-repository launchers and service definitions invoke the new modules.

## Validation

| Stage | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Python 3.12 baseline | 131 | 1 | 11 |
| After relocation and TLS compatibility repair | 141 | 2 | 0 |
| Final | 143 | 0 | 0 |

The baseline status test and production dashboard used `ssl.wrap_socket`, removed in Python 3.12. Both now load the same certificates through a server `SSLContext`. The two newly exercised twin tests used 2025 timestamps outside their configured window. The tests now use current UTC timestamps. Production retention rules stayed in place. Integration tests used loopback fixtures and mock automation.

Editable installation, CLI entry points, compatibility delegates, wheel installation outside the checkout, installed resources, all 162 approved Python destinations, static import boundaries and Markdown links were checked. The desktop JavaScript and shell launchers and browser JavaScript were syntax-checked. Desktop packages and interactive browser workflows were outside the automated verification.

## Remaining architectural conflicts

- The legacy event bus, heartbeat and dashboard lifecycle retain distinct authorization and consent entry points. Consolidating their behavior requires an explicit compatibility decision for callers, receipt formats and audit history.
- The dashboard handler and some CLI commands still coordinate use cases directly. Airlock still owns some execution-time automation checks and storage coordination. Moving those calls behind narrower use cases requires preserving their decision and audit order.
- Governance audit facades still delegate directly to the shared storage sink. Legacy receipt and confirmation persistence still lives in governance modules. A future persistence split can reuse the lifecycle port pattern.
- Memory and twin projections remain application workflows. Identity profile and session vault storage retain their own lifecycles. The ontology awaits a separate design.
- Python 3.12 reports existing `datetime.utcnow` deprecation warnings.

## Complete repository tree

The tree lists source-controlled files and new migration files. It excludes Git internals, caches and build output.

```text
JarvOS/
├── apps/
│   ├── browser/
│   │   ├── background.js
│   │   ├── content_script.js
│   │   ├── manifest.json
│   │   ├── popup.html
│   │   └── popup.js
│   └── desktop/
│       ├── electron/
│       │   ├── main.js
│       │   ├── package.json
│       │   ├── preload.js
│       │   └── README.md
│       ├── purist/
│       │   ├── client/
│       │   │   └── README.md
│       │   ├── daemon/
│       │   │   ├── install_daemon.sh
│       │   │   └── jarvos-api.service
│       │   └── README.md
│       ├── shared/
│       │   └── api.js
│       ├── tauri2/
│       │   ├── public/
│       │   │   └── config.json
│       │   ├── src-tauri/
│       │   │   ├── src/
│       │   │   │   └── main.rs
│       │   │   ├── build.rs
│       │   │   ├── Cargo.toml
│       │   │   └── tauri.conf.json
│       │   ├── package.json
│       │   └── README.md
│       └── ui/
│           ├── public/
│           │   └── config.json
│           ├── src/
│           │   ├── components/
│           │   │   ├── AirlockPanel.jsx
│           │   │   ├── AuditPanel.jsx
│           │   │   ├── ChatPanel.jsx
│           │   │   ├── ConsentPanel.jsx
│           │   │   ├── ModelPanel.jsx
│           │   │   ├── Onboarding.jsx
│           │   │   ├── SettingsPanel.jsx
│           │   │   └── StatusPage.jsx
│           │   ├── App.jsx
│           │   ├── main.jsx
│           │   └── styles.css
│           ├── index.html
│           ├── package.json
│           ├── README.md
│           └── vite.config.js
├── config/
│   └── policy_packs/
│       ├── child_safe.json
│       ├── default.json
│       ├── finance.json
│       ├── health.json
│       └── work.json
├── docs/
│   ├── architecture/
│   │   ├── current_system.md
│   │   ├── events.md
│   │   ├── MODULE_MAP.md
│   │   ├── REPOSITORY_MIGRATION.md
│   │   ├── state_machine_contract.md
│   │   ├── target_architecture.md
│   │   └── TEMPORALITY.md
│   ├── development/
│   │   ├── BRANCHING.md
│   │   ├── MVP_POLICY.md
│   │   └── ui.md
│   ├── history/
│   │   ├── root-placeholders/
│   │   │   ├── 0
│   │   │   ├── 2
│   │   │   ├── 3
│   │   │   ├── LIST_DIR
│   │   │   └── READ_FILE
│   │   ├── migration_20251219.md
│   │   ├── omnisystem_component_overview.md
│   │   ├── omnisystem_readme.md
│   │   └── omnisystem_ui_readme.md
│   ├── operations/
│   │   ├── chaos_pass.md
│   │   ├── FLOWS.md
│   │   ├── heartbeat_cli.md
│   │   ├── jarvos_wake.md
│   │   └── TESTING.md
│   ├── policy/
│   │   ├── dsar.md
│   │   ├── negotiation.md
│   │   ├── policy.md
│   │   └── vault.md
│   ├── product/
│   │   └── MVP.md
│   └── DIRECTORY_MAP.md
├── examples/
│   ├── legacy_data_core/
│   │   ├── app.py
│   │   ├── db.py
│   │   ├── omnishell.py
│   │   ├── README.md
│   │   └── schema.sql
│   └── legacy_ui/
│       ├── data/
│       │   └── omnisystem.db
│       ├── static/
│       │   ├── icons/
│       │   │   ├── icon-192.png
│       │   │   └── icon-512.png
│       │   ├── app.css
│       │   ├── app.js
│       │   ├── manifest.webmanifest
│       │   └── sw.js
│       ├── templates/
│       │   └── index.html
│       ├── app.py
│       ├── db.py
│       ├── jarvos_mock.py
│       ├── jarvos_reasoner.py
│       ├── omnishell.py
│       ├── README.md
│       └── schema.sql
├── sandbox/
│   └── hello.txt
├── scripts/
│   ├── desktop/
│   │   ├── backup_pc.ps1
│   │   └── backup_pc.sh
│   ├── git/
│   │   └── where-am-i.sh
│   ├── importers/
│   │   ├── google_takeout_import.py
│   │   ├── photos_import.py
│   │   └── whatsapp_import.py
│   ├── mobile/
│   │   └── termux_backup.sh
│   ├── .gitkeep
│   ├── desktop_dev.sh
│   ├── init_security.py
│   └── run_kernel_test.py
├── src/
│   ├── jarvos/
│   │   ├── application/
│   │   │   ├── actions/
│   │   │   │   ├── __init__.py
│   │   │   │   └── export.py
│   │   │   ├── agent_smith/
│   │   │   │   ├── flows/
│   │   │   │   │   ├── DSAR_META_READONLY.json
│   │   │   │   │   └── OPT_OUT_ADS_READONLY.json
│   │   │   │   ├── counter_terms_templates.py
│   │   │   │   ├── intake.py
│   │   │   │   └── negotiation_plans.py
│   │   │   ├── airlock/
│   │   │   │   ├── composition.py
│   │   │   │   └── engine.py
│   │   │   ├── dsar/
│   │   │   │   ├── templates.py
│   │   │   │   └── workflow.py
│   │   │   ├── memory/
│   │   │   │   └── analysis.py
│   │   │   ├── twin/
│   │   │   │   └── builder.py
│   │   │   ├── action_authorization.py
│   │   │   ├── config.py
│   │   │   ├── data_core_port.py
│   │   │   ├── event_bus.py
│   │   │   ├── filesystem_registration.py
│   │   │   ├── heartbeat.py
│   │   │   ├── heartbeat_composition.py
│   │   │   ├── insight_response.py
│   │   │   ├── lifecycle.py
│   │   │   ├── llm_router.py
│   │   │   ├── query_composition.py
│   │   │   ├── query_engine.py
│   │   │   ├── registry.py
│   │   │   └── result_schema.py
│   │   ├── domain/
│   │   │   ├── actions/
│   │   │   │   ├── action_plan.py
│   │   │   │   ├── agent_event.py
│   │   │   │   ├── flow_spec.py
│   │   │   │   ├── intent.py
│   │   │   │   ├── intervention.py
│   │   │   │   ├── runtime_contracts.py
│   │   │   │   └── schema.py
│   │   │   ├── consent/
│   │   │   │   ├── dsar.py
│   │   │   │   ├── identity_profile.py
│   │   │   │   ├── mode_types.py
│   │   │   │   ├── owner_claim.py
│   │   │   │   ├── preferences.py
│   │   │   │   └── site_profile.py
│   │   │   ├── ontology/
│   │   │   │   └── .gitkeep
│   │   │   ├── schemas/
│   │   │   │   ├── .gitkeep
│   │   │   │   ├── action_plan.schema.json
│   │   │   │   ├── dsar_case.schema.json
│   │   │   │   ├── flow_spec.schema.json
│   │   │   │   ├── intervention.schema.json
│   │   │   │   ├── owner_claim.schema.json
│   │   │   │   ├── site_profile.schema.json
│   │   │   │   └── twin_feature.schema.json
│   │   │   ├── identity.py
│   │   │   └── memory.py
│   │   ├── governance/
│   │   │   ├── airlock/
│   │   │   │   └── capabilities.py
│   │   │   ├── immune/
│   │   │   │   ├── countermeasures.py
│   │   │   │   └── triggers.py
│   │   │   ├── kernel/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── action_gate.py
│   │   │   │   ├── audit.py
│   │   │   │   ├── channels.py
│   │   │   │   ├── confirm.py
│   │   │   │   ├── consent.py
│   │   │   │   ├── gate.py
│   │   │   │   ├── policy.py
│   │   │   │   ├── policy_gate.py
│   │   │   │   ├── resonance.py
│   │   │   │   ├── state.py
│   │   │   │   └── state_machine.py
│   │   │   ├── allowlist.py
│   │   │   ├── consent_audit.py
│   │   │   ├── mode_policy.py
│   │   │   ├── negotiation.py
│   │   │   ├── ownership.py
│   │   │   ├── recommendations.py
│   │   │   ├── risk_score.py
│   │   │   └── sensitivity.py
│   │   ├── infrastructure/
│   │   │   ├── connectors/
│   │   │   │   ├── agent_smith/
│   │   │   │   │   ├── clauses.py
│   │   │   │   │   └── proposer.py
│   │   │   │   ├── automation.py
│   │   │   │   ├── credentials.py
│   │   │   │   ├── email.py
│   │   │   │   ├── filesystem.py
│   │   │   │   └── http.py
│   │   │   ├── ingestion/
│   │   │   │   ├── folder.py
│   │   │   │   └── guarded_folder.py
│   │   │   ├── models/
│   │   │   │   └── .gitkeep
│   │   │   └── storage/
│   │   │       ├── data_access/
│   │   │       │   ├── __init__.py
│   │   │       │   └── data_core.py
│   │   │       ├── access_guard.py
│   │   │       ├── airlock.py
│   │   │       ├── allowlist.py
│   │   │       ├── audit_access.py
│   │   │       ├── audit_journal.py
│   │   │       ├── blobs.py
│   │   │       ├── crypto.py
│   │   │       ├── derived_features.py
│   │   │       ├── dsar.py
│   │   │       ├── hashing.py
│   │   │       ├── heartbeat_state.py
│   │   │       ├── identity_profile.py
│   │   │       ├── immune_state.py
│   │   │       ├── interventions.py
│   │   │       ├── lifecycle.py
│   │   │       ├── memory_log.py
│   │   │       ├── mode_state.py
│   │   │       ├── policy_packs.py
│   │   │       ├── preferences.py
│   │   │       ├── records.py
│   │   │       ├── reputation.py
│   │   │       ├── runtime_data_core.py
│   │   │       └── session_vault.py
│   │   ├── interfaces/
│   │   │   ├── api/
│   │   │   │   ├── static/
│   │   │   │   │   ├── app.js
│   │   │   │   │   ├── index.html
│   │   │   │   │   ├── status.html
│   │   │   │   │   ├── status.js
│   │   │   │   │   └── styles.css
│   │   │   │   ├── __init__.py
│   │   │   │   ├── dashboard.py
│   │   │   │   └── event_server.py
│   │   │   ├── cli/
│   │   │   │   ├── agent_smith.py
│   │   │   │   ├── event_client.py
│   │   │   │   ├── heartbeat.py
│   │   │   │   └── query.py
│   │   │   └── __init__.py
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   └── paths.py
│   └── omnisystem/
│       ├── packages/
│       │   ├── agent_smith/
│       │   │   └── cli.py
│       │   ├── core/
│       │   │   ├── clients/
│       │   │   │   └── jarvos.py
│       │   │   └── interfaces/
│       │   │       └── api/
│       │   │           └── server.py
│       │   ├── data_core/
│       │   │   └── api/
│       │   │       └── http.py
│       │   └── jarvos/
│       │       ├── cli.py
│       │       └── heartbeat_cli.py
│       ├── tools/
│       │   └── init_security.py
│       ├── __init__.py
│       └── __main__.py
├── tests/
│   ├── end_to_end/
│   │   └── .gitkeep
│   ├── fixtures/
│   │   ├── events/
│   │   │   ├── cookie_accepted.json
│   │   │   ├── dsar_create_low_conf.json
│   │   │   ├── dsar_create_no_consent.json
│   │   │   ├── dsar_create_ok.json
│   │   │   ├── dsar_ingest_export.json
│   │   │   ├── import_takeout_folder.json
│   │   │   ├── ingest_folder_allow.json
│   │   │   ├── ingest_folder_copy_allow.json
│   │   │   ├── ingest_folder_degrade.json
│   │   │   ├── ingest_folder_refuse.json
│   │   │   ├── ingest_zip.json
│   │   │   ├── negotiation_cookie_marketing.json
│   │   │   ├── negotiation_cookie_necessary.json
│   │   │   ├── negotiation_tos_sell.json
│   │   │   ├── ownership_domain_match.json
│   │   │   ├── ownership_filepath.json
│   │   │   ├── policy_cookie_low_conf.json
│   │   │   ├── policy_sanctuary_cookie.json
│   │   │   └── policy_takeout_low_conf.json
│   │   ├── exports/
│   │   │   └── dsar_export.zip
│   │   ├── folders/
│   │   │   ├── basic/
│   │   │   │   ├── data.csv
│   │   │   │   └── notes.txt
│   │   │   └── health/
│   │   │       └── medical_report.txt
│   │   ├── mock_site/
│   │   │   └── index.html
│   │   ├── takeout/
│   │   │   └── Takeout/
│   │   │       ├── Google Photos/
│   │   │       │   └── album1/
│   │   │       │       └── photo1.jpg
│   │   │       └── YouTube/
│   │   │           └── history.txt
│   │   └── zips/
│   │       └── sample.zip
│   ├── helpers/
│   │   ├── __init__.py
│   │   └── runtime.py
│   ├── integration/
│   │   ├── test_airlock_automation.py
│   │   ├── test_airlock_flow.py
│   │   ├── test_airlock_http.py
│   │   ├── test_control_room_flow.py
│   │   ├── test_cookie_accepted.py
│   │   ├── test_dashboard_api.py
│   │   ├── test_dsar_workflow.py
│   │   ├── test_external_action_gate.py
│   │   ├── test_immune_system.py
│   │   ├── test_import_takeout_folder.py
│   │   ├── test_ingest_folder_flow.py
│   │   ├── test_ingest_zip.py
│   │   ├── test_jarvos_memory_guard.py
│   │   ├── test_jarvos_wake.py
│   │   ├── test_memory_logging.py
│   │   ├── test_modes_behavior.py
│   │   ├── test_negotiation_flow.py
│   │   ├── test_owner_claims.py
│   │   ├── test_pipeline.py
│   │   ├── test_policy_gates.py
│   │   ├── test_risk_engine.py
│   │   ├── test_status_dashboard_api.py
│   │   └── test_twin_builder.py
│   ├── unit/
│   │   ├── test_agent_smith_proposer.py
│   │   ├── test_automation_redaction.py
│   │   ├── test_blob_store.py
│   │   ├── test_bundles.py
│   │   ├── test_confirm.py
│   │   ├── test_data_access_guard.py
│   │   ├── test_data_core_ids.py
│   │   ├── test_event_idempotency.py
│   │   ├── test_gate.py
│   │   ├── test_ingest_folder.py
│   │   ├── test_jarvos_consent_receipts.py
│   │   ├── test_jarvos_filesystem_actions.py
│   │   ├── test_jarvos_heartbeat_cli.py
│   │   ├── test_jarvos_heartbeat_cli_fs_refuse.py
│   │   ├── test_jarvos_operator_mode.py
│   │   ├── test_llm_router.py
│   │   ├── test_memory_log_store.py
│   │   ├── test_mode_policy.py
│   │   ├── test_mode_state.py
│   │   ├── test_outbox_effects.py
│   │   ├── test_policy_gate.py
│   │   ├── test_review_cli_output.py
│   │   ├── test_review_write.py
│   │   ├── test_self_review.py
│   │   ├── test_sensitivity.py
│   │   ├── test_session_vault.py
│   │   ├── test_state_machine_chaos.py
│   │   ├── test_state_machine_transitions.py
│   │   └── test_transactional_writes.py
│   ├── .gitkeep
│   └── __init__.py
├── .gitignore
├── Constitution.md
├── Manifesto.md
├── pyproject.toml
├── README.md
└── VERSION
```
