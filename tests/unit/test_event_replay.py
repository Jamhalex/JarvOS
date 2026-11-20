import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import RLock
from uuid import UUID, uuid4

import pytest

from jarvos.application.events.contracts import (
    EventEnvelope, EventType, Namespace, Partition, Producer, ScopedReference, SourceKey, Stream,
)
from jarvos.application.events.ports import Subscription
from jarvos.application.events.replay import ReplayLimits, ReplayPolicyView, ReplayScope, translate
from jarvos.application.events.synthetic_codec import decode, encode
from jarvos.domain.events.facts import LifecycleState, SuppressionRecorded, SuppressionRecordedV2
from jarvos.infrastructure.storage.event_replay import ReplayStatus, SyntheticReplay
from jarvos.infrastructure.storage.event_sqlite import EventUnavailable, IdentityConflict, SyntheticEventStore

NOW = datetime(2031, 2, 3, tzinfo=timezone.utc)
KEY = b"r" * 32
LIMITS = ReplayLimits(128, 100_000, 1000)


def identifier(n):
    return UUID(int=n)


class Head:
    current = None
    pending = None
    interrupted = False

    def prepare(self, expected, candidate):
        assert self.current == expected and self.pending is None
        self.pending = candidate

    def finalize(self, candidate):
        assert self.pending == candidate
        if self.interrupted:
            raise EventUnavailable("synthetic projection withheld")
        self.current, self.pending = candidate, None


class Witness:
    def __init__(self):
        self.lock = RLock()
        self.heads = {}

    @contextmanager
    def guard(self, profile):
        with self.lock:
            yield self.heads.setdefault(profile, Head())


class Policy:
    def __init__(self, view):
        self.view = view
        self.lock = RLock()

    @contextmanager
    def guard(self, scope):
        with self.lock:
            yield self.view

    def change(self, **changes):
        with self.lock:
            self.view = replace(self.view, **changes)


def subscription(context, stream):
    partition = Partition(identifier(1), Namespace.CONTEXT, identifier(context))
    return Subscription(identifier(2), 1, identifier(3), Stream(partition, Producer.PRIVACY, identifier(stream)))


def ref(sub, n):
    return ScopedReference(sub.stream.partition, identifier(n))


def event(sub, n, *, cause=None, visibility=90, retention=91, v2=False):
    fact = SuppressionRecordedV2 if v2 else SuppressionRecorded
    return EventEnvelope(
        1, EventType.SUPPRESSION_RECORDED, 2 if v2 else 1, identifier(n), sub.stream, 1,
        SourceKey(identifier(n + 500), 0), NOW, None, None,
        ref(sub, cause) if cause is not None else None, ref(sub, visibility), ref(sub, retention),
        fact(identifier(n + 600), n),
    )


class Fixture:
    def __init__(self, path):
        self.first = subscription(4, 10)
        self.second = subscription(4, 11)
        self.other = subscription(5, 10)
        self.scope = ReplayScope((self.second, self.first))
        self.witness = Witness()
        self.policy = Policy(ReplayPolicyView(
            self.scope, LifecycleState.OPERATIONAL, True, uuid4(), NOW,
            {ref(self.first, 91): NOW + timedelta(days=1), ref(self.first, 92): NOW + timedelta(seconds=1)},
            frozenset({ref(self.first, 90)}), frozenset(),
        ))
        self.settings = {
            "streams": tuple(sub.stream for sub in (self.first, self.second, self.other)),
            "subscriptions": (self.first, self.second, self.other),
        }
        self.path = path
        self.store = SyntheticEventStore.create(path, KEY, **self.settings)

    def driver(self, **options):
        store = SyntheticEventStore(self.path, KEY, **self.settings)
        return SyntheticReplay(store, self.scope, self.policy, self.witness, **options)

    def publish(self, sub, n, **options):
        return self.store.producer(sub.stream).publish(identifier(n + 1000), event(sub, n, **options))

    def build(self, driver):
        generation = driver.start(LIMITS)
        assert driver.step(generation) is ReplayStatus.PUBLISHED


@pytest.fixture
def fixture(tmp_path):
    return Fixture(tmp_path / "events.db")


def ids(page):
    return [entry.event_id.int for entry in page.entries]


def sql(path, statement, params=()):
    with sqlite3.connect(path) as db:
        return db.execute(statement, params).fetchall()


