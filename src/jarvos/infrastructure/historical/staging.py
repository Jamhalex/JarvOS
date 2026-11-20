"""Transactional staging and sanitized reconciliation for immutable capture bundles."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_bytes
import sqlite3
import stat

from jarvos.infrastructure.historical.capture import MigrationError, canonical, load_capture, private_directory
from jarvos.infrastructure.historical.parse import alias, observations


TRANSFORM_VERSION = 1
MAX_OBSERVATIONS = 50000
SOURCE_FAMILIES = {
    "consent_map": "data_source_receipts",
    "consent_jsonl": "runtime_consent_ledger",
    "audit_text": "legacy_audit_text",
    "audit_jsonl": "runtime_audit_ledger",
    "confirmation_map": "confirmation_store",
    "airlock_jsonl": "airlock_plans",
    "enforcement_backup": "canonical_evidence",
    "metadata_jsonl": "record_metadata",
    "snapshot": "guarded_history",
    "encrypted_item": "guarded_history",
    "encrypted_index": "guarded_history",
}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS run (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    signature TEXT NOT NULL,
    alias_key BLOB NOT NULL,
    report TEXT
);
CREATE TABLE IF NOT EXISTS checkpoints (
    source INTEGER PRIMARY KEY, position INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    source INTEGER NOT NULL, position INTEGER NOT NULL, cursor TEXT NOT NULL,
    namespace TEXT NOT NULL, logical_id TEXT NOT NULL, original_ref TEXT NOT NULL,
    kind TEXT NOT NULL, subtype TEXT NOT NULL, raw_hash TEXT NOT NULL, semantic_hash TEXT NOT NULL,
    details TEXT NOT NULL, problem TEXT NOT NULL, authenticated INTEGER NOT NULL,
    PRIMARY KEY (source, position)
);
CREATE TABLE IF NOT EXISTS dispositions (
    source INTEGER NOT NULL, position INTEGER NOT NULL, result TEXT NOT NULL,
    reason TEXT NOT NULL, PRIMARY KEY (source, position)
);
CREATE TABLE IF NOT EXISTS suppressions (
    namespace TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL,
    reason TEXT NOT NULL, PRIMARY KEY (namespace, kind, target, reason)
);
CREATE TABLE IF NOT EXISTS lineage (
    source INTEGER NOT NULL, position INTEGER NOT NULL, edge TEXT NOT NULL,
    target_source INTEGER, target_position INTEGER, result TEXT NOT NULL,
    PRIMARY KEY (source, position, edge)
);
"""
_STAGE_TABLES = {"run", "checkpoints", "observations", "dispositions", "suppressions", "lineage"}


def _open_stage(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise MigrationError("Historical staging file must be private")
    finally:
        os.close(fd)
    if info.st_size:
        # Inspect without recovering another database's journal or creating sidecars.
        existing = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            objects = set(map(tuple, existing.execute(
                "SELECT name, type FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
            )))
        finally:
            existing.close()
        if objects != {(name, "table") for name in _STAGE_TABLES}:
            raise MigrationError("Historical staging destination contains a different database")

    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        if not info.st_size:
            db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "\nCOMMIT;")
    except BaseException:
        db.close()
        raise
    return db


def _initialize(db, signature):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR IGNORE INTO run VALUES (1, ?, ?, NULL)", (signature, token_bytes(32)))
        row = db.execute("SELECT * FROM run WHERE id=1").fetchone()
        if row["signature"] != signature:
            raise MigrationError("Capture or parser inputs changed; a new staging run is required")
        return row["alias_key"], row["report"]


def _commit_batch(db, source, start, rows):
    with db:
        db.execute("BEGIN IMMEDIATE")
        former = db.execute("SELECT position FROM checkpoints WHERE source=?", (source,)).fetchone()
        current = former["position"] if former else 0
        if current != start:
            raise MigrationError("Another writer advanced the isolated import checkpoint")
        total = db.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
        if total + len(rows) > MAX_OBSERVATIONS:
            raise MigrationError("Capture exceeds total observation limit")
        db.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        db.execute("INSERT OR REPLACE INTO checkpoints VALUES (?, ?)", (source, start + len(rows)))


def _stage_source(db, key, manifest, blobs, number, batch_size, encryption_keys):
    source = manifest["sources"][number]
    namespace = canonical([manifest["installation"], source["stream"], SOURCE_FAMILIES[source["profile"]]])
    checkpoint = db.execute("SELECT position FROM checkpoints WHERE source=?", (number,)).fetchone()
    start = checkpoint["position"] if checkpoint else 0
    checksum = source["sha256"]
    rows = []
    parsed = observations(source, blobs[checksum], key, encryption_keys.get(source["stream"]))
    for position, item in enumerate(parsed):
        if position < start:
            continue
        original = item.original
        if not original:
            original = "cursor:" + alias(key, canonical([
                namespace, source["profile"], source["generation"], source["relative"], item.cursor,
            ]))
        logical_id = alias(key, canonical([namespace, item.kind, original]))
        rows.append((
            number, position, item.cursor, namespace, logical_id, original, item.kind, item.subtype,
            item.raw_hash, item.semantic_hash or item.raw_hash, canonical(item.details), item.problem, item.authenticated,
        ))
        if len(rows) == batch_size:
            _commit_batch(db, number, start, rows)
            start += len(rows)
            rows = []
    if rows:
        _commit_batch(db, number, start, rows)


