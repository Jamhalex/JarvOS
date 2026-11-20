from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
import sqlite3
from threading import Barrier
from uuid import UUID

import pytest

from jarvos.application.events.contracts import (
    EventEnvelope, EventType, Namespace, Partition, Producer, ScopedReference, SourceKey, Stream,
)
from jarvos.application.events.ports import Subscription
from jarvos.domain.events.facts import SuppressionRecorded
from jarvos.infrastructure.storage.event_sqlite import (
    DeliveryStatus, EventUnavailable, IdentityConflict, SyntheticConsumer, SyntheticEventStore, SyntheticProducer,
)


KEY = b"e" * 32


def uid(value):
    return UUID(int=value)


def binding(context, consumer=30):
    stream = Stream(Partition(uid(1), Namespace.CONTEXT, uid(context)), Producer.PRIVACY, uid(2))
    return Subscription(uid(consumer), 1, uid(3), stream)


def draft(stream, index=10):
    return EventEnvelope(
        1, EventType.SUPPRESSION_RECORDED, 1, uid(index), stream, 1, SourceKey(uid(index + 100), 0),
        datetime(2030, 1, 1, tzinfo=timezone.utc), None, None, None,
        ScopedReference(stream.partition, uid(5)), ScopedReference(stream.partition, uid(6)),
        SuppressionRecorded(uid(index + 200), index),
    )


@pytest.fixture
def runtime(tmp_path):
    first, second, other = binding(8), binding(8, 31), binding(9)
    settings = {"streams": (first.stream, other.stream), "subscriptions": (first, second, other)}
    path = tmp_path / "synthetic-events.db"
    store = SyntheticEventStore.create(path, KEY, **settings)
    return path, settings, store, first, second, other


def sql(path, statement, values=()):
    with sqlite3.connect(path) as db:
        return db.execute(statement, values).fetchall()


def concurrent(count, action):
    barrier = Barrier(count)

    def run(index):
        barrier.wait(timeout=5)
        return action(index)

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(run, range(count)))


@pytest.mark.parametrize("table", ["audit_intents", "requests"])
def test_interrupted_publication_rolls_back_all_rows_and_sequence(runtime, table):
    path, _, store, first, *_ = runtime
    producer = store.producer(first.stream)
    sql(path, f"CREATE TRIGGER interrupt BEFORE INSERT ON {table} "
              "BEGIN SELECT RAISE(ABORT, 'synthetic interruption'); END")
    with pytest.raises(sqlite3.IntegrityError, match="synthetic interruption"):
        producer.publish(uid(1000), draft(first.stream))
    for name in ("streams", "source_mutations", "audit_intents", "outbox", "requests"):
        assert sql(path, f"SELECT COUNT(*) FROM {name}") == [(0,)]
    assert store.consumer(first).deliver_next() is DeliveryStatus.IDLE
    sql(path, "DROP TRIGGER interrupt")
    assert producer.publish(uid(1000), draft(first.stream)).sequence == 1


def test_concurrent_producers_allocate_a_contiguous_stream(runtime):
    path, _, store, first, *_ = runtime
    producer = store.producer(first.stream)
    events = concurrent(6, lambda i: producer.publish(uid(1000 + i), draft(first.stream, 10 + i)))
    assert sorted(event.sequence for event in events) == list(range(1, 7))
    assert sql(path, "SELECT sequence FROM outbox ORDER BY sequence") == [(i,) for i in range(1, 7)]
    assert sql(path, "SELECT COUNT(*) FROM audit_intents") == [(6,)]


def test_concurrent_duplicate_requests_recover_the_same_result(runtime):
    path, settings, store, first, *_ = runtime
    publication = draft(first.stream)
    events = concurrent(4, lambda _: store.producer(first.stream).publish(uid(1000), publication))
    assert all(event == events[0] for event in events)
    reopened = SyntheticEventStore(path, KEY, **settings)
    assert reopened.producer(first.stream).publish(uid(1000), publication) == events[0]
    assert sql(path, "SELECT COUNT(*) FROM source_mutations") == [(1,)]


