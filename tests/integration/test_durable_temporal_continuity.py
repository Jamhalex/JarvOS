"""Disposable installation integration for the canonical temporal frontier."""

import json
from multiprocessing import get_context
from tempfile import TemporaryDirectory
from threading import RLock
import sqlite3

import pytest

from jarvos.application.local_reads import item_binding
from jarvos.application.temporal_disclosure import exact_item_disclosure
from jarvos.infrastructure.storage.bootstrap import FixtureBootstrap
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.temporal_frontier import TemporalFrontierRepository
from jarvos.temporal.frontier import ContinuityDisposition, ContinuityReason, InstallationBinding
from tests.integration.test_session_consent_temporal import SequenceSource, moment


ITEM = "a" * 64
BINDING = item_binding(ITEM)


@pytest.fixture
def installation(tmp_path):
    with TemporaryDirectory(prefix="jarvos-bootstrap-fixture-", dir=tmp_path) as workspace:
        bootstrap = FixtureBootstrap(workspace, b"x" * 32)
        root = bootstrap.initialize()
        marker = json.loads((root / "installation.json").read_text())
        binding = InstallationBinding(marker["binding"])
        original = LocalEnforcementStore(root / "governance", require_initialized=True)
        with original.transaction() as db:
            TemporalFrontierRepository(db, binding).initialize_fresh(moment(100))
        yield bootstrap, binding


def selected(bootstrap, binding, values):
    return LocalEnforcementStore(
        bootstrap.root / "governance", require_initialized=True, enrolled_only=True,
        verify_presence=lambda *_: True, clock=lambda: -1000,
        temporal_source=SequenceSource(values), temporal_validation=True,
        durable_temporal_binding=binding, durable_temporal_root=bootstrap.root,
        durable_temporal_path_check=bootstrap._check,
    )


def current(bootstrap, binding):
    plain = LocalEnforcementStore(bootstrap.root / "governance", require_initialized=True)
    with plain.transaction() as db:
        return TemporalFrontierRepository(db, binding).load()


def canonical_rows(bootstrap, query):
    with sqlite3.connect(bootstrap.root / "governance/enforcement.sqlite3") as db:
        return db.execute(query).fetchall()


def test_installation_binding_and_same_boot_restart(installation):
    bootstrap, binding = installation
    first = selected(bootstrap, binding, [moment(101)])
    token = first.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    assert current(bootstrap, binding).accepted_sequence == 2
    restarted = selected(bootstrap, binding, [moment(102)])
    restarted.verify_lifecycle_owner(token)
    frontier = current(bootstrap, binding)
    assert frontier.accepted_sequence == 3 and frontier.reading.observed_at_utc == moment(102).observed_at_utc
    assert first._previous_temporal_reading is None and restarted._previous_temporal_reading is None


def test_failed_authorization_rolls_back_frontier_and_audit(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(101), moment(102)])
    enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    before = current(bootstrap, binding)
    journal = canonical_rows(bootstrap, "SELECT id FROM journal ORDER BY rowid")
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        enforcement.verify_lifecycle_owner("wrong-token")
    assert current(bootstrap, binding) == before
    assert canonical_rows(bootstrap, "SELECT id FROM journal ORDER BY rowid") == journal


def test_mandatory_audit_failure_rolls_back_owner_and_frontier(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(101)])
    with sqlite3.connect(bootstrap.root / "governance/enforcement.sqlite3") as db:
        db.execute("CREATE TRIGGER deny_audit BEFORE INSERT ON journal BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END")
    with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
        enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    assert current(bootstrap, binding).accepted_sequence == 1
    assert canonical_rows(bootstrap, "SELECT principal FROM installation_owner") == []
    assert canonical_rows(bootstrap, "SELECT id FROM journal") == []


def test_interrupted_canonical_transaction_rolls_back_frontier(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(101)])
    with pytest.raises(RuntimeError, match="interrupted"):
        with enforcement.transaction() as db:
            db.execute("INSERT INTO journal VALUES ('interrupted','actor','fixture.read','',101)")
            raise RuntimeError("interrupted")
    assert current(bootstrap, binding).accepted_sequence == 1
    assert canonical_rows(bootstrap, "SELECT id FROM journal") == []


