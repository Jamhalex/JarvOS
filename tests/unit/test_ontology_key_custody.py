"""Isolated key custody and rollback tests. No hardware backend is used."""

from dataclasses import replace
import sqlite3

import pytest

from jarvos.application import owner_privacy
from jarvos.application.lifecycle import submit_owner_transition
from jarvos.application.ontology.use_cases import Restricted, Suppression
from jarvos.application.ontology.witness import Commitment, WitnessState
from jarvos.infrastructure.storage.ontology_key_custody import SyntheticFileKeyProvider
from tests.helpers.runtime import init_runtime_security
from tests.unit.test_ontology_integration import Fixture, WitnessDouble
from tests.unit.test_ontology_sqlite import PARTITION, at, query


class CustodyWitness(WitnessDouble):
    fail_abort = False

    def abort_rotation(self, transition):
        if (self.fail_abort or not transition.rotation_only
                or self.inspect() != WitnessState(transition.previous, transition)):
            raise OSError("Synthetic rotation reconciliation refused")
        self.state = WitnessState(Commitment(
            transition.previous.dataset, transition.candidate.generation, transition.previous.root,
        ))


@pytest.fixture
def custody(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir(mode=0o700)
    directory = tmp_path / "custody"
    directory.mkdir(mode=0o700)
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(runtime))
    init_runtime_security(str(runtime))
    provider = SyntheticFileKeyProvider(directory, lambda: b"w" * 32)
    profile = Fixture(custody=provider, witness=CustodyWitness())
    monkeypatch.setattr(owner_privacy, "owner_privacy_store", lambda: profile.canonical)
    return profile, provider


def rotate(profile, generation=1):
    return profile.reopen().rotate_synthetic(profile.owner, generation, declared=True, confirmed=True)


def recover(profile, dataset, generation, capsule, key=b"r" * 32):
    profile.reopen().recover_key_synthetic(
        profile.owner, dataset, generation, capsule, key, declared=True, confirmed=True,
    )


def seed(profile):
    command = profile.draft()
    profile.prepare_write(command)
    profile.app.execute(profile.owner, command)
    return command, profile.prepare_read(query(recorded_at=at(2)))


def test_rotation_reencrypts_rows_and_preserves_tombstones_and_idempotency(custody):
    profile, provider = custody
    command, read = seed(profile)
    request = Suppression(PARTITION, "synthetic-review", "synthetic-cut", 1, command.evidence[0].ref)
    profile.prepare(profile.app._suppression_access(request), revision=1, eligible=(request.target,))
    receipt = profile.app.suppress(profile.owner, request)
    dataset = profile.witness.state.committed.dataset
    before = provider.load(dataset, 1)
    [(target, payload)] = profile.rows("SELECT target, payload FROM tombstones")
    assert rotate(profile) == 2
    after = provider.load(dataset, 2)
    assert before.index_key == after.index_key and before.encryption_key != after.encryption_key
    [(new_target, new_payload)] = profile.rows("SELECT target, payload FROM tombstones")
    assert target == new_target and payload != new_payload
    app = profile.use(profile.reopen())
    assert app.query(profile.owner, read).claims == ()
    assert app.suppress(profile.owner, request) == receipt
    with pytest.raises(OSError):
        rotate(profile)


def test_key_loss_wrong_capsules_and_recovery_interruption(custody, monkeypatch):
    profile, provider = custody
    command, request = seed(profile)
    dataset = profile.witness.state.committed.dataset
    old_capsule = provider.recovery_capsule(dataset, 1, b"r" * 32)
    rotate(profile)
    capsule = provider.recovery_capsule(dataset, 2, b"r" * 32)
    path = provider._path(dataset, 2)
    path.unlink()
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    for candidate, generation, key in ((old_capsule, 2, b"r" * 32), (capsule, 1, b"r" * 32),
                                       (capsule, 2, b"x" * 32)):
        with pytest.raises(OSError):
            recover(profile, dataset, generation, candidate, key)
    assert not path.exists()
    with monkeypatch.context() as fault:
        def interrupt(_):
            raise OSError("Interrupted synthetic wrapper publication")
        fault.setattr(provider, "_publish", interrupt)
        with pytest.raises(OSError):
            recover(profile, dataset, 2, capsule)
    assert not path.exists()
    recover(profile, dataset, 2, capsule)
    recover(profile, dataset, 2, capsule)
    assert profile.use(profile.reopen()).query(profile.owner, request).claims[0].ref == command.claim.ref
    assert path.stat().st_mode & 0o077 == 0