def test_durable_conflicts_refuse_without_spending_sequence(runtime):
    path, settings, store, first, *_ = runtime
    event = draft(first.stream)
    store.producer(first.stream).publish(uid(1000), event)
    producer = SyntheticEventStore(path, KEY, **settings).producer(first.stream)
    for request, conflicting in (
        (uid(1000), replace(event, payload=SuppressionRecorded(uid(500), 3))),
        (uid(1001), replace(event, source_key=SourceKey(uid(400), 1))),
        (uid(1002), replace(event, event_id=uid(400))),
    ):
        with pytest.raises(IdentityConflict):
            producer.publish(request, conflicting)
    assert producer.publish(uid(1003), draft(first.stream, 11)).sequence == 2


def test_concurrent_consumers_and_independent_checkpoints(runtime):
    _, _, store, first, second, _ = runtime
    producer = store.producer(first.stream)
    for index in range(10, 13):
        producer.publish(uid(1000 + index), draft(first.stream, index))
    statuses = concurrent(6, lambda _: store.consumer(first).deliver_next())
    assert statuses.count(DeliveryStatus.APPLIED) == 3
    assert statuses.count(DeliveryStatus.IDLE) == 3
    assert store.consumer(first).projection() == 3
    assert store.consumer(second).projection() == 0
    assert store.consumer(second).deliver_next() is DeliveryStatus.APPLIED
    assert store.consumer(second).projection() == 1


def test_projection_and_checkpoint_roll_back_and_recover_after_reopen(runtime, monkeypatch):
    path, settings, store, first, *_ = runtime
    event = store.producer(first.stream).publish(uid(1000), draft(first.stream))
    consumer = store.consumer(first)
    save = consumer._save_projection

    def interrupt(db, checkpoint, state):
        save(db, checkpoint, state)
        raise RuntimeError("synthetic process interruption")

    monkeypatch.setattr(consumer, "_save_projection", interrupt)
    with pytest.raises(RuntimeError, match="synthetic process interruption"):
        consumer.deliver_next()
    consumer = SyntheticEventStore(path, KEY, **settings).consumer(first)
    assert consumer.read_checkpoint(first) is None
    assert consumer.projection() == 0
    assert consumer.deliver_next() is DeliveryStatus.APPLIED
    consumer = SyntheticEventStore(path, KEY, **settings).consumer(first)
    assert consumer.read_checkpoint(first).event_id == event.event_id
    assert consumer.deliver_next() is DeliveryStatus.IDLE
    assert consumer.projection() == 1


def test_duplicate_delivery_is_idempotent_and_checkpoint_skips_refuse(runtime):
    _, _, store, first, _, _ = runtime
    producer = store.producer(first.stream)
    producer.publish(uid(1000), draft(first.stream))
    producer.publish(uid(1001), draft(first.stream, 11))
    consumer = store.consumer(first)
    one, two = consumer.read_committed(first, after=0, through=2, limit=2)
    with pytest.raises(EventUnavailable):
        consumer.commit_projection(None, two.checkpoint, 2)
    with pytest.raises(EventUnavailable):
        consumer.commit_projection(None, replace(one.checkpoint, event_id=uid(900)), 1)
    consumer.commit_projection(None, one.checkpoint, 1)
    consumer.commit_projection(None, one.checkpoint, 1)
    assert consumer.projection() == 1
    assert consumer.deliver_next() is DeliveryStatus.APPLIED
    with pytest.raises(EventUnavailable):
        consumer.commit_projection(None, one.checkpoint, 1)
    assert consumer.projection() == 2


