import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from uuid import UUID

import pytest

from jarvos.application import lifecycle as lifecycle_app, owner_privacy
from jarvos.application.events.contracts import Namespace, Partition, Producer, Stream
from jarvos.application.events.ports import Subscription
from jarvos.application.events.replay import ReplayLimits, ReplayScope
from jarvos.domain.events.facts import LifecycleState
from jarvos.infrastructure.storage import lifecycle
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.event_coordination import SyntheticLifecycleHistory, SyntheticLifecyclePublisher
from jarvos.infrastructure.storage.event_replay import ReplayStatus
from jarvos.infrastructure.storage.event_sqlite import EventUnavailable, SyntheticEventStore

from tests.helpers.runtime import init_runtime_security
from tests.unit.test_event_replay import Witness

KEY = b"c" * 32
LIMITS = ReplayLimits(128, 100_000, 2000)
STEPS = (
    ("confirm_authority", {"authority_acknowledged": True}),
    ("save_limits", {"limits": {"memory_policy": "synthetic", "automation_policy": "disabled",
                                "external_models_policy": "disabled"}}),
    ("set_relation_mode", {"relation_mode": "active_confirmed"}),
    ("activate_minimal_core", {}),
    ("enter_operational", {}),
)


def sql(path, statement, args=()):
    with sqlite3.connect(path) as db:
        return db.execute(statement, args).fetchall()


class Fixture:
    def __init__(self, root, monkeypatch):
        monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(root))
        init_runtime_security(str(root))
        self.time = 1000.0
        self.canonical = LocalEnforcementStore(
            lifecycle.enforcement_directory(), clock=lambda: self.time,
            verify_presence=lambda principal, role, channel: (principal, role, channel) == ("owner", "owner", "native"),
            enrolled_only=True,
        )
        monkeypatch.setattr(owner_privacy, "owner_privacy_store", lambda: self.canonical)
        self.token = self.canonical.issue_owner_session("owner", enroll=True)
        self.stream = Stream(Partition(UUID(int=1), Namespace.SYSTEM, None), Producer.LIFECYCLE, UUID(int=2))
        self.sub = Subscription(UUID(int=3), 1, UUID(int=4), self.stream)
        self.scope = ReplayScope((self.sub,))
        self.witness = Witness()
        self.path = root / "isolated-events.db"
        self.settings = {"streams": (self.stream,), "subscriptions": (self.sub,)}
        self.event_db = SyntheticEventStore.create(self.path, KEY, **self.settings)
        self.canonical_path = self.canonical.directory / "enforcement.sqlite3"

    def publish(self):
        SyntheticLifecyclePublisher(self.canonical, self.event_db, self.scope).reconcile(self.token)

    def history(self):
        store = SyntheticEventStore(self.path, KEY, **self.settings)
        return SyntheticLifecycleHistory(self.canonical, store, self.scope, self.witness)

    def prepare(self, command, context, event_id=None):
        event_id = event_id or f"synthetic-{command}"
        receipt = self.canonical.grant(
            self.token, owner_privacy.lifecycle_state(), operation="lifecycle", phase="transition",
            resource=lifecycle_app.lifecycle_binding(event_id, command, context), purpose=command,
            scopes=["lifecycle.transition"], expires=1120.0, declared=True,
        )
        return self.token, event_id, command, context, receipt

    def onboard(self):
        for command, context in STEPS:
            lifecycle_app.submit_owner_transition(*self.prepare(command, context))

    def receipt(self, history, **kwargs):
        options = {"operation": "audit", "phase": "read", "resource": history.receipt_resource,
                   "purpose": "synthetic.lifecycle.history", "scopes": ["audit.read"], "expires": 1060.0,
                   "declared": True}
        options.update(kwargs)
        return self.canonical.grant(self.token, owner_privacy.lifecycle_state(), **options)

    def build(self, history, receipt):
        generation = history.start(self.token, receipt, LIMITS)
        assert history.step(self.token, receipt, generation) is ReplayStatus.PUBLISHED
        return generation

    def outbox_count(self):
        return sql(self.path, "SELECT COUNT(*) FROM outbox")[0][0]


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    return Fixture(tmp_path, monkeypatch)


def test_reconciliation_uses_one_canonical_commit_for_duplicate_source(fixture):
    request = fixture.prepare(*STEPS[0])
    for _ in range(2):
        lifecycle_app.submit_owner_transition(*request)
        fixture.publish()
    assert fixture.outbox_count() == 1
    [row] = sql(fixture.canonical_path, "SELECT outcome,resulting_revision FROM lifecycle_dispositions")
    assert row == ("committed", 1)
    store = fixture.event_db
    with store._connection() as db:
        event = store._read_event(db, fixture.stream, store._stream_id(fixture.stream), 1)
    assert event.payload.current is LifecycleState.AUTHORITY_CONFIRMED
    assert event.payload.source_revision == event.sequence == 1
    assert request[1].encode() not in fixture.path.read_bytes()
    assert request[-1].encode() not in fixture.path.read_bytes()


