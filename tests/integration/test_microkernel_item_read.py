"""Compare one governed read across two independently provisioned installations."""

import sqlite3
import time
from dataclasses import replace

import pytest

from jarvos.application import local_reads
from jarvos.application.data_core_item_read import EXACT_ITEM_READ, ItemReadRequest
from jarvos.application.lifecycle import lifecycle_binding, submit_owner_transition
from jarvos.application.owner_privacy import owner_privacy_store
from jarvos.application.microkernel.lifecycle import ServiceUnavailable
from jarvos.infrastructure.storage import lifecycle, records, session_vault
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.interfaces.api.dashboard import DashboardHandler
from tests.helpers.microkernel_item_read import CONSUMER, ITEM_PREFIX, PROVIDER, candidate_kernel, read_through
from tests.helpers.runtime import init_runtime_security


ABSENT_ID = "a" * 64
OPERATIONAL = {
    "current_state": "OPERATIONAL",
    "_lifecycle_revision": 3,
    "context": {
        "authority_confirmed": True,
        "limits_defined": True,
        "relation_mode": "active_confirmed",
        "minimal_core_active": True,
        "operational_active": True,
    },
}


def setup_installation(root, monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(root))
    init_runtime_security(str(root))
    lifecycle.persist_snapshot(OPERATIONAL)
    store = owner_privacy_store()
    store.verify_presence = lambda principal, role, channel: (principal, role, channel) == (
        "owner", "owner", "native",
    )
    token = store.issue_owner_session("owner", enroll=True)
    access = load_core_access_token()
    record_id = records.store_record({
        "event_type": "SYNTHETIC_ITEM",
        "payload": {"value": "synthetic"},
        "provenance": {"ingested_at": "2025-01-01T00:00:00+00:00"},
    }, access_token=access)
    return store, token, record_id


def grant(store, token, record_id, *, wrong_scope=False):
    binding = local_reads.item_binding(record_id)
    if wrong_scope:
        binding["scopes"] = ["data-core.item.read.other"]
    return store.grant(token, "OPERATIONAL", expires=store.clock() + 60, declared=True, **binding)


def dashboard(authorization, receipt=None):
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": authorization, "X-JarvOS-Consent": receipt}
    return handler


def current_read(request):
    handler = dashboard(request.authorization, request.receipt)
    with lifecycle.writer_lock():
        return handler._dispatch_protected("GET", ITEM_PREFIX + request.record_id)


def journal_rows(store):
    with store.transaction() as db:
        assert db.execute("SELECT count(*) FROM claims").fetchone()[0] == 0
        return db.execute("SELECT id, actor, kind, reference FROM journal ORDER BY rowid").fetchall()