def test_missing_position_retries_across_restart_then_quarantines_only_affected_stream(runtime):
    path, settings, store, first, _, other = runtime
    for index in range(10, 13):
        store.producer(first.stream).publish(uid(1000 + index), draft(first.stream, index))
    store.producer(other.stream).publish(uid(1000), draft(other.stream))
    sql(path, "DELETE FROM outbox WHERE sequence=2")
    consumer = store.consumer(first)
    assert consumer.deliver_next() is DeliveryStatus.APPLIED
    assert consumer.deliver_next() is DeliveryStatus.RETRY
    with pytest.raises(EventUnavailable):
        consumer.projection()
    consumer = SyntheticEventStore(path, KEY, **settings).consumer(first)
    assert consumer.deliver_next() is DeliveryStatus.RETRY
    assert consumer.deliver_next() is DeliveryStatus.QUARANTINED
    assert consumer.deliver_next() is DeliveryStatus.QUARANTINED
    assert store.consumer(other).deliver_next() is DeliveryStatus.APPLIED
    assert len(sql(path, "SELECT payload FROM delivery_failures")) == 1


@pytest.mark.parametrize("fault", ["tamper", "substitute", "audit"])
def test_encrypted_event_and_required_intent_are_authenticated(runtime, fault):
    path, settings, store, first, *_ = runtime
    producer = store.producer(first.stream)
    producer.publish(uid(1000), draft(first.stream))
    producer.publish(uid(1001), draft(first.stream, 11))
    sealed = sql(path, "SELECT payload FROM outbox WHERE sequence=1")[0][0]
    assert b"suppression_recorded" not in sealed
    assert draft(first.stream).payload.version_ref.hex.encode() not in path.read_bytes()
    with pytest.raises(EventUnavailable):
        SyntheticEventStore(path, b"x" * 32, **settings)
    if fault == "tamper":
        sql(path, "UPDATE outbox SET payload=? WHERE sequence=1", (sealed[:-1] + bytes([sealed[-1] ^ 1]),))
    elif fault == "substitute":
        sql(path, "UPDATE outbox SET payload=? WHERE sequence=1",
            (sql(path, "SELECT payload FROM outbox WHERE sequence=2")[0][0],))
    else:
        sql(path, "DELETE FROM audit_intents WHERE event=(SELECT event FROM outbox WHERE sequence=1)")
    consumer = store.consumer(first)
    with pytest.raises(EventUnavailable):
        consumer.read_committed(first, after=0, through=2, limit=2)
    assert consumer.deliver_next() is DeliveryStatus.RETRY
    assert sql(path, "SELECT COUNT(*) FROM progress") == [(0,)]


def test_scope_and_producer_binding_do_not_allow_cross_context_access(runtime):
    _, _, store, first, _, other = runtime
    unlisted = binding(77)
    with pytest.raises(PermissionError):
        SyntheticProducer(store, unlisted.stream)
    with pytest.raises(PermissionError):
        SyntheticConsumer(store, unlisted)
    with pytest.raises(PermissionError):
        store.producer(replace(first.stream, producer=Producer.LIFECYCLE))
    with pytest.raises(ValueError):
        store.producer(first.stream).publish(uid(1000), draft(other.stream))
    event = store.producer(first.stream).publish(uid(1000), draft(first.stream))
    isolated = store.producer(other.stream).publish(uid(1000), draft(other.stream))
    assert event.sequence == isolated.sequence == 1
    consumer = store.consumer(first)
    with pytest.raises(PermissionError):
        consumer.read_committed(other, after=0, through=1, limit=1)
    with pytest.raises(PermissionError):
        consumer.read_checkpoint(other)
    assert consumer.read_committed(first, after=0, through=1, limit=1)[0].event == event
    assert not hasattr(consumer, "publish")


def test_schema_version_and_explicit_create_refuse_replacement(runtime):
    path, settings, store, first, *_ = runtime
    assert sql(path, "PRAGMA user_version") == [(1,)]
    with pytest.raises(FileExistsError):
        SyntheticEventStore.create(path, KEY, **settings)
    sql(path, "PRAGMA user_version = 2")
    with pytest.raises(EventUnavailable, match="unsupported event store version"):
        SyntheticEventStore(path, KEY, **settings)
    with pytest.raises(EventUnavailable, match="event store identity changed"):
        store.consumer(first).deliver_next()
