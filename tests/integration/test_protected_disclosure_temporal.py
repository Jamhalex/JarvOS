"""Final exact-item disclosure checks in an explicitly selected fixture."""

from concurrent.futures import ThreadPoolExecutor
import sqlite3
from threading import Event, RLock

import pytest

from jarvos.application.local_reads import item_binding
from jarvos.application.temporal_disclosure import exact_item_disclosure
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from tests.integration.test_session_consent_temporal import moment, store


ITEM = "a" * 64
BINDING = item_binding(ITEM)


def prepared(tmp_path, times):
    enforcement = store(tmp_path, times)
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    lock = RLock()
    return enforcement, token, receipt, lock


def disclosure(enforcement, token, receipt, lock, *, reader=None, state_provider=None):
    return exact_item_disclosure(
        enforcement, token, ITEM, receipt,
        state_provider=state_provider or (lambda: "OPERATIONAL"),
        reader=reader or (lambda identifier, **_: {"record_id": identifier, "content": "synthetic"}),
        writer_lock=lambda: lock,
    )


def read_audits(enforcement):
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        return db.execute("SELECT kind, created FROM journal WHERE kind='data.read' ORDER BY rowid").fetchall()


def test_final_check_uses_fresh_evidence_and_audits_before_handoff(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 103)])
    with disclosure(enforcement, token, receipt, lock) as (status, response):
        assert status == 200 and response["item"]["record_id"] == ITEM
        assert read_audits(enforcement) == [("data.read", 102), ("data.read", 103)]
        with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
            assert db.execute("SELECT created FROM journal WHERE id=?", (response["audit_id"],)).fetchone()[0] == 103
    assert enforcement.temporal_source.calls == 4


def test_withdrawal_during_retrieval_refuses_final_disclosure(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 103, 104)])
    def retrieve(identifier, **_):
        assert enforcement.withdraw(token, "OPERATIONAL", receipt)
        return {"record_id": identifier}
    with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
        with disclosure(enforcement, token, receipt, lock, reader=retrieve):
            pytest.fail("Withdrawn content must not reach the handoff")
    assert read_audits(enforcement) == [("data.read", 102)]


def test_session_revocation_during_retrieval_refuses_final_disclosure(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 103, 104)])
    def retrieve(identifier, **_):
        enforcement.revoke_session(token)
        return {"record_id": identifier}
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        with disclosure(enforcement, token, receipt, lock, reader=retrieve):
            pytest.fail("Revoked session must not reach the handoff")
    assert read_audits(enforcement) == [("data.read", 102)]


def test_exact_receipt_expiry_at_final_boundary(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 200)])
    with pytest.raises(PermissionError, match="CONSENT_EXPIRED"):
        with disclosure(enforcement, token, receipt, lock):
            pytest.fail("Expired content must not reach the handoff")


@pytest.mark.parametrize("last", [moment(103, wall=False), moment(101), moment(103, boot="other")])
def test_uncertain_final_evidence_refuses_release(tmp_path, last):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102)] + [last])
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        with disclosure(enforcement, token, receipt, lock):
            pytest.fail("Uncertain content must not reach the handoff")
    assert read_audits(enforcement) == [("data.read", 102)]


def test_storage_failure_withholds_content_and_final_audit(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102)])
    def broken(*_, **__):
        raise OSError("synthetic storage unavailable")
    with pytest.raises(OSError, match="synthetic storage unavailable"):
        with disclosure(enforcement, token, receipt, lock, reader=broken):
            pytest.fail("Unavailable content must not reach the handoff")
    assert read_audits(enforcement) == [("data.read", 102)]


def test_privacy_guard_refusal_withholds_content(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102)])
    def privacy_refusal(*_, **__):
        raise PermissionError("Synthetic privacy restriction")
    with pytest.raises(PermissionError, match="Synthetic privacy restriction"):
        with disclosure(enforcement, token, receipt, lock, reader=privacy_refusal):
            pytest.fail("Privacy-restricted content must not reach the handoff")
    assert read_audits(enforcement) == [("data.read", 102)]


def test_final_mandatory_audit_failure_withholds_content(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 103)])
    def retrieve(identifier, **_):
        with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
            db.execute("CREATE TRIGGER deny_release BEFORE INSERT ON journal BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END")
        return {"record_id": identifier}
    with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
        with disclosure(enforcement, token, receipt, lock, reader=retrieve):
            pytest.fail("Unaudited content must not reach the handoff")
    assert read_audits(enforcement) == [("data.read", 102)]


def test_lifecycle_change_and_wrong_record_identity_refuse(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 103)])
    states = iter(["OPERATIONAL", "PAUSED"])
    with pytest.raises(PermissionError):
        with disclosure(enforcement, token, receipt, lock, state_provider=lambda: next(states)):
            pytest.fail("Restricted lifecycle must not reach the handoff")

    other, other_token, other_receipt, other_lock = prepared(tmp_path / "other", [moment(t) for t in (100, 101, 102)])
    with pytest.raises(ValueError, match="Record identity mismatch"):
        with disclosure(other, other_token, other_receipt, other_lock,
                        reader=lambda *_ , **__: {"record_id": "b" * 64}):
            pytest.fail("Wrong item must not reach the handoff")
    assert read_audits(other) == [("data.read", 102)]


def test_writer_lock_covers_response_handoff_and_serializes_protection(tmp_path):
    enforcement, token, receipt, lock = prepared(tmp_path, [moment(t) for t in (100, 101, 102, 103, 104)])
    attempting, completed = Event(), Event()
    def withdraw():
        attempting.set()
        with lock:
            enforcement.withdraw(token, "OPERATIONAL", receipt)
        completed.set()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with disclosure(enforcement, token, receipt, lock):
            future = pool.submit(withdraw)
            assert attempting.wait(2)
            assert not completed.is_set()
        future.result(timeout=2)
    assert completed.is_set()


def test_default_composition_cannot_select_fixture_boundary(tmp_path):
    enforcement = LocalEnforcementStore(tmp_path / "governance", clock=lambda: 100,
                                        verify_presence=lambda *_: True, enrolled_only=True)
    touched = []
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE_UNAVAILABLE"):
        with exact_item_disclosure(
            enforcement, "token", ITEM, "receipt", state_provider=lambda: "OPERATIONAL",
            reader=lambda *_ , **__: touched.append(True), writer_lock=lambda: RLock(),
        ):
            pytest.fail("Legacy composition must not select the fixture boundary")
    assert touched == []