def test_restart_resumes_ordered_fixed_stream_watermarks(fixture):
    fixture.publish(fixture.second, 21, cause=20, v2=True)
    fixture.publish(fixture.first, 20)
    driver = fixture.driver()
    generation = driver.start(replace(LIMITS, records=1))
    assert driver.step(generation) is ReplayStatus.PAUSED
    with pytest.raises(EventUnavailable, match="synthetic projection withheld"):
        driver.read_page()
    fixture.publish(fixture.first, 22)
    reopened = fixture.driver()
    assert reopened.step(generation) is ReplayStatus.PUBLISHED
    assert reopened.step(generation) is ReplayStatus.PUBLISHED
    assert ids(reopened.read_page()) == [20, 21]
    fixture.build(reopened)
    assert ids(reopened.read_page()) == [20, 22, 21]


def test_byte_budget_stops_at_authenticated_record_boundary(fixture):
    fixture.publish(fixture.first, 20)
    fixture.publish(fixture.first, 21)
    size, = sql(fixture.path, "SELECT length(o.payload)+length(s.payload)+length(a.payload)"
                " FROM outbox o JOIN source_mutations s USING(event) JOIN audit_intents a USING(event)"
                " WHERE sequence=1")[0]
    driver = fixture.driver()
    too_small = driver.start(replace(LIMITS, bytes=size - 1))
    assert driver.step(too_small) is ReplayStatus.PAUSED
    with pytest.raises(EventUnavailable):
        driver.read_page()
    enough_for_one = driver.start(replace(LIMITS, bytes=size))
    assert driver.step(enough_for_one) is ReplayStatus.PAUSED
    assert fixture.driver().step(enough_for_one) is ReplayStatus.PUBLISHED
    assert ids(driver.read_page()) == [20, 21]


def test_elapsed_deadline_leaves_unprocessed_position_for_retry(fixture):
    fixture.publish(fixture.first, 20)
    fixture.publish(fixture.first, 21)
    ticks = iter((0.0, 0.0, 0.001, 0.01))
    driver = fixture.driver(clock=lambda: next(ticks))
    generation = driver.start(replace(LIMITS, milliseconds=5))
    assert driver.step(generation) is ReplayStatus.PAUSED
    reopened = fixture.driver(clock=lambda: 1.0)
    assert reopened.step(generation) is ReplayStatus.PUBLISHED
    assert ids(reopened.read_page()) == [20, 21]


def test_consent_withdrawal_and_new_frontier_withhold_staged_and_live_data(fixture):
    fixture.publish(fixture.first, 20)
    driver = fixture.driver()
    fixture.build(driver)
    fixture.publish(fixture.first, 21)
    generation = driver.start(replace(LIMITS, records=1))
    assert driver.step(generation) is ReplayStatus.PAUSED
    fixture.policy.change(consent=False, frontier=uuid4())
    with pytest.raises(EventUnavailable):
        driver.step(generation)
    with pytest.raises(EventUnavailable):
        driver.read_page()
    fixture.policy.change(consent=True, frontier=uuid4(), suppressed=frozenset({ref(fixture.first, 20)}))
    with pytest.raises(EventUnavailable):
        driver.step(generation)
    fixture.build(driver)
    assert ids(driver.read_page()) == [21]


@pytest.mark.parametrize("state", [LifecycleState.MINIMAL_CORE_ACTIVE, LifecycleState.PAUSED,
                                   LifecycleState.REVOKED, LifecycleState.ERROR_SAFE])
def test_lifecycle_denies_projection_read_and_replay(fixture, state):
    driver = fixture.driver()
    fixture.build(driver)
    fixture.policy.change(lifecycle=state, frontier=uuid4())
    with pytest.raises(EventUnavailable):
        driver.read_page()
    with pytest.raises(EventUnavailable):
        driver.start(LIMITS)


def test_retention_expiry_invalidates_active_and_transitive_dependents(fixture):
    fixture.publish(fixture.first, 20, retention=92)
    fixture.publish(fixture.second, 21, cause=20)
    fixture.publish(fixture.second, 22, cause=21)
    fixture.publish(fixture.first, 23)
    driver = fixture.driver()
    fixture.build(driver)
    assert driver.read_page().count == 4
    fixture.policy.change(now=NOW + timedelta(seconds=1))
    with pytest.raises(EventUnavailable):
        driver.read_page()
    fixture.build(driver)
    assert ids(driver.read_page()) == [23]