def run_case(root, monkeypatch, case, candidate):
    with monkeypatch.context() as patch:
        foreign_credentials = None
        if case.startswith("foreign_"):
            foreign_store, foreign_token, foreign_id = setup_installation(root / "foreign", patch)
            foreign_credentials = foreign_token, grant(foreign_store, foreign_token, foreign_id), foreign_id
        store, token, record_id = setup_installation(root / "local", patch)
        now = time.time()
        store.clock = lambda: now
        patch.setattr(local_reads, "owner_privacy_store", lambda: store)
        if case == "not_found":
            record_id = ABSENT_ID
        receipt = grant(store, token, record_id, wrong_scope=case == "wrong_scope")
        request = ItemReadRequest(record_id, "Bearer " + token, receipt)
        if case == "missing_receipt":
            request = replace(request, receipt=None)
        elif case == "expired":
            now += 60
        elif case == "withdrawn":
            assert store.withdraw(token, "OPERATIONAL", receipt)
        elif case == "unverified":
            request = replace(request, authorization="Bearer forged")
        elif case == "other_session":
            second = store.issue_owner_session("owner")
            request = replace(request, authorization="Bearer " + second)
        elif case == "foreign_identity":
            foreign_token, foreign_receipt, foreign_id = foreign_credentials
            assert foreign_id == record_id and foreign_receipt != receipt
            request = replace(request, authorization="Bearer " + foreign_token, receipt=foreign_receipt)
        elif case == "foreign_receipt":
            foreign_token, foreign_receipt, foreign_id = foreign_credentials
            assert foreign_id == record_id
            request = replace(request, receipt=foreign_receipt)
        elif case == "other_resource":
            request = replace(request, record_id=ABSENT_ID)
        elif case == "invalid_resource":
            request = replace(request, record_id="../keys")
        elif case in {"paused", "revoked"}:
            lifecycle.persist_snapshot({**OPERATIONAL, "current_state": case.upper()})
        elif case == "unknown_lifecycle_context":
            lifecycle.persist_snapshot({**OPERATIONAL, "context": {}})
        elif case == "storage_guard":
            (root / "local" / "keys" / "core_access.token").unlink()
        elif case == "audit_failure":
            with store.transaction() as db:
                db.execute("""
                    CREATE TRIGGER fixture_fail_read_audit BEFORE INSERT ON journal
                    WHEN NEW.kind = 'data.read'
                    BEGIN SELECT RAISE(ABORT, 'fixture audit unavailable'); END
                """)
        before = journal_rows(store)
        snapshot = lifecycle.load_snapshot()
        storage_calls = []
        get_record = records.get_record

        def observed_read(identifier, *, access_token, caller):
            committed = journal_rows(store)[len(before):]
            assert [(row["kind"], row["reference"]) for row in committed] == [("data.read", receipt)]
            storage_calls.append((identifier, caller))
            return get_record(identifier, access_token=access_token, caller=caller)

        patch.setattr(records, "get_record", observed_read)
        kernel = candidate_kernel() if candidate else None
        if kernel is not None:
            kernel.start()
        try:
            try:
                if kernel is None:
                    result = current_read(request)
                else:
                    handle = kernel.handle(CONSUMER, EXACT_ITEM_READ)
                    result = read_through(handle, request)
                outcome = ("response", result[0], dict(result[1]))
            except (PermissionError, RuntimeError, sqlite3.Error) as exc:
                outcome = ("exception", type(exc), str(exc))
        finally:
            if kernel is not None:
                assert kernel.shutdown().complete
        after = journal_rows(store)
        read_entries = after[len(before):]
        if outcome[:2] == ("response", 200):
            audit_id = outcome[2].pop("audit_id")
            assert read_entries[0]["id"] == audit_id
            assert outcome[2]["item"]["record_id"] == record_id
        audit = [(row["actor"], row["kind"], row["reference"] == receipt) for row in read_entries]
        assert lifecycle.load_snapshot() == snapshot
        return outcome, audit, storage_calls


@pytest.mark.parametrize("case, kind, detail, audited, touched_storage", [
    ("authorized", 200, None, True, True),
    ("not_found", 404, {"error": "Not found"}, True, True),
    ("missing_receipt", PermissionError, "EVIDENCE_SCOPE_MISMATCH", False, False),
    ("expired", PermissionError, "CONSENT_EXPIRED", False, False),
    ("withdrawn", PermissionError, "CONSENT_REVOKED", False, False),
    ("unverified", PermissionError, "ACTOR_UNVERIFIED", False, False),
    ("other_session", PermissionError, "ACTOR_UNVERIFIED", False, False),
    ("foreign_identity", PermissionError, "ACTOR_UNVERIFIED", False, False),
    ("foreign_receipt", PermissionError, "EVIDENCE_SCOPE_MISMATCH", False, False),
    ("wrong_scope", PermissionError, "EVIDENCE_SCOPE_MISMATCH", False, False),
    ("other_resource", PermissionError, "EVIDENCE_SCOPE_MISMATCH", False, False),
    ("invalid_resource", PermissionError, "Invalid record identifier", False, False),
    ("paused", PermissionError, "STATE_FORBIDS_OPERATION", False, False),
    ("revoked", PermissionError, "STATE_FORBIDS_OPERATION", False, False),
    ("unknown_lifecycle_context", PermissionError, "Lifecycle context unavailable", False, False),
    ("audit_failure", sqlite3.IntegrityError, "fixture audit unavailable", False, False),
    ("storage_guard", RuntimeError, "Core access token missing (runtime/keys/core_access.token)", True, False),
])
def test_exact_item_behavior_and_audit_match_current_path(tmp_path, monkeypatch, case, kind, detail,
                                                        audited, touched_storage):
    current = run_case(tmp_path / "current", monkeypatch, case, candidate=False)
    candidate = run_case(tmp_path / "candidate", monkeypatch, case, candidate=True)
    assert current == candidate
    outcome, audit, storage_calls = candidate
    assert outcome[:2] == ("response" if isinstance(kind, int) else "exception", kind)
    if detail is not None:
        assert outcome[2] == detail
    assert [(entry[1], entry[2]) for entry in audit] == ([("data.read", True)] if audited else [])
    assert len(storage_calls) == int(touched_storage)
    if touched_storage:
        assert storage_calls[0][1] == "core_api"