def _reconcile(rows, sources):
    newest = defaultdict(int)
    for source in sources:
        newest[source["stream"], source["profile"]] = max(
            newest[source["stream"], source["profile"]], source["generation"],
        )
    def is_backup(row):
        source = sources[row["source"]]
        return source["backup"] or source["generation"] < newest[source["stream"], source["profile"]]

    identity = defaultdict(list)
    lookup = defaultdict(list)
    dispositions, suppressions, holds = {}, set(), set()
    for row in rows:
        record = row["source"], row["position"]
        if row["problem"]:
            dispositions[record] = ("quarantined", row["problem"])
            holds.add((row["namespace"], "source_gap"))
            continue
        identity[row["logical_id"], row["subtype"]].append(row)
        lookup[row["namespace"], row["kind"], row["original_ref"]].append(row)
        if row["kind"] == "consent" and row["subtype"] == "revocation":
            suppressions.add((row["namespace"], "consent", row["original_ref"], "revoked"))
        if row["kind"] == "deletion":
            details = json.loads(row["details"])
            if row["subtype"] == "legacy":
                suppressions.add((row["namespace"], details["kind"], details["target"], "deleted"))
            else:
                suppressions.add((row["namespace"], "opaque", row["original_ref"], "tombstone_retained"))
                holds.add((row["namespace"], "unmapped_tombstone"))

    blocked = {(space, kind, target): reason for space, kind, target, reason in suppressions}
    for group in identity.values():
        seen = set()
        conflict = len({row["semantic_hash"] for row in group}) > 1
        for row in sorted(group, key=lambda row: (is_backup(row), row["source"], row["position"])):
            namespace, kind, target = row["namespace"], row["kind"], row["original_ref"]
            record = row["source"], row["position"]
            reason = blocked.get((namespace, kind, target))
            security_evidence = kind == "deletion" or kind == "consent" and row["subtype"] == "revocation"
            if reason and not security_evidence:
                dispositions[record] = ("suppressed", reason)
            elif conflict:
                dispositions[record] = ("quarantined", "identity_conflict")
                holds.add((namespace, "identity_conflict"))
            elif row["semantic_hash"] in seen:
                dispositions[record] = ("duplicate", "same_identity_and_content")
            elif is_backup(row) and not security_evidence:
                dispositions[record] = ("suppressed", "backup_or_superseded_generation")
            else:
                dispositions[record] = ("accepted", "historical_only")
            if not is_backup(row) or security_evidence:
                seen.add(row["semantic_hash"])

    lineage = _lineage(rows, dispositions, lookup)
    if any(edge[-1] in {"conflicted", "missing"} for edge in lineage):
        holds.add(("lineage", "incomplete_lineage"))
    return dispositions, suppressions, lineage, holds


def _lineage(rows, dispositions, lookup):
    transition_events, claim_audit = defaultdict(list), defaultdict(list)
    for row in rows:
        details = json.loads(row["details"])
        if row["kind"] == "transition" and row["authenticated"] and details.get("event"):
            transition_events[row["namespace"], details["event"]].append(row)
        if row["kind"] == "audit" and details.get("claim_marker"):
            claim_audit[row["namespace"], details["claim"], details["claim_marker"]].append(row)

    def usable(record):
        return dispositions[(record["source"], record["position"])][0] == "accepted"

    edges = []
    for row in rows:
        if not usable(row):
            continue
        source, position = row["source"], row["position"]
        namespace, kind = row["namespace"], row["kind"]
        details = json.loads(row["details"])
        targets, edge = [], ""
        if kind == "index":
            edge = "index_to_item"
            targets = [
                *lookup[namespace, "record", row["original_ref"]],
                *lookup[namespace, "transition", row["original_ref"]],
            ]
        elif kind == "effect":
            edge = "effect_to_event"
            targets = lookup[namespace, "event", details.get("event", "")]
            predecessor = details.get("linked_effect")
            if predecessor:
                matches = [item for item in lookup[namespace, "effect", predecessor] if usable(item)]
                if len(matches) != 1 or predecessor == row["original_ref"]:
                    edges.append((source, position, "compensation_link", None, None,
                                  "conflicted" if matches else "missing"))
                else:
                    linked = matches[0]
                    edges.append((source, position, "compensation_link", linked["source"],
                                  linked["position"], "insufficient"))
        elif kind == "event":
            edge = "event_to_transition"
            targets = transition_events[namespace, row["original_ref"]]
        elif kind == "claim":
            status = details.get("reported_status")
            claim = row["original_ref"]
            if status in {"started", "succeeded", "failed", "uncertain"}:
                starts = [item for item in claim_audit[namespace, claim, "execution.start"] if usable(item)]
                if len(starts) == 1:
                    start = starts[0]
                    edges.append((source, position, "claim_start", start["source"], start["position"], "linked_historical"))
                else:
                    edges.append((source, position, "claim_start", None, None,
                                  "conflicted" if starts else "missing"))
            if status in {"started", "uncertain"}:
                edges.append((source, position, "claim_outcome", None, None, "uncertain"))
            elif status in {"succeeded", "failed"}:
                outcomes = [item for item in claim_audit[namespace, claim, f"execution.{status}"] if usable(item)]
                opposite = "failed" if status == "succeeded" else "succeeded"
                contradictions = [item for item in claim_audit[namespace, claim, f"execution.{opposite}"] if usable(item)]
                if len(outcomes) == 1 and not contradictions and len(starts) == 1:
                    outcome = outcomes[0]
                    edges.append((source, position, "claim_outcome", outcome["source"],
                                  outcome["position"], "linked_historical"))
                else:
                    edges.append((source, position, "claim_outcome", None, None,
                                  "conflicted" if outcomes or contradictions else "missing"))
        elif kind == "snapshot":
            result = "insufficient"
            if details["audit_pending"]:
                result = "missing"
            if not details["context_consistent"] and details["state"] != "ERROR_SAFE":
                result = "conflicted"
            if details["state"] != "REVOKED" and "REVOKED" in details["history"]:
                result = "conflicted"
            edges.append((source, position, "rollback_preimage", None, None, result))

        if not edge:
            continue
        targets = [target for target in targets if usable(target)]
        if len(targets) != 1:
            result = "missing" if not targets else "conflicted"
            edges.append((source, position, edge, None, None, result))
            continue
        target = targets[0]
        result = "linked_historical"
        if kind == "event":
            target_state = json.loads(target["details"])
            if (
                not details.get("processed") or not details.get("cached_state_matches")
                or details["source_state"] is None or details["target_state"] is None
                or (details["source_state"] == "REVOKED" and details["target_state"] != "REVOKED")
                or any(details[field] != target_state[field] for field in ("source_state", "target_state"))
            ):
                result = "conflicted"
        edges.append((source, position, edge, target["source"], target["position"], result))
    return edges


