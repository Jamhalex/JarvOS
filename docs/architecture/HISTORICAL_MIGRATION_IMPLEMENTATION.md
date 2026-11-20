# Architecture Pass 4C.4 · Historical migration implementation

**Status** · Synthetic capture, staging and reconciliation implemented. Owner-data capture and import are pending review. The implementation has no publication or live-store update path.

The [Historical Migration Design](HISTORICAL_MIGRATION_DESIGN.md) defines the authority boundary. The [Enforcement Specification](ENFORCEMENT_SPECIFICATION.md) and [Enforcement Implementation](ENFORCEMENT_IMPLEMENTATION.md) govern any future owner-data run.

## Implemented

| Component | Behavior |
| --- | --- |
| `jarvos.infrastructure.historical.capture` | Accepts explicitly declared source roots, relative paths, stream labels, schema profiles, and backup generations. Reads regular files through no-follow descriptors, checks source stability before sealing, bounds input size and count, and writes an owner-only, checksum-addressed capture. The immutable manifest records source paths, IDs, size, digest and declared lineage. It refuses linked sources, overlapping input/output roots and SQLite sources with active sidecars. |
| `jarvos.infrastructure.historical.parse` | Supports legacy receipt/confirmation JSON maps, consent/audit/Airlock/metadata JSONL, text audit, lifecycle snapshots, encrypted Data Core items and indexes, and the selected tables of a detached enforcement SQLite backup. JSON rejects duplicate keys and non-finite numbers and bounds depth, nodes, row size and record count. Encrypted records require offline keys and authenticate before parsing. The Data Core record identifier is recomputed. Detached backups are parsed from validated bytes in memory, without opening or updating a live database. |
| `jarvos.infrastructure.historical.staging` | Stages only provenance references and allowlisted historical metadata in a private SQLite file adjacent to the isolated capture. A capture-scoped source/position key checkpoints observations. Logical historical IDs use a keyed alias over installation, declared stream, schema family, record kind and original reference. Original references and byte/semantic digests remain available inside the restricted stage. Confirmation token IDs are aliased and declarations are excluded. |
| Reconciliation | Same-identity semantic duplicates are retained as observations and counted once in the accepted history. Conflicting versions quarantine; different namespaces remain independent. Revocation evidence is retained even in older captures and overrides grants for the same proven historical identity. Explicit legacy audit deletion suppresses matching same-stream audit observations. Backups or superseded generations do not become browse data. Opaque canonical tombstones are preserved and require resolution. |
| Historical lineage | Checks exact namespaced links among indexes, authenticated items, lifecycle event observations, transition records and staged effects. Detects conflicting state edges, terminal contradictions, missing events and incomplete projection. Compares canonical recorded claim start/outcome markers with claim state. A start without an outcome remains uncertain. No staged effect, computed lineage edge, or historical reversible flag makes a rollback or dispatch eligible. |
| Dry run and restart | `dry_run` validates a sealed capture and returns counts only from an in-memory stage. Disk staging commits each observation batch and checkpoint together. Final dispositions, suppression records, lineage and the completed report commit in one transaction. Interrupted runs resume against the same capture and parser/key-input signature. A finished retry returns the same report. Capture checksums are verified again before final reconciliation. |

The stage has no active receipt, session, challenge, claim, lifecycle-write or connector interfaces. Revocations and tombstones are staged as evidence and suppressions. The importer does not apply them to canonical authorization or write a historical read pointer. Source and captured payload bytes are never copied into the dry-run report. Raw capture copies remain sensitive and private. Quarantine is represented by a bounded disposition and reference to the same restricted capture, with no separate payload export.

## Synthetic usage

The caller supplies an explicit fixture source set and a disjoint, private workspace. The `quiescent` argument is an attestation that the caller controls the source freeze. It does not acquire application-specific locks.

```python
from pathlib import Path

from jarvos.infrastructure.historical.capture import Source, capture_sources
from jarvos.infrastructure.historical.staging import dry_run, stage

bundle = capture_sources(
    Path("/tmp/example-historical-workspace"),
    "fixture-installation",
    [Source(Path("/tmp/example-historical-fixtures"), "consent.jsonl",
            "fixture-consent-stream", "consent_jsonl")],
    quiescent=True,
)
report = dry_run(bundle)
checkpointed_report = stage(bundle, batch_size=200)
```

A future review should use supported format profiles and explicitly declare independent streams. For a SQLite source the caller must provide a consistent, detached backup and document its generation. SQLite backup inspection requires a Python/SQLite build with `deserialize` and trusted-schema controls. Other profiles do not require SQLite deserialization. Offline encryption keys are in-memory inputs keyed by source stream and are not copied to capture or staged observations.

## Verification

The isolated pre-change suite reproduced **178 passed, zero failed or skipped**, using Python 3.12 and the existing local fixtures. Final verification reported **189 passed, zero failed or skipped**, including 11 new synthetic migration tests. They cover:

- Source preservation, capture checksums, dry-run isolation, disjoint roots, linked paths, and detached SQLite sidecar requirements.
- Namespaced duplicate and conflict handling, unsupported and malformed rows, bounded row sizes, and exclusion of raw confirmation secrets.
- Stale backup suppression, monotonic revocation including a revocation without a grant, legacy deletion suppression, opaque canonical deletion intent and an uncertain started claim.
- Interruption before a batch checkpoint and before final reconciliation commit. Retrying preserves committed rows and produces the same sanitized report.
- Exact staged-effect and authenticated transition linkage, unresolved effect references, no rollback candidates, and byte-for-byte preservation of synthetic live authorization, lifecycle and backup inputs.

No tests capture actual owner records. External production execution remains disabled. No publication, compensation or rollback path was added.

## Readiness for an owner-approved migration

The implementation is ready for review and controlled synthetic rehearsals. Before authorizing capture of actual data:

1. Approve and verify the installation-specific source inventory, writer freeze, backup provenance, canonical generation and revocation/tombstone frontier. Source declarations and file digests establish capture identity only. They cannot authenticate a legacy actor or infer that two physical roots share a stream.
2. Review capture storage permissions, encryption at rest, retention and eventual removal of private raw copies. Support for larger sources or deeply nested snapshots requires a separately tested profile. The current implementation intentionally refuses or quarantines them at fixed limits.
3. Review unresolved cross-stream identity, opaque canonical tombstones and legacy deletion version coverage. The implementation does not guess ownership, convert inferred aliases into current authority, or certify a detached backup's freshness. Missing roots must be reported by the owner-approved source inventory procedure.
4. Design and review the historical read projections and the final frontier comparison separately. There is no publication adapter. The isolated stage deliberately uses a conservative zero-candidate rollback result because actual historical schemas often lack authenticated pre-images and full effect evidence. A structural claim or effect link is insufficient for recovery.

This pass stops before creating any capture of actual owner data or publishing a historical view.