def test_restart_reconciles_atomic_publication_failure_without_repeating_transition(fixture):
    fixture.onboard()
    sql(fixture.path, "CREATE TRIGGER fail AFTER INSERT ON outbox WHEN NEW.sequence=3 "
        "BEGIN SELECT RAISE(ABORT, 'synthetic interruption'); END")
    with pytest.raises(sqlite3.IntegrityError):
        fixture.publish()
    assert fixture.outbox_count() == 0
    assert lifecycle.read_revision() == 5
    assert sql(fixture.canonical_path, "SELECT COUNT(*) FROM journal WHERE kind='lifecycle.committed'") == [(5,)]
    sql(fixture.path, "DROP TRIGGER fail")
    reopened = SyntheticEventStore(fixture.path, KEY, **fixture.settings)
    SyntheticLifecyclePublisher(fixture.canonical, reopened, fixture.scope).reconcile(fixture.token)
    fixture.publish()
    assert fixture.outbox_count() == 5
    history = fixture.history()
    receipt = fixture.receipt(history)
    generation = history.start(fixture.token, receipt, replace(LIMITS, records=2))
    assert history.step(fixture.token, receipt, generation) is ReplayStatus.PAUSED
    assert fixture.history().step(fixture.token, receipt, generation) is ReplayStatus.PAUSED
    assert fixture.history().step(fixture.token, receipt, generation) is ReplayStatus.PUBLISHED
    page = fixture.history().read_page(fixture.token, receipt, offset=1, limit=2)
    assert page.count == 5 and page.has_more
    assert [entry.current for entry in page.entries] == [LifecycleState.LIMITS_DEFINED, LifecycleState.RELATION_MODE_SET]


