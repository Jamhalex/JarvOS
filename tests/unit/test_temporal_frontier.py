"""Disposable canonical-SQLite tests for non-authorizing frontier persistence."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
import sqlite3

import pytest

from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.temporal_frontier import TemporalFrontierRepository
from jarvos.temporal.contract import ClockStatus, TimeUncertainty
from jarvos.temporal.frontier import (
    ContinuityDisposition, ContinuityReason, FrontierRecord, InstallationBinding,
    MAX_SEQUENCE, decode_frontier, encode_frontier,
)
from tests.integration.test_session_consent_temporal import moment


def fresh(tmp_path):
    store = LocalEnforcementStore(tmp_path / "governance", clock=lambda: 100)
    with store.transaction() as db:
        binding = InstallationBinding(sha256(store._key(db)).hexdigest())
        record = TemporalFrontierRepository(db, binding).initialize_fresh(moment(100))
    return store, binding, record


def repository(store, binding):
    with store.transaction() as db:
        return TemporalFrontierRepository(db, binding).load()


def test_explicit_fresh_genesis_and_deterministic_encoding(tmp_path):
    store, binding, initial = fresh(tmp_path)
    assert initial.accepted_sequence == 1 and initial.installation == binding
    assert repository(store, binding) == initial
    encoded = encode_frontier(initial)
    assert encode_frontier(decode_frontier(encoded)) == encoded
    assert '"wall_utc_ns":100000000000' in encoded
    with store.transaction() as db:
        with pytest.raises(PermissionError, match="NOT_FRESH"):
            TemporalFrontierRepository(db, binding).initialize_fresh(moment(100))


def test_record_immutability_and_strict_values(tmp_path):
    _, binding, initial = fresh(tmp_path)
    with pytest.raises(FrozenInstanceError):
        initial.accepted_sequence = 2
    with pytest.raises(ValueError, match="sequence"):
        replace(initial, accepted_sequence=True)
    with pytest.raises(ValueError, match="version"):
        replace(initial, version=2)
    with pytest.raises(ValueError, match="binding"):
        InstallationBinding("A" * 64)
    with pytest.raises(ValueError, match="evidence"):
        replace(initial, reading=moment(101, wall=False))
    with pytest.raises(ValueError, match="evidence"):
        replace(initial, reading=moment(101, uncertainty=TimeUncertainty.UNKNOWN))
    with pytest.raises(ValueError, match="reason"):
        replace(initial, disposition=ContinuityDisposition.SUSPENDED)
    assert isinstance(binding, InstallationBinding)


def test_availability_uncertainty_and_suspend_units_round_trip(tmp_path):
    _, binding, initial = fresh(tmp_path)
    reading = replace(moment(100), suspend_aware_ns=101_000_000_000,
                      suspend_status=ClockStatus.AVAILABLE)
    record = replace(initial, reading=reading)
    assert decode_frontier(encode_frontier(record)) == record
    payload = json.loads(encode_frontier(record))
    assert payload["observation"]["suspend_aware_ns"] == 101_000_000_000
    assert payload["observation"]["uncertainty"] == "none-claimed"
    assert payload["installation_binding"] == binding.fingerprint


@pytest.mark.parametrize("change", [
    lambda data: data.update(version=2),
    lambda data: data.update(accepted_sequence=0),
    lambda data: data.update(extra="unexpected"),
    lambda data: data["observation"].update(wall_utc_ns=100000000001),
    lambda data: data["observation"].update(wall_status="unavailable"),
    lambda data: data["observation"].update(uncertainty="unknown"),
])
def test_unknown_or_malformed_payload_refuses(tmp_path, change):
    store, binding, initial = fresh(tmp_path)
    data = json.loads(encode_frontier(initial))
    change(data)
    with store.transaction() as db:
        db.execute("UPDATE temporal_frontier SET payload=?", (json.dumps(data, sort_keys=True, separators=(',', ':')),))
    with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_INVALID"):
        repository(store, binding)


def test_noncanonical_encoding_and_missing_row_refuse(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with store.transaction() as db:
        db.execute("UPDATE temporal_frontier SET payload=?", (json.dumps(json.loads(encode_frontier(initial))),))
    with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_INVALID"):
        repository(store, binding)
    with store.transaction() as db:
        db.execute("DELETE FROM temporal_frontier")
    with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_INVALID"):
        repository(store, binding)


def test_missing_repository_never_initializes_implicitly(tmp_path):
    store = LocalEnforcementStore(tmp_path / "governance")
    with store.transaction() as db:
        binding = InstallationBinding(sha256(store._key(db)).hexdigest())
        with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_INVALID"):
            TemporalFrontierRepository(db, binding).load()
        assert db.execute("SELECT name FROM sqlite_master WHERE name='temporal_frontier'").fetchone() is None


def test_installation_binding_and_existing_canonical_evidence_refuse_genesis(tmp_path):
    store, binding, _ = fresh(tmp_path)
    wrong = InstallationBinding("0" * 64)
    with store.transaction() as db:
        with pytest.raises(PermissionError, match="INSTALLATION_INVALID"):
            TemporalFrontierRepository(db, wrong).load()
    with store.transaction() as db:
        db.execute("UPDATE installation_key SET value=? WHERE id=1", (b"z" * 32,))
    with pytest.raises(PermissionError, match="INSTALLATION_INVALID"):
        repository(store, binding)

    other = LocalEnforcementStore(tmp_path / "other" / "governance")
    with other.transaction() as db:
        other_binding = InstallationBinding(sha256(other._key(db)).hexdigest())
        db.execute("INSERT INTO journal VALUES ('id','actor','kind','reference',100)")
        with pytest.raises(PermissionError, match="NOT_FRESH"):
            TemporalFrontierRepository(db, other_binding).initialize_fresh(moment(100))


def test_stored_binding_mismatch_and_outside_transaction_refuse(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with sqlite3.connect(store.directory / "enforcement.sqlite3") as db:
        with pytest.raises(RuntimeError, match="transaction"):
            TemporalFrontierRepository(db, binding).load()
    wrong = replace(initial, installation=InstallationBinding("0" * 64))
    with store.transaction() as db:
        db.execute("UPDATE temporal_frontier SET payload=?", (encode_frontier(wrong),))
    with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_INVALID"):
        repository(store, binding)


def test_accepted_sequence_and_stale_expected_record(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with store.transaction() as db:
        repo = TemporalFrontierRepository(db, binding)
        next_record = repo.stage_accept(initial, moment(101))
        assert next_record.accepted_sequence == 2
        with pytest.raises(PermissionError, match="STALE"):
            repo.stage_accept(initial, moment(102))
    assert repository(store, binding) == next_record


def test_accepted_sequence_exhaustion_refuses_without_wrap(tmp_path):
    store, binding, initial = fresh(tmp_path)
    exhausted = replace(initial, accepted_sequence=MAX_SEQUENCE)
    with store.transaction() as db:
        db.execute("UPDATE temporal_frontier SET payload=?", (encode_frontier(exhausted),))
        with pytest.raises(PermissionError, match="SEQUENCE_EXHAUSTED"):
            TemporalFrontierRepository(db, binding).stage_accept(exhausted, moment(101))
    assert repository(store, binding) == exhausted


def test_dispositions_are_fail_closed_and_never_auto_resume(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with store.transaction() as db:
        repo = TemporalFrontierRepository(db, binding)
        suspended = repo.stage_disposition(initial, ContinuityDisposition.SUSPENDED,
                                           ContinuityReason.SOURCE_UNAVAILABLE)
        with pytest.raises(PermissionError, match="SUSPENDED"):
            repo.stage_accept(suspended, moment(101))
        pending = repo.stage_disposition(suspended, ContinuityDisposition.RECOVERY_PENDING,
                                         ContinuityReason.SOURCE_UNAVAILABLE, "a" * 32)
        with pytest.raises(PermissionError, match="DISPOSITION_REFUSED"):
            repo.stage_disposition(pending, ContinuityDisposition.ACTIVE,
                                   ContinuityReason.SOURCE_UNAVAILABLE)
    assert repository(store, binding) == pending
    assert pending.accepted_sequence == initial.accepted_sequence


def test_transaction_rollback_and_interrupted_initialization(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with pytest.raises(RuntimeError, match="interrupted"):
        with store.transaction() as db:
            TemporalFrontierRepository(db, binding).stage_accept(initial, moment(101))
            raise RuntimeError("interrupted")
    assert repository(store, binding) == initial

    other = LocalEnforcementStore(tmp_path / "interrupted" / "governance")
    with pytest.raises(RuntimeError, match="interrupted"):
        with other.transaction() as db:
            other_binding = InstallationBinding(sha256(other._key(db)).hexdigest())
            TemporalFrontierRepository(db, other_binding).initialize_fresh(moment(100))
            raise RuntimeError("interrupted")
    with other.transaction() as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name='temporal_frontier'").fetchone() is None


def test_audit_and_frontier_roll_back_together(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with store.transaction() as db:
        db.execute("CREATE TRIGGER deny_audit BEFORE INSERT ON journal BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END")
    with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
        with store.transaction() as db:
            TemporalFrontierRepository(db, binding).stage_accept(initial, moment(101))
            store._append(db, "fixture-owner", "fixture.read", "")
    assert repository(store, binding) == initial


def test_persistence_failure_does_not_advance_frontier(tmp_path):
    store, binding, initial = fresh(tmp_path)
    with store.transaction() as db:
        db.execute("CREATE TRIGGER deny_frontier BEFORE UPDATE ON temporal_frontier BEGIN SELECT RAISE(ABORT, 'storage unavailable'); END")
    with pytest.raises(sqlite3.IntegrityError, match="storage unavailable"):
        with store.transaction() as db:
            TemporalFrontierRepository(db, binding).stage_accept(initial, moment(101))
    assert repository(store, binding) == initial


def test_concurrent_connections_serialize_and_reopen_committed_state(tmp_path):
    store, binding, _ = fresh(tmp_path)
    def advance(seconds):
        independent = LocalEnforcementStore(store.directory, clock=lambda: 100)
        with independent.transaction() as db:
            repo = TemporalFrontierRepository(db, binding)
            return repo.stage_accept(repo.load(), moment(seconds)).accepted_sequence
    with ThreadPoolExecutor(max_workers=2) as pool:
        sequences = list(pool.map(advance, (101, 102)))
    assert sorted(sequences) == [2, 3]
    reopened = LocalEnforcementStore(store.directory, clock=lambda: 100)
    assert repository(reopened, binding).accepted_sequence == 3


def test_default_composition_does_not_create_or_read_frontier(tmp_path):
    store = LocalEnforcementStore(tmp_path / "governance", clock=lambda: 100,
                                  verify_presence=lambda *_: True, enrolled_only=True)
    token = store.issue_owner_session("fixture-owner", enroll=True)
    assert token
    with store.transaction() as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name='temporal_frontier'").fetchone() is None
