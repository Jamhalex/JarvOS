"""Fixture-only audit time and protected local read boundaries."""

from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest

from jarvos.application import local_reads
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from tests.integration.test_session_consent_temporal import SequenceSource, moment, store


IDENTIFIER = "a" * 64
BINDING = local_reads.item_binding(IDENTIFIER)


def journal(directory):
    with sqlite3.connect(directory / "enforcement.sqlite3") as db:
        return db.execute("SELECT kind, created FROM journal ORDER BY rowid").fetchall()


def fixture_read(enforcement, token, receipt, monkeypatch):
    disclosed = []
    monkeypatch.setattr(local_reads, "owner_privacy_store", lambda: enforcement)
    monkeypatch.setitem(local_reads.RESOURCE_READS, "/data-core/items/",
                        ("item", "record_id", 64, "data-core.item.read",
                         lambda identifier, **_: disclosed.append(identifier) or {"record_id": identifier}))
    return disclosed, lambda: local_reads._read_resource(
        token, "OPERATIONAL", "/data-core/items/", IDENTIFIER, receipt,
    )


def test_audit_and_authorization_share_transaction_observation(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    audit_id = enforcement.authorize_bound_read(token, "OPERATIONAL", receipt, **BINDING)
    assert [created for _, created in journal(enforcement.directory)] == [100, 100, 101, 102]
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT created FROM journal WHERE id=?", (audit_id,)).fetchone()[0] == 102
    assert enforcement.temporal_source.calls == 3


def test_protected_read_discloses_only_after_current_audited_authorization(tmp_path, monkeypatch):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    disclosed, read = fixture_read(enforcement, token, receipt, monkeypatch)
    status, result = read()
    assert status == 200 and result["item"]["record_id"] == IDENTIFIER
    assert disclosed == [IDENTIFIER]
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT created FROM journal WHERE id=?", (result["audit_id"],)).fetchone()[0] == 102


def test_uncertain_time_withholds_disclosure_and_audit(tmp_path, monkeypatch):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102, wall=False)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    disclosed, read = fixture_read(enforcement, token, receipt, monkeypatch)
    prior = journal(enforcement.directory)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        read()
    assert disclosed == [] and journal(enforcement.directory) == prior


def test_audit_failure_withholds_disclosure_and_rolls_back(tmp_path, monkeypatch):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    disclosed, read = fixture_read(enforcement, token, receipt, monkeypatch)
    prior = journal(enforcement.directory)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        db.execute("CREATE TRIGGER deny_audit BEFORE INSERT ON journal BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END")
    with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
        read()
    assert disclosed == [] and journal(enforcement.directory) == prior


def test_interrupted_audit_transaction_rolls_back(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    prior = journal(enforcement.directory)
    with pytest.raises(RuntimeError, match="interrupted"):
        with enforcement.transaction() as db:
            actor = enforcement._session(db, token)
            enforcement._append(db, actor["principal"], "fixture.read", "")
            raise RuntimeError("interrupted")
    assert journal(enforcement.directory) == prior


def test_concurrent_journal_writes_have_distinct_transaction_times(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102), moment(103)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda _: enforcement.authorize_bound_read(token, "OPERATIONAL", receipt, **BINDING),
            range(2),
        ))
    assert len(set(results)) == 2
    assert sorted(created for kind, created in journal(enforcement.directory) if kind == "data.read") == [102, 103]
    assert enforcement.temporal_source.calls == 4


def test_withdrawal_prevents_disclosure_after_clock_regression(tmp_path, monkeypatch):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102), moment(103), moment(102)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    assert enforcement.withdraw(token, "OPERATIONAL", receipt)
    enforcement.revoke_session(token)
    disclosed, read = fixture_read(enforcement, token, receipt, monkeypatch)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        read()
    assert disclosed == []
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT revoked FROM receipts WHERE id=?", (receipt,)).fetchone()[0] == 1
        assert db.execute("SELECT revoked FROM sessions").fetchone()[0] == 1


def test_legacy_audit_uses_legacy_clock_even_with_optional_source(tmp_path):
    source = SequenceSource([moment(100)])
    enforcement = LocalEnforcementStore(
        tmp_path / "governance", clock=lambda: 250, temporal_source=source,
        verify_presence=lambda *_: True, enrolled_only=True,
    )
    enforcement.issue_owner_session("fixture-owner", enroll=True)
    assert [created for _, created in journal(enforcement.directory)] == [250, 250]
    assert source.calls == 1