def test_ready_handle_rechecks_withdrawn_consent(tmp_path, monkeypatch):
    store, token, record_id = setup_installation(tmp_path, monkeypatch)
    receipt = grant(store, token, record_id)
    request = ItemReadRequest(record_id, "Bearer " + token, receipt)
    kernel = candidate_kernel()
    kernel.start()
    try:
        handle = kernel.handle(CONSUMER, EXACT_ITEM_READ)
        assert read_through(handle, request)[0] == 200
        assert store.withdraw(token, "OPERATIONAL", receipt)
        before = journal_rows(store)
        with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
            read_through(handle, request)
        assert journal_rows(store) == before
    finally:
        assert kernel.shutdown().complete


@pytest.mark.parametrize("failure", ["disabled_provider", "stale_handle"])
def test_fails_closed_without_fallback_and_leaves_protective_operations_available(tmp_path, monkeypatch,
                                                                                failure):
    store, token, record_id = setup_installation(tmp_path, monkeypatch)
    receipt = grant(store, token, record_id)
    request = ItemReadRequest(record_id, "Bearer " + token, receipt)
    kernel = candidate_kernel(disabled=(PROVIDER,) if failure == "disabled_provider" else ())
    kernel.start()
    if failure == "stale_handle":
        stale = kernel.handle(CONSUMER, EXACT_ITEM_READ)
        assert kernel.shutdown().complete
        replacement = candidate_kernel()
        replacement.start()
        try:
            assert replacement.handle(CONSUMER, EXACT_ITEM_READ).generation != stale.generation
        finally:
            assert replacement.shutdown().complete

    def forbidden(*args, **kwargs):
        pytest.fail("unavailable service reached a read path")

    before = journal_rows(store)
    with monkeypatch.context() as patch:
        patch.setattr(local_reads, "owner_privacy_store", forbidden)
        patch.setattr(records, "get_record", forbidden)
        with pytest.raises(ServiceUnavailable):
            if failure == "stale_handle":
                read_through(stale, request)
            else:
                kernel.handle(CONSUMER, EXACT_ITEM_READ)
    assert journal_rows(store) == before

    command, event_id = "revoke_consent", "fixture-revoke"
    transition = store.grant(
        token, "OPERATIONAL", operation="lifecycle", phase="transition",
        resource=lifecycle_binding(event_id, command, {}), purpose=command,
        scopes=["lifecycle.transition"], expires=store.clock() + 60, declared=True,
    )
    session_vault.store_session("fixture.test", {"cookies": []}, 10)
    assert submit_owner_transition(token, event_id, command, {}, transition) == {"current_state": "REVOKED"}
    snapshot = lifecycle.load_snapshot()
    handler = dashboard(request.authorization)
    audit_status, audit = handler._dispatch_protected("GET", "/audit")
    assert audit_status == 200
    assert audit["entries"]
    with lifecycle.writer_lock():
        status, result = handler._dispatch_protected("GET", "/consents")
        assert status == 200 and any(row["id"] == receipt for row in result["consents"])
        assert handler._dispatch_protected("POST", "/consents/" + receipt + "/revoke")[0] == 200
        handler.headers["X-JarvOS-Confirm-Delete"] = "fixture.test"
        assert handler._dispatch_protected("DELETE", "/sessions/fixture.test")[0] == 200
    assert not session_vault.get_session_metadata("fixture.test")
    assert lifecycle.load_snapshot() == snapshot
    assert not any(row["kind"] == "data.read" for row in journal_rows(store))
    assert kernel.shutdown().complete