def test_canonical_audit_failure_and_pending_snapshot_withhold_publication(fixture):
    request = fixture.prepare(*STEPS[0])
    sql(fixture.canonical_path, "CREATE TRIGGER fail BEFORE INSERT ON journal WHEN NEW.kind='lifecycle.committed' "
        "BEGIN SELECT RAISE(ABORT, 'synthetic audit failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        lifecycle_app.submit_owner_transition(*request)
    with pytest.raises(EventUnavailable, match="withheld"):
        fixture.publish()
    assert fixture.outbox_count() == 0
    sql(fixture.canonical_path, "DROP TRIGGER fail")
    lifecycle.reconcile_canonical_audit(fixture.canonical)
    with pytest.raises((EventUnavailable, PermissionError)):
        fixture.publish()
    lifecycle_app.submit_owner_transition(*request)
    fixture.publish()
    assert fixture.outbox_count() == 1


@pytest.mark.parametrize("proof", ["authorization", "commit", "snapshot"])
def test_missing_or_inconsistent_source_proof_refuses_replication(fixture, proof):
    lifecycle_app.submit_owner_transition(*fixture.prepare(*STEPS[0]))
    if proof == "snapshot":
        snapshot = lifecycle.load_snapshot()
        snapshot["event_dedup_index"] = {}
        lifecycle.persist_snapshot(snapshot)
    else:
        kind = {"authorization": "lifecycle.authorize", "commit": "lifecycle.committed"}[proof]
        sql(fixture.canonical_path, "DELETE FROM journal WHERE kind=?", (kind,))
    with pytest.raises(EventUnavailable):
        fixture.publish()
    assert fixture.outbox_count() == 0


def test_fabricated_outbox_event_cannot_release(fixture):
    fixture.onboard()
    fixture.publish()
    store = fixture.event_db
    with store._connection() as db:
        original = store._read_event(db, fixture.stream, store._stream_id(fixture.stream), 1)
    invented = replace(original, event_id=UUID(int=90), source_key=replace(original.source_key, commit_ref=UUID(int=91)))
    store.producer(fixture.stream).publish(UUID(int=90), invented)
    history = fixture.history()
    receipt = fixture.receipt(history)
    with pytest.raises(EventUnavailable):
        fixture.publish()
    with pytest.raises(EventUnavailable):
        history.start(fixture.token, receipt, LIMITS)


def test_event_storage_outage_preserves_canonical_withdrawal_and_system_revocation(fixture):
    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    revoke = fixture.prepare("revoke_consent", {})
    offline = fixture.path.with_suffix(".offline")
    fixture.path.rename(offline)
    with pytest.raises(sqlite3.OperationalError):
        fixture.publish()
    with lifecycle.writer_lock():
        assert fixture.canonical.withdraw(fixture.token, owner_privacy.lifecycle_state(), receipt)
    assert lifecycle_app.submit_owner_transition(*revoke)["current_state"] == "REVOKED"
    assert lifecycle.read_revision() == 6
    assert any(row["kind"] == "consent.withdraw" for row in fixture.canonical.audit(fixture.token))
    offline.rename(fixture.path)
    fixture.publish()
    assert fixture.outbox_count() == 6
    with pytest.raises(EventUnavailable):
        fixture.history().read_page(fixture.token, receipt)


@pytest.mark.parametrize("change", ["withdrawn", "expired", "session", "lifecycle"])
def test_current_privacy_and_session_checks_hide_previously_published_history(fixture, change):
    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    assert history.read_page(fixture.token, receipt).count == 5
    if change == "withdrawn":
        with lifecycle.writer_lock():
            assert fixture.canonical.withdraw(fixture.token, owner_privacy.lifecycle_state(), receipt)
    elif change == "expired":
        fixture.time = 1060.0
    elif change == "session":
        fixture.canonical.revoke_session(fixture.token)
    else:
        lifecycle_app.submit_owner_transition(*fixture.prepare("pause_system", {}))
    with pytest.raises((EventUnavailable, PermissionError)):
        history.read_page(fixture.token, receipt)


def test_current_exact_receipt_and_successful_audit_required_for_release(fixture):
    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    wrong = fixture.receipt(history, resource="unrelated-resource")
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        history.read_page(fixture.token, wrong)
    sql(fixture.canonical_path, "CREATE TRIGGER fail BEFORE INSERT ON journal WHEN NEW.kind='audit.read' "
        "BEGIN SELECT RAISE(ABORT, 'synthetic read audit fault'); END")
    with pytest.raises(sqlite3.IntegrityError):
        history.read_page(fixture.token, receipt)
    sql(fixture.canonical_path, "DROP TRIGGER fail")
    assert history.read_page(fixture.token, receipt).count == 5


def test_history_rechecks_consent_expiry_after_projection_read(fixture, monkeypatch):
    from jarvos.infrastructure.storage.event_replay import SyntheticReplay

    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    original = SyntheticReplay.read_page

    def read_expiring(*args, **kwargs):
        page = original(*args, **kwargs)
        fixture.time = 1060.0
        return page

    monkeypatch.setattr(SyntheticReplay, "read_page", read_expiring)
    with pytest.raises(PermissionError, match="CONSENT_EXPIRED"):
        history.read_page(fixture.token, receipt)
    assert sql(fixture.canonical_path, "SELECT COUNT(*) FROM journal WHERE kind='audit.read'") == [(0,)]


def test_concurrent_withdrawal_serializes_with_projection_release(fixture, monkeypatch):
    from jarvos.infrastructure.storage.event_replay import SyntheticReplay

    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    reading = Event()
    release = Event()
    withdrawing = Event()
    original = SyntheticReplay.read_page

    def held_read(*args, **kwargs):
        page = original(*args, **kwargs)
        reading.set()
        assert release.wait(timeout=5)
        return page

    def withdraw():
        withdrawing.set()
        with lifecycle.writer_lock():
            return fixture.canonical.withdraw(fixture.token, owner_privacy.lifecycle_state(), receipt)

    monkeypatch.setattr(SyntheticReplay, "read_page", held_read)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(history.read_page, fixture.token, receipt)
        try:
            assert reading.wait(timeout=5)
            revocation = pool.submit(withdraw)
            assert withdrawing.wait(timeout=5)
            assert not revocation.done()
        finally:
            release.set()
        assert reader.result(timeout=5).count == 5
        assert revocation.result(timeout=5)
    with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
        history.read_page(fixture.token, receipt)


@pytest.mark.parametrize("stale", ["database", "checkpoint"])
def test_stale_event_generation_cannot_release_after_restart(fixture, stale):
    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    backup = fixture.path.read_bytes()
    (old_payload,), = sql(fixture.path, "SELECT payload FROM synthetic_replay_v1")
    fixture.build(history, receipt)
    if stale == "database":
        fixture.path.write_bytes(backup)
    else:
        sql(fixture.path, "UPDATE synthetic_replay_v1 SET payload=?", (old_payload,))
    fixture.publish()  # A verified delivery prefix cannot vouch for a stale projection generation.
    with pytest.raises(EventUnavailable):
        fixture.history().read_page(fixture.token, receipt)


def test_reconciliation_and_consumer_only_project_with_zero_execution(fixture, monkeypatch):
    fixture.onboard()
    before = lifecycle.load_snapshot()

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected source command or effect invocation")

    monkeypatch.setattr(lifecycle_app, "submit_owner_transition", forbidden)
    monkeypatch.setattr(LocalEnforcementStore, "authorize_transition", forbidden)
    monkeypatch.setattr(LocalEnforcementStore, "reserve", forbidden)
    monkeypatch.setattr(LocalEnforcementStore, "start", forbidden)
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    assert history.read_page(fixture.token, receipt).count == 5
    assert lifecycle.load_snapshot() == before
    assert sql(fixture.canonical_path, "SELECT COUNT(*) FROM claims") == [(0,)]
    assert not hasattr(history, "reconcile")
    assert not hasattr(history, "publish")