def test_missing_or_mismatched_frontier_refuses_without_reinitialization(installation):
    bootstrap, binding = installation
    with sqlite3.connect(bootstrap.root / "governance/enforcement.sqlite3") as db:
        db.execute("DELETE FROM temporal_frontier")
    enforcement = selected(bootstrap, binding, [moment(101)])
    with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_INVALID"):
        enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    assert canonical_rows(bootstrap, "SELECT count(*) FROM temporal_frontier") == [(0,)]
    assert canonical_rows(bootstrap, "SELECT count(*) FROM installation_owner") == [(0,)]


def test_installation_marker_or_binding_mismatch_refuses_selection(installation):
    bootstrap, binding = installation
    wrong = InstallationBinding("0" * 64)
    enforcement = selected(bootstrap, wrong, [moment(101)])
    with pytest.raises(PermissionError, match="TEMPORAL_INSTALLATION_INVALID"):
        enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    assert current(bootstrap, binding).accepted_sequence == 1

    marker_path = bootstrap.root / "installation.json"
    marker = json.loads(marker_path.read_text())
    marker["binding"] = "0" * 64
    marker_path.write_text(json.dumps(marker))
    with pytest.raises(PermissionError):
        selected(bootstrap, binding, [moment(101)])


@pytest.mark.parametrize("bad, reason", [
    (moment(102, wall=False), ContinuityReason.SOURCE_UNAVAILABLE),
    (moment(100), ContinuityReason.WALL_REGRESSION),
    (moment(102, boot="rebooted"), ContinuityReason.BOOT_CHANGED),
    (moment(500, mono=102_000_000_000), ContinuityReason.FORWARD_MOVEMENT),
])
def test_uncertainty_suspends_and_cannot_auto_resume(installation, bad, reason):
    bootstrap, binding = installation
    first = selected(bootstrap, binding, [moment(101), bad])
    token = first.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        first.verify_lifecycle_owner(token)
    frontier = current(bootstrap, binding)
    assert frontier.accepted_sequence == 2
    assert frontier.disposition is ContinuityDisposition.SUSPENDED and frontier.reason is reason
    restarted = selected(bootstrap, binding, [moment(103)])
    with pytest.raises(PermissionError, match="TEMPORAL_FRONTIER_SUSPENDED"):
        restarted.verify_lifecycle_owner(token)
    assert current(bootstrap, binding) == frontier


def test_source_exception_suspends_without_fabricated_time(installation):
    bootstrap, binding = installation
    first = selected(bootstrap, binding, [moment(101), None])
    token = first.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE_UNAVAILABLE"):
        first.verify_lifecycle_owner(token)
    frontier = current(bootstrap, binding)
    assert frontier.disposition is ContinuityDisposition.SUSPENDED
    assert frontier.reading.observed_at_utc == moment(101).observed_at_utc


def test_revocation_and_withdrawal_survive_clock_fault(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(101), moment(102), moment(103), moment(104), moment(103)])
    token = enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    assert enforcement.withdraw(token, "OPERATIONAL", receipt)
    enforcement.revoke_session(token)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        enforcement.verify_lifecycle_owner(token)
    assert current(bootstrap, binding).disposition is ContinuityDisposition.SUSPENDED
    assert canonical_rows(bootstrap, "SELECT revoked FROM sessions") == [(1,)]
    assert canonical_rows(bootstrap, "SELECT revoked FROM receipts") == [(1,)]


def test_one_time_confirmation_consumption_survives_rejected_retry(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(t) for t in (101, 102, 103, 104, 105)])
    token = enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", operation="action", phase="execute",
                                resource="fixture:one", purpose="edit", scopes=["local.write"],
                                expires=200, declared=True)
    params = dict(operation="action", resource="fixture:one", purpose="edit", scopes=["local.write"])
    challenge = enforcement.challenge(token, "OPERATIONAL", receipt, level=2, **params)
    enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **params)
    before = current(bootstrap, binding)
    with pytest.raises(PermissionError, match="CONFIRMATION_CONSUMED"):
        enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **params)
    assert current(bootstrap, binding) == before
    assert canonical_rows(bootstrap, "SELECT consumed FROM challenges") == [(1,)]


