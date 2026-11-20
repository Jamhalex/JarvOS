import json
import sqlite3

import pytest

from jarvos.infrastructure.historical import staging
from jarvos.infrastructure.historical.capture import MigrationError, Source, capture_sources, load_capture
from jarvos.infrastructure.storage.crypto import encrypt_bytes
from jarvos.infrastructure.storage.records import _record_id


@pytest.fixture
def bundle(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "workspace"

    def capture(declarations):
        return capture_sources(
            destination, "fixture",
            [Source(source, *declaration) for declaration in declarations],
            quiescent=True,
        )

    return source, destination, capture


def lines(path, *rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def stage_db(capture):
    return sqlite3.connect(capture.parent / (capture.name + ".stage.sqlite3"))


def test_snapshot_capture_is_verified_read_only_and_dry_run_has_no_staging_file(bundle):
    source, workspace, capture = bundle
    original = source / "audit.jsonl"
    lines(original, {"entry_id": "evt1", "data_used": "confidential"})
    raw = original.read_bytes()
    manifest_path = capture([("audit.jsonl", "audit", "audit_jsonl")])
    assert capture([("audit.jsonl", "audit", "audit_jsonl")]) == manifest_path
    result = staging.dry_run(manifest_path)
    assert result["dispositions"] == {"accepted": 1}
    assert "confidential" not in json.dumps(result)
    assert not list(workspace.glob("*.sqlite3"))
    assert original.read_bytes() == raw
    manifest, _ = load_capture(manifest_path)
    blob = manifest_path / manifest["sources"][0]["sha256"]
    blob.chmod(0o600)
    blob.write_bytes(b"changed")
    with pytest.raises(MigrationError, match="checksum"):
        staging.stage(manifest_path)


def test_rejects_linked_sources_and_workspace_overlap(bundle):
    source, _, capture = bundle
    (source / "target").write_text("{}")
    (source / "link").symlink_to(source / "target")
    with pytest.raises(MigrationError, match="linked"):
        capture([("link", "audit", "audit_jsonl")])
    with pytest.raises(MigrationError, match="disjoint"):
        capture_sources(source / "stage", "fixture", [Source(source, "target", "audit", "audit_jsonl")],
                        quiescent=True)


def test_conflicts_and_duplicates_are_namespaced_and_reports_are_sanitized(bundle):
    source, _, capture = bundle
    lines(source / "one", {"entry_id": "a"}, {"entry_id": "a"}, {"entry_id": "b"},
          {"entry_id": "b", "why": "SECRET"}, {"entry_id": "c"})
    lines(source / "two", {"entry_id": "b", "why": "independent"})
    path = capture([("one", "first", "audit_jsonl"), ("two", "second", "audit_jsonl")])
    result = staging.stage(path, batch_size=1)
    assert result["dispositions"] == {"accepted": 3, "duplicate": 1, "quarantined": 2}
    assert result["integrity_holds"] == {"identity_conflict": 1}
    assert "SECRET" not in json.dumps(result)
    with stage_db(path) as db:
        assert db.execute("SELECT COUNT(DISTINCT logical_id) FROM observations WHERE original_ref='b'").fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM observations WHERE details LIKE '%SECRET%'").fetchone() == (0,)


def test_revocations_and_deletions_win_over_stale_backup(bundle):
    source, _, capture = bundle
    lines(source / "consent-current", {"consent_id": "c", "status": "revoked"},
          {"consent_id": "c", "status": "active"}, {"consent_id": "unknown", "status": "revoked"})
    lines(source / "consent-old", {"consent_id": "c", "status": "active"}, {"consent_id": "stale", "status": "active"})
    lines(source / "audit", {"entry_id": "delete", "what": "AUDIT_DELETE", "decision": "ALLOW",
                             "data_used": {"entry_id": "a"}})
    lines(source / "audit-old", {"entry_id": "a", "data_used": "DELETED PAYLOAD"})
    path = capture([
        ("consent-current", "consents", "consent_jsonl", 2),
        ("consent-old", "consents", "consent_jsonl", 1, True),
        ("audit", "audit", "audit_jsonl", 2),
        ("audit-old", "audit", "audit_jsonl", 1, True),
    ])
    report = staging.stage(path)
    assert report["suppressions"] == {"deleted": 1, "revoked": 2}
    assert report["dispositions"]["suppressed"] == 4
    with stage_db(path) as db:
        assert db.execute("SELECT COUNT(*) FROM observations WHERE details LIKE '%DELETED PAYLOAD%'").fetchone() == (0,)


def test_bad_rows_quarantine_and_confirmation_tokens_do_not_enter_stage(bundle):
    source, _, capture = bundle
    (source / "consents").write_bytes(
        b'{"consent_id":"duplicate","consent_id":"shadow"}\n' + b"x" * 66000 + b"\n"
        b'{"consent_id":"preserved","status":"revoked"}\n' + b'{"consent_id":'
    )
    (source / "confirm").write_text(json.dumps({
        "TOKEN_DO_NOT_COPY": {"level": 3, "consent": {"statement": "SECRET_TEXT"}}
    }))
    path = capture([("consents", "consents", "consent_jsonl"), ("confirm", "confirm", "confirmation_map")])
    report = staging.stage(path)
    assert report["dispositions"] == {"accepted": 2, "quarantined": 3}
    assert report["suppressions"] == {"revoked": 1}
    assert report["integrity_holds"] == {"source_gap": 1}
    with stage_db(path) as db:
        original, details = db.execute(
            "SELECT original_ref, details FROM observations WHERE kind='confirmation'"
        ).fetchone()
        assert original.startswith("alias:")
        assert "TOKEN_DO_NOT_COPY" not in original
        assert "SECRET_TEXT" not in details


def test_interrupted_batch_is_retried_without_replaying_committed_rows(bundle, monkeypatch):
    source, _, capture = bundle
    lines(source / "audit", *({"entry_id": f"evt{i}"} for i in range(5)))
    path = capture([("audit", "audit", "audit_jsonl")])
    commit = staging._commit_batch

    def interrupt(db, source_number, start, rows):
        if start == 2:
            with db:
                db.execute("INSERT INTO checkpoints VALUES (99, 99)")
                raise OSError("interruption before commit")
        return commit(db, source_number, start, rows)

    with monkeypatch.context() as patch:
        patch.setattr(staging, "_commit_batch", interrupt)
        with pytest.raises(OSError, match="interruption"):
            staging.stage(path, batch_size=2)
    with stage_db(path) as db:
        assert db.execute("SELECT position FROM checkpoints ORDER BY source").fetchall() == [(2,)]
        assert db.execute("SELECT report FROM run").fetchone() == (None,)
    report = staging.stage(path, batch_size=3)
    assert report["observations"] == 5
    assert staging.stage(path) == report == staging.dry_run(path)
    with stage_db(path) as db:
        assert db.execute("SELECT COUNT(*) FROM observations").fetchone() == (5,)


def test_historical_effect_links_validate_without_rollback_or_live_changes(bundle):
    from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore

    source, _, capture = bundle
    state_path = source / "state"
    state_path.write_text(json.dumps({
        "current_state": "AUTHORITY_CONFIRMED", "state_history": ["INIT"],
        "context": {"authority_confirmed": True}, "_lifecycle_revision": 1,
        "event_dedup_index": {"evt": {"previous_state": "INIT", "next_state": "AUTHORITY_CONFIRMED",
                                     "status": "processed", "result_snapshot": {"current_state": "AUTHORITY_CONFIRMED"}}},
        "pending_effects": [{"effect_id": "eff", "linked_event_id": "evt", "status": "success"},
                            {"effect_id": "orphan", "linked_event_id": "missing", "status": "pending"}],
    }))
    transition = {
        "event_type": "STATE_TRANSITION", "event_id": "evt",
        "payload": {"event_id": "evt", "previous_state": "INIT", "next_state": "AUTHORITY_CONFIRMED", "reversible": True},
    }
    transition["record_id"] = _record_id(transition)
    key = b"x" * 32
    (source / "item").write_bytes(encrypt_bytes(key, json.dumps(transition).encode()))
    live = LocalEnforcementStore(source / "live", verify_presence=lambda *_: True)
    token = live.issue_owner_session("owner", enroll=True)
    receipt = live.grant(token, "OPERATIONAL", operation="action", phase="execute", resource="item",
                         purpose="fixture", scopes=["local.action"], expires=live.clock() + 60, declared=True)
    assert live.withdraw(token, "OPERATIONAL", receipt)
    backup = source / "backup.sqlite3"
    with sqlite3.connect(source / "live/enforcement.sqlite3") as db, sqlite3.connect(backup) as detached:
        db.backup(detached)
    paths = [state_path, source / "live/enforcement.sqlite3", backup]
    before = {item: item.read_bytes() for item in paths}
    path = capture([("state", "lifecycle", "snapshot"), ("item", "lifecycle", "encrypted_item"),
                    ("backup.sqlite3", "canonical", "enforcement_backup")])
    report = staging.stage(path, encryption_keys={"lifecycle": key})
    assert report["lineage"] == {"insufficient": 1, "linked_historical": 2, "missing": 1}
    assert report["suppressions"] == {"revoked": 1}
    assert report["rollback_candidates"] == 0
    assert {item: item.read_bytes() for item in paths} == before
    with stage_db(path) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not names.intersection({"sessions", "receipts", "claims", "challenges"})


def test_receipt_families_do_not_merge_bare_ids_even_with_same_stream_label(bundle):
    source, _, capture = bundle
    (source / "registry").write_text(json.dumps({"same": {"status": "revoked"}}))
    lines(source / "ledger", {"consent_id": "same", "status": "active"})
    path = capture([("registry", "declared", "consent_map"), ("ledger", "declared", "consent_jsonl")])
    report = staging.stage(path)
    assert report["dispositions"] == {"accepted": 2}
    assert report["suppressions"] == {"revoked": 1}


def test_detached_backup_keeps_opaque_tombstone_and_uncertain_claim(bundle):
    from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore

    source, _, capture = bundle
    store = LocalEnforcementStore(source / "canonical", verify_presence=lambda *_: True)
    token = store.issue_owner_session("owner", enroll=True)
    binding = dict(operation="action", resource="doc:1", purpose="edit", scopes=["local.write"])
    receipt = store.grant(token, "OPERATIONAL", expires=store.clock() + 60, declared=True,
                          phase="execute", **binding)
    challenge = store.challenge(token, "OPERATIONAL", receipt, level=2, **binding)
    claim = store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **binding)
    store.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **binding)

    def fail():
        raise OSError("cannot project deletion")

    with pytest.raises(OSError):
        store.delete_private_data(token, "REVOKED", "private:1", lambda: ("version", "content", fail))
    original = source / "canonical/enforcement.sqlite3"
    backup = source / "canonical-backup.sqlite3"
    with sqlite3.connect(original) as db, sqlite3.connect(backup) as detached:
        db.backup(detached)
    path = capture([("canonical-backup.sqlite3", "governance", "enforcement_backup")])
    report = staging.stage(path)
    assert report["suppressions"] == {"tombstone_retained": 1}
    assert report["integrity_holds"] == {"unmapped_tombstone": 1}
    assert report["lineage"] == {"linked_historical": 1, "uncertain": 1}
    with stage_db(path) as db:
        assert db.execute("SELECT json_extract(details, '$.completed') FROM observations WHERE kind='deletion'").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM observations WHERE details LIKE '%private:1%'").fetchone() == (0,)