def _finish(db, manifest):
    """Commit suppressions, lineage and report together; incomplete runs expose no result."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT report FROM run WHERE id=1").fetchone()["report"]
        if existing is not None:
            return json.loads(existing)
        rows = db.execute("SELECT * FROM observations ORDER BY source, position").fetchall()
        dispositions, suppressions, lineage, holds = _reconcile(rows, manifest["sources"])
        db.executemany("INSERT INTO dispositions VALUES (?, ?, ?, ?)",
                       ((*record, *result) for record, result in dispositions.items()))
        db.executemany("INSERT INTO suppressions VALUES (?, ?, ?, ?)", sorted(suppressions))
        db.executemany("INSERT INTO lineage VALUES (?, ?, ?, ?, ?, ?)", lineage)
        report = {
            "version": TRANSFORM_VERSION,
            "status": "review_required" if holds else "staged_for_review",
            "sources": len(manifest["sources"]),
            "observations": len(rows),
            "dispositions": dict(sorted(Counter(result for result, _ in dispositions.values()).items())),
            "reasons": dict(sorted(Counter(reason for _, reason in dispositions.values()).items())),
            "suppressions": dict(sorted(Counter(row[-1] for row in suppressions).items())),
            "lineage": dict(sorted(Counter(row[-1] for row in lineage).items())),
            "integrity_holds": dict(sorted(Counter(reason for _, reason in holds).items())),
            "rollback_candidates": 0,
        }
        db.execute("UPDATE run SET report=? WHERE id=1", (canonical(report),))
        return report


def _run(capture, *, batch_size, encryption_keys, dry_run):
    capture = Path(capture).absolute()
    manifest, blobs = load_capture(capture)
    if type(batch_size) is not int or not 1 <= batch_size <= 1000:
        raise MigrationError("Batch size outside staging limits")
    keys = dict(encryption_keys or {})
    if any(type(key) is not bytes or len(key) not in (16, 24, 32) for key in keys.values()):
        raise MigrationError("Invalid offline source key")
    signature = canonical([
        capture.name, TRANSFORM_VERSION,
        {stream: sha256(key).hexdigest() for stream, key in keys.items()},
    ])
    if dry_run:
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.executescript(_SCHEMA)
    else:
        private_directory(capture.parent)
        db = _open_stage(capture.parent / (capture.name + ".stage.sqlite3"))
    try:
        key, prior = _initialize(db, signature)
        if prior is not None:
            return json.loads(prior)
        for number in range(len(manifest["sources"])):
            _stage_source(db, key, manifest, blobs, number, batch_size, keys)
        load_capture(capture)
        return _finish(db, manifest)
    finally:
        db.close()


def dry_run(capture, *, encryption_keys=None):
    """Return counts only using memory-only staging."""
    return _run(capture, batch_size=200, encryption_keys=encryption_keys, dry_run=True)


def stage(capture, *, batch_size=200, encryption_keys=None):
    """Resume an isolated run. No projection or live-state activation is provided."""
    return _run(capture, batch_size=batch_size, encryption_keys=encryption_keys, dry_run=False)