def test_hidden_records_and_dependents_do_not_change_visible_pages(fixture, tmp_path):
    reference = Fixture(tmp_path / "reference.db")
    reference.publish(reference.first, 20)
    reference.publish(reference.first, 24)
    fixture.publish(fixture.first, 20)
    fixture.publish(fixture.first, 25, visibility=95, retention=92)
    fixture.publish(fixture.first, 24)
    fixture.publish(fixture.second, 21)
    fixture.publish(fixture.second, 22, cause=21)
    fixture.publish(fixture.second, 23, cause=22)
    fixture.policy.change(suppressed=frozenset({ref(fixture.second, 21)}), frontier=uuid4())
    drivers = [current.driver() for current in (reference, fixture)]
    for current, driver in zip((reference, fixture), drivers):
        current.build(driver)
        current.policy.change(now=NOW + timedelta(seconds=1))
    for offset in range(3):
        assert drivers[0].read_page(offset=offset, limit=1) == drivers[1].read_page(offset=offset, limit=1)
    assert ids(drivers[1].read_page()) == [20, 24]


def test_visible_merge_places_dependencies_first_even_across_streams(fixture):
    fixture.publish(fixture.first, 20, cause=21)
    fixture.publish(fixture.second, 21)
    driver = fixture.driver()
    fixture.build(driver)
    assert ids(driver.read_page()) == [21, 20]


def test_context_boundary_checks_scope_policy_and_event_references(fixture):
    fixture.publish(fixture.other, 20)
    driver = fixture.driver()
    fixture.build(driver)
    assert driver.read_page().count == 0
    with pytest.raises(ValueError):
        ReplayScope((fixture.first, fixture.other))
    with pytest.raises(ValueError):
        fixture.policy.change(suppressed=frozenset({ref(fixture.other, 20)}))
    other_scope = ReplayScope((fixture.other,))
    with pytest.raises(ValueError):
        fixture.policy.change(scope=other_scope)
    fixture.policy.change(scope=other_scope, retention={}, visible=frozenset())
    with pytest.raises(EventUnavailable):
        driver.read_page()


@pytest.mark.parametrize("fault", ["gap", "missing_parent", "cycle"])
def test_incomplete_or_contradictory_source_never_publishes(fixture, fault):
    fixture.publish(fixture.first, 20, cause=21 if fault == "cycle" else None)
    fixture.publish(fixture.first, 21, cause={"missing_parent": 30, "cycle": 20}.get(fault))
    fixture.publish(fixture.first, 22)
    driver = fixture.driver()
    generation = driver.start(LIMITS)
    if fault == "gap":
        sql(fixture.path, "DELETE FROM outbox WHERE sequence=2")
    with pytest.raises(EventUnavailable, match="synthetic projection withheld"):
        driver.step(generation)
    with pytest.raises(EventUnavailable, match="synthetic projection withheld"):
        driver.read_page()


def test_durable_duplicate_and_conflict_never_duplicate_projection(fixture):
    first = fixture.publish(fixture.first, 20)
    assert fixture.publish(fixture.first, 20) == first
    with pytest.raises(IdentityConflict):
        fixture.publish(fixture.first, 20, v2=True)
    with pytest.raises(IdentityConflict):
        fixture.publish(fixture.second, 20)
    driver = fixture.driver()
    fixture.build(driver)
    assert ids(driver.read_page()) == [20]


@pytest.mark.parametrize("fault", ["database", "checkpoint", "ciphertext"])
def test_external_witness_rejects_stale_database_or_checkpoint(fixture, fault):
    fixture.publish(fixture.first, 20)
    driver = fixture.driver()
    fixture.build(driver)
    backup = fixture.path.read_bytes()
    payload = sql(fixture.path, "SELECT payload FROM synthetic_replay_v1")[0][0]
    fixture.publish(fixture.first, 21)
    fixture.build(driver)
    assert driver.read_page().count == 2
    if fault == "database":
        fixture.path.write_bytes(backup)
    else:
        stale = payload if fault == "checkpoint" else payload[:-1] + bytes([payload[-1] ^ 1])
        sql(fixture.path, "UPDATE synthetic_replay_v1 SET payload=?", (stale,))
    with pytest.raises(EventUnavailable):
        fixture.driver().read_page()
    with pytest.raises(EventUnavailable):
        fixture.driver().start(LIMITS)