def test_interrupted_rotation_committed_candidate_finalizes_after_reopen(custody):
    profile, _ = custody
    _, request = seed(profile)
    profile.witness.block_finalize = True
    with pytest.raises(OSError):
        rotate(profile)
    expected = profile.witness.state.prepared
    assert expected.rotation_only
    assert profile.rows("SELECT generation FROM ontology_custody") == [(2,)]
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    profile.witness.block_finalize = False
    profile.reopen().recover_synthetic()
    assert profile.witness.state == WitnessState(expected.candidate)
    assert len(profile.app.query(profile.owner, request).claims) == 1
    assert profile.rows("SELECT count(*) FROM journal WHERE kind='ontology.key.rotated'") == [(1,)]


def test_interrupted_precommit_rotation_reconciles_once_and_never_rewinds(custody):
    profile, _ = custody
    _, request = seed(profile)
    parent = profile.witness.state.committed
    profile.witness.on_prepare = lambda: setattr(profile, "time", profile.time + 301)
    with pytest.raises(OSError):
        rotate(profile)
    profile.time = at(2).timestamp()
    profile.witness.on_prepare = None
    expected = profile.witness.state.prepared
    assert profile.rows("SELECT generation FROM ontology_custody") == [(1,)]
    profile.witness.fail_abort = True
    with pytest.raises(OSError):
        profile.reopen().reconcile_rotation_synthetic(profile.owner, expected, declared=True, confirmed=True)
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    profile.witness.fail_abort = False
    profile.reopen().reconcile_rotation_synthetic(profile.owner, expected, declared=True, confirmed=True)
    assert profile.witness.state.committed.generation == parent.generation + 1
    assert profile.witness.state.committed.root == parent.root
    assert rotate(profile) == 2
    assert profile.app.query(profile.owner, request).claims


def test_stale_restore_and_conflicting_witness_refuse(custody):
    profile, provider = custody
    _, request = seed(profile)
    stale = profile.path.read_bytes()
    rotate(profile)
    current = profile.path.read_bytes()
    profile.path.write_bytes(stale)
    dataset = profile.witness.state.committed.dataset
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    with pytest.raises(OSError):
        recover(profile, dataset, 1, provider.recovery_capsule(dataset, 1, b"r" * 32))
    profile.path.write_bytes(current)
    profile.witness.state = WitnessState(replace(profile.witness.state.committed, root="wrong-root"))
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)


def test_key_loss_and_witness_outage_leave_canonical_revocation_available(custody):
    profile, provider = custody
    _, request = seed(profile)
    dataset = profile.witness.state.committed.dataset
    provider._path(dataset, 1).unlink()
    profile.witness.available = False
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    assert profile.withdraw(profile.basis)
    assert submit_owner_transition(profile.owner, "synthetic-system-revoke", "revoke_consent", {},
                                   profile.system_receipt) == {"current_state": "REVOKED"}


def test_nonrotation_preparation_cannot_use_rotation_reconciliation(custody):
    profile, _ = custody
    command = profile.draft()
    profile.prepare_write(command)
    profile.witness.on_prepare = lambda: setattr(profile, "time", profile.time + 121)
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, command)
    expected = profile.witness.state.prepared
    assert not expected.rotation_only
    with pytest.raises(OSError):
        profile.reopen().reconcile_rotation_synthetic(profile.owner, expected, declared=True, confirmed=True)
    assert profile.witness.state.prepared == expected


def test_generation_selector_tampering_and_standalone_mount_refuse(custody):
    profile, _ = custody
    _, request = seed(profile)
    rotate(profile)
    with pytest.raises(OSError), profile.reopen().ontology.transaction():
        pytest.fail("An integrated database cannot be mounted without its witness")
    with sqlite3.connect(profile.path) as db:
        db.execute("UPDATE ontology_custody SET generation=1 WHERE id=1")
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)


def test_recovery_response_interruption_retries_only_matching_wrapper(custody, monkeypatch):
    profile, provider = custody
    _, request = seed(profile)
    dataset = profile.witness.state.committed.dataset
    capsule = provider.recovery_capsule(dataset, 1, b"r" * 32)
    provider._path(dataset, 1).unlink()
    publish = provider._publish

    def interrupt_after_publish(material):
        publish(material)
        raise OSError("Synthetic response interruption after atomic publication")

    with monkeypatch.context() as fault:
        fault.setattr(provider, "_publish", interrupt_after_publish)
        with pytest.raises(OSError):
            recover(profile, dataset, 1, capsule)
    recover(profile, dataset, 1, capsule)
    assert profile.app.query(profile.owner, request).claims