def test_sqlite_sidecars_require_a_detached_backup(bundle):
    source, _, capture = bundle
    (source / "backup").write_bytes(b"not a detached backup")
    (source / "backup-wal").write_bytes(b"source sidecar")
    with pytest.raises(MigrationError, match="detached backup"):
        capture([("backup", "canonical", "enforcement_backup")])


def test_failed_reconciliation_commit_does_not_leave_partial_dispositions(bundle, monkeypatch):
    source, _, capture = bundle
    lines(source / "ledger", {"consent_id": "a", "status": "revoked"})
    path = capture([("ledger", "ledger", "consent_jsonl")])
    canonical = staging.canonical

    def interrupt(value):
        if isinstance(value, dict) and "integrity_holds" in value:
            raise OSError("report commit interrupted")
        return canonical(value)

    with monkeypatch.context() as patch:
        patch.setattr(staging, "canonical", interrupt)
        with pytest.raises(OSError, match="commit interrupted"):
            staging.stage(path)
    with stage_db(path) as db:
        assert db.execute("SELECT COUNT(*) FROM observations").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM dispositions").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM suppressions").fetchone() == (0,)
    assert staging.stage(path)["suppressions"] == {"revoked": 1}


def test_staging_refuses_an_existing_authority_database_at_the_output_path(bundle):
    source, _, capture = bundle
    lines(source / "audit.jsonl", {"entry_id": "fixture"})
    path = capture([("audit.jsonl", "audit", "audit_jsonl")])
    output = path.parent / (path.name + ".stage.sqlite3")
    with sqlite3.connect(output) as db:
        db.execute("CREATE TABLE installation_owner (id INTEGER, principal TEXT)")
        db.execute("INSERT INTO installation_owner VALUES (1, 'fixture-owner')")
    output.chmod(0o600)
    before = output.read_bytes()

    with pytest.raises(MigrationError, match="different database"):
        staging.stage(path)
    assert output.read_bytes() == before