def test_atomic_replacement_survives_failed_write_and_committed_preparation(fixture):
    fixture.publish(fixture.first, 20)
    driver = fixture.driver()
    fixture.build(driver)
    fixture.publish(fixture.first, 21)
    old = driver.start(LIMITS)
    generation = driver.start(LIMITS)
    with pytest.raises(EventUnavailable):
        driver.step(old)
    assert ids(driver.read_page()) == [20]
    sql(fixture.path, "CREATE TRIGGER interrupt BEFORE UPDATE ON synthetic_replay_v1 "
        "BEGIN SELECT RAISE(ABORT, 'synthetic interruption'); END")
    with pytest.raises(sqlite3.IntegrityError):
        driver.step(generation)
    assert ids(driver.read_page()) == [20]
    sql(fixture.path, "DROP TRIGGER interrupt")
    head, = fixture.witness.heads.values()
    head.interrupted = True
    with pytest.raises(EventUnavailable):
        driver.step(generation)
    assert head.pending is not None
    with pytest.raises(EventUnavailable):
        fixture.driver().read_page()
    head.interrupted = False
    assert ids(fixture.driver().read_page()) == [20, 21]
    assert head.pending is None


def test_pending_witness_cannot_finalize_from_restored_parent(fixture):
    fixture.publish(fixture.first, 20)
    driver = fixture.driver()
    generation = driver.start(LIMITS)
    backup = fixture.path.read_bytes()
    head, = fixture.witness.heads.values()
    head.interrupted = True
    with pytest.raises(EventUnavailable):
        driver.step(generation)
    head.interrupted = False
    fixture.path.write_bytes(backup)
    with pytest.raises(EventUnavailable):
        fixture.driver().step(generation)
    assert head.pending is not None


def test_current_checkpoint_cannot_release_against_restored_source_prefix(fixture):
    fixture.publish(fixture.first, 20)
    driver = fixture.driver()
    fixture.build(driver)
    backup = fixture.path.read_bytes()
    fixture.publish(fixture.first, 21)
    fixture.build(driver)
    (payload,), = sql(fixture.path, "SELECT payload FROM synthetic_replay_v1")
    fixture.path.write_bytes(backup)
    sql(fixture.path, "UPDATE synthetic_replay_v1 SET payload=?", (payload,))
    with pytest.raises(EventUnavailable, match="synthetic projection withheld"):
        fixture.driver().read_page()


def test_version_translation_preserves_identity_and_rejects_incompatible_shape(fixture):
    original = event(fixture.first, 20)
    translated = translate(original)
    assert translated == replace(original, schema_version=2,
                                  payload=SuppressionRecordedV2(original.payload.version_ref, 20))
    assert translate(translated) == translated
    assert decode(encode(translated, translated.stream), translated.stream) == translated
    assert original.schema_version == 1
    with pytest.raises(ValueError):
        translate(replace(original, schema_version=2))
    with pytest.raises(ValueError):
        translate(replace(original, schema_version=3))


def test_replay_has_no_command_or_effect_surface_or_authority_writes(fixture, monkeypatch):
    fixture.publish(fixture.first, 20)
    from jarvos.application import lifecycle, owner_privacy
    from jarvos.governance.service import GovernanceService
    from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore

    calls = []

    def forbidden(*args, **kwargs):
        calls.append(args)
        pytest.fail("operational path invoked during projection")

    monkeypatch.setattr(lifecycle, "submit_owner_transition", forbidden)
    monkeypatch.setattr(owner_privacy, "delete_session", forbidden)
    monkeypatch.setattr(GovernanceService, "authorize", forbidden)
    monkeypatch.setattr(LocalEnforcementStore, "start", forbidden)
    monkeypatch.setattr(SyntheticEventStore, "producer", forbidden)
    driver = fixture.driver()
    assert {name for name in vars(type(driver)) if not name.startswith("_")} == {"start", "step", "read_page"}
    tables = ("source_mutations", "outbox", "requests", "audit_intents")
    snapshot = [sql(fixture.path, f"SELECT * FROM {table}") for table in tables]
    fixture.build(driver)
    assert driver.read_page().count == 1
    assert [sql(fixture.path, f"SELECT * FROM {table}") for table in tables] == snapshot
    assert calls == []