def test_final_disclosure_uses_two_committed_frontier_observations(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(t) for t in (101, 102, 103, 104)])
    token = enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    with exact_item_disclosure(
        enforcement, token, ITEM, receipt, state_provider=lambda: "OPERATIONAL",
        reader=lambda identifier, **_: {"record_id": identifier, "content": "synthetic"},
        writer_lock=lambda: RLock(),
    ) as (status, response):
        assert status == 200 and response["item"]["content"] == "synthetic"
        assert current(bootstrap, binding).accepted_sequence == 5
        assert canonical_rows(bootstrap, "SELECT created FROM journal WHERE kind='data.read' ORDER BY rowid") == [
            (103,), (104,),
        ]


def test_final_disclosure_uncertainty_withholds_content(installation):
    bootstrap, binding = installation
    enforcement = selected(bootstrap, binding, [moment(101), moment(102), moment(103), moment(104, wall=False)])
    token = enforcement.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        with exact_item_disclosure(
            enforcement, token, ITEM, receipt, state_provider=lambda: "OPERATIONAL",
            reader=lambda identifier, **_: {"record_id": identifier, "content": "synthetic"},
            writer_lock=lambda: RLock(),
        ):
            pytest.fail("Uncertain content must not reach response handoff")
    frontier = current(bootstrap, binding)
    assert frontier.accepted_sequence == 4 and frontier.disposition is ContinuityDisposition.SUSPENDED
    assert canonical_rows(bootstrap, "SELECT created FROM journal WHERE kind='data.read'") == [(103,)]


def test_default_canonical_protection_keeps_existing_prerequisites(installation):
    bootstrap, binding = installation
    fixture = selected(bootstrap, binding, [moment(101), moment(102), moment(103, wall=False)])
    token = fixture.issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    receipt = fixture.grant(token, "OPERATIONAL", expires=200, declared=True, **BINDING)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        fixture.verify_lifecycle_owner(token)
    protective = LocalEnforcementStore(bootstrap.root / "governance", require_initialized=True,
                                       enrolled_only=True, clock=lambda: 104)
    assert protective.withdraw(token, "OPERATIONAL", receipt)
    protective.revoke_session(token)
    assert canonical_rows(bootstrap, "SELECT revoked FROM receipts") == [(1,)]
    assert canonical_rows(bootstrap, "SELECT revoked FROM sessions") == [(1,)]


def _verify_in_process(store, token, queue, release):
    release.wait()
    try:
        store.verify_lifecycle_owner(token)
        queue.put("ok")
    except Exception as exc:
        queue.put(type(exc).__name__ + ":" + str(exc))


def test_independent_processes_share_committed_frontier(installation):
    bootstrap, binding = installation
    token = selected(bootstrap, binding, [moment(101)]).issue_owner_session(f"uid:{bootstrap.uid}", enroll=True)
    first = selected(bootstrap, binding, [moment(102)])
    second = selected(bootstrap, binding, [moment(102)])
    process = get_context("fork")
    queue, release = process.Queue(), process.Event()
    workers = [process.Process(target=_verify_in_process, args=(store, token, queue, release))
               for store in (first, second)]
    for worker in workers:
        worker.start()
    release.set()
    results = [queue.get(timeout=10) for _ in workers]
    for worker in workers:
        worker.join(timeout=10)
        assert worker.exitcode == 0
    assert results == ["ok", "ok"]
    assert current(bootstrap, binding).accepted_sequence == 4


def test_default_production_composition_stays_unselected(tmp_path):
    store = LocalEnforcementStore(tmp_path / "governance", clock=lambda: 100,
                                  verify_presence=lambda *_: True, enrolled_only=True)
    token = store.issue_owner_session("fixture-owner", enroll=True)
    assert token
    with sqlite3.connect(store.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name='temporal_frontier'").fetchone() is None
