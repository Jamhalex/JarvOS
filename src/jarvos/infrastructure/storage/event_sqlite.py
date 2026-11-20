"""Isolated synthetic event persistence. This module has no runtime registration."""

import hashlib
import hmac
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from enum import Enum
from pathlib import Path
from uuid import UUID, uuid4

from jarvos.application.events.contracts import EventEnvelope, Fact, Namespace, Stream, require_id
from jarvos.application.events.ports import Checkpoint, CommittedDelivery, Disposition, Subscription
from jarvos.application.events.synthetic_codec import decode, encode

from .crypto import decrypt_bytes, encrypt_bytes, is_crypto_available

_VERSION = 1
_KEY_GENERATION = 1
_MAX_ATTEMPTS = 3
_SCHEMA = (
    "CREATE TABLE metadata (dataset TEXT NOT NULL, verifier BLOB NOT NULL)",
    "CREATE TABLE streams (id BLOB PRIMARY KEY NOT NULL, tail BLOB NOT NULL)",
    "CREATE TABLE source_mutations (event BLOB PRIMARY KEY NOT NULL, source BLOB NOT NULL UNIQUE,"
    " payload BLOB NOT NULL)",
    "CREATE TABLE audit_intents (event BLOB PRIMARY KEY NOT NULL REFERENCES source_mutations(event),"
    " payload BLOB NOT NULL)",
    "CREATE TABLE outbox (stream BLOB NOT NULL REFERENCES streams(id), sequence INTEGER NOT NULL CHECK(sequence > 0),"
    " event BLOB NOT NULL UNIQUE REFERENCES audit_intents(event), payload BLOB NOT NULL,"
    " PRIMARY KEY(stream, sequence))",
    "CREATE TABLE requests (id BLOB PRIMARY KEY NOT NULL, event BLOB NOT NULL REFERENCES outbox(event),"
    " payload BLOB NOT NULL)",
    "CREATE TABLE progress (subscription BLOB PRIMARY KEY NOT NULL, payload BLOB NOT NULL)",
    "CREATE TABLE delivery_failures (subscription BLOB PRIMARY KEY NOT NULL, payload BLOB NOT NULL)",
)


class IdentityConflict(ValueError):
    """A conflicting request, event or source identity."""


class EventUnavailable(RuntimeError):
    """Delivery has no verified position or readable protected state."""


class DeliveryStatus(str, Enum):
    IDLE = "idle"
    APPLIED = "applied"
    RETRY = "retry"
    QUARANTINED = "quarantined"


class _StreamFault(EventUnavailable):
    """Internal fixed reason code. Carries no identifiers or payload."""

    def __init__(self, code):
        super().__init__("synthetic stream unavailable")
        self.code = code


def _wire(value):
    return json.dumps(value, separators=(",", ":")).encode("ascii")


def _partition_parts(partition):
    return (
        partition.installation.hex, partition.namespace.value,
        partition.context_ref.hex if partition.context_ref is not None else None,
    )


def _stream_parts(stream):
    return (*_partition_parts(stream.partition), stream.producer.value, stream.stream_ref.hex)


class SyntheticEventStore:
    """Composition configures exact producer streams and subscriptions."""

    def __init__(self, path: Path, key: bytes, *, streams, subscriptions=()):
        self._path = Path(path).resolve()
        if type(key) is not bytes or len(key) != 32 or not is_crypto_available():
            raise EventUnavailable("synthetic event key unavailable")
        self._key = _derive_key(key, b"encryption")
        self._index_key = _derive_key(key, b"index")
        self._streams = frozenset(streams)
        self._subscriptions = frozenset(subscriptions)
        if any(type(s) is not Stream or s.partition.namespace is Namespace.HISTORICAL for s in self._streams):
            raise ValueError("invalid configured event stream")
        if any(type(s) is not Subscription or s.stream not in self._streams for s in self._subscriptions):
            raise ValueError("invalid configured event subscription")
        with _connection(self._path) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != _VERSION:
                raise EventUnavailable("unsupported event store version")
            rows = db.execute("SELECT dataset, verifier FROM metadata").fetchall()
            if len(rows) != 1:
                raise EventUnavailable("invalid event store metadata")
            self._dataset, self._verifier = rows[0]
            if self._open("metadata", (), self._verifier) != b"synthetic-event-store":
                raise EventUnavailable("event store key verification failed")

    @classmethod
    def create(cls, path: Path, key: bytes, *, streams, subscriptions=()):
        if type(key) is not bytes or len(key) != 32 or not is_crypto_available():
            raise EventUnavailable("synthetic event key unavailable")
        path = Path(path).resolve()
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        dataset = uuid4().hex
        with _connection(path) as db:
            for statement in _SCHEMA:
                db.execute(statement)
            verifier = _seal(_derive_key(key, b"encryption"), dataset, "metadata", (), b"synthetic-event-store")
            db.execute("INSERT INTO metadata VALUES (?, ?)", (dataset, verifier))
            db.execute(f"PRAGMA user_version = {_VERSION}")
        return cls(path, key, streams=streams, subscriptions=subscriptions)

    def producer(self, stream: Stream):
        return SyntheticProducer(self, stream)

    def consumer(self, subscription: Subscription):
        return SyntheticConsumer(self, subscription)

    @contextmanager
    def _connection(self):
        with _connection(self._path) as db:
            if (
                db.execute("PRAGMA user_version").fetchone()[0] != _VERSION
                or db.execute("SELECT dataset, verifier FROM metadata").fetchall()
                != [(self._dataset, self._verifier)]
            ):
                raise EventUnavailable("event store identity changed")
            yield db

    def _seal(self, table, binding, data):
        return _seal(self._key, self._dataset, table, binding, data)

    def _open(self, table, binding, ciphertext):
        prefix = _wire((_VERSION, _KEY_GENERATION, self._dataset, table, binding)) + b"\n"
        try:
            data = decrypt_bytes(self._key, ciphertext)
        except Exception:
            raise _StreamFault("integrity") from None
        if not data.startswith(prefix):
            raise _StreamFault("integrity")
        return data[len(prefix):]

    def _index(self, kind, *parts):
        return hmac.digest(self._index_key, _wire((self._dataset, kind, parts)), "sha256")

    def _stream_id(self, stream):
        return self._index("stream", *_stream_parts(stream))

    def _event_id(self, partition, event_id):
        return self._index("event", *_partition_parts(partition), event_id.hex)

    def _tail(self, db, stream):
        row = db.execute("SELECT tail FROM streams WHERE id=?", (stream,)).fetchone()
        if row is not None:
            return int(self._open("streams", (stream.hex(),), row[0]))
        if db.execute("SELECT 1 FROM outbox WHERE stream=? LIMIT 1", (stream,)).fetchone():
            raise _StreamFault("missing_position")
        return 0

    def _read_event(self, db, bound_stream, stream, sequence):
        row = db.execute(
            "SELECT o.event, o.payload, s.source, s.payload, a.payload FROM outbox o "
            "LEFT JOIN source_mutations s ON s.event=o.event LEFT JOIN audit_intents a ON a.event=o.event "
            "WHERE o.stream=? AND o.sequence=?", (stream, sequence),
        ).fetchone()
        if row is None:
            raise _StreamFault("missing_position")
        event_key, ciphertext, source_key, source, audit = row
        binding = (stream.hex(), sequence, event_key.hex())
        wire = self._open("outbox", binding, ciphertext)
        try:
            event = decode(wire, bound_stream)
        except ValueError:
            raise _StreamFault("integrity") from None
        if (
            event.sequence != sequence
            or event_key != self._event_id(bound_stream.partition, event.event_id)
            or source_key != self._source_id(event)
            or self._open("source_mutations", (*binding, source_key.hex()), source) != wire
            or self._open("audit_intents", binding, audit) != b"source_mutation_committed"
        ):
            raise _StreamFault("integrity")
        return event

    def _source_id(self, event):
        return self._index(
            "source", *_partition_parts(event.stream.partition), event.stream.producer.value,
            event.source_key.commit_ref.hex, event.source_key.ordinal,
        )


@contextmanager
def _connection(path):
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=2, isolation_level=None)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA synchronous = FULL")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def _seal(key, dataset, table, binding, data):
    prefix = _wire((_VERSION, _KEY_GENERATION, dataset, table, binding)) + b"\n"
    return encrypt_bytes(key, prefix + data)


def _derive_key(root, use):
    return hmac.digest(root, b"jarvos-synthetic-event-v1:" + use, "sha256")


class SyntheticProducer:
    def __init__(self, store, stream):
        if type(stream) is not Stream or stream not in store._streams:
            raise PermissionError("event producer unavailable")
        self._store = store
        self._stream = stream

    def publish(self, request_id: UUID, draft: EventEnvelope) -> EventEnvelope:
        """Commit a synthetic occurrence. Draft position 1 is a placeholder."""
        with self._store._connection() as db:
            return self._publish_in(db, request_id, draft)

    def _publish_in(self, db, request_id: UUID, draft: EventEnvelope) -> EventEnvelope:
        require_id(request_id)
        if type(draft) is not EventEnvelope or draft.sequence != 1:
            raise ValueError("expected synthetic event draft at position one")
        normalized = encode(draft, self._stream)
        store = self._store
        stream = store._stream_id(self._stream)
        request = store._index("request", stream.hex(), request_id.hex)
        fingerprint = hashlib.sha256(normalized).digest()
        event_key = store._event_id(self._stream.partition, draft.event_id)
        source_key = store._source_id(draft)
        previous = db.execute(
            "SELECT r.event, r.payload, o.stream, o.sequence FROM requests r "
            "LEFT JOIN outbox o ON o.event=r.event WHERE r.id=?", (request,),
        ).fetchone()
        if previous is not None:
            return self._retry(db, stream, request, event_key, fingerprint, previous)
        if db.execute(
            "SELECT 1 FROM source_mutations WHERE event=? OR source=?", (event_key, source_key),
        ).fetchone():
            raise IdentityConflict("event or source identity already committed")
        sequence = store._tail(db, stream) + 1
        event = replace(draft, sequence=sequence)
        wire = encode(event, self._stream)
        binding = (stream.hex(), sequence, event_key.hex())
        db.execute(
            "INSERT INTO streams VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET tail=excluded.tail",
            (stream, store._seal("streams", (stream.hex(),), str(sequence).encode("ascii"))),
        )
        db.execute("INSERT INTO source_mutations VALUES (?, ?, ?)", (
            event_key, source_key, store._seal("source_mutations", (*binding, source_key.hex()), wire),
        ))
        db.execute("INSERT INTO audit_intents VALUES (?, ?)", (
            event_key, store._seal("audit_intents", binding, b"source_mutation_committed"),
        ))
        db.execute("INSERT INTO outbox VALUES (?, ?, ?, ?)", (
            stream, sequence, event_key, store._seal("outbox", binding, wire),
        ))
        db.execute("INSERT INTO requests VALUES (?, ?, ?)", (
            request, event_key, store._seal("requests", (request.hex(), event_key.hex()), fingerprint),
        ))
        return event

    def _retry(self, db, stream, request, event_key, fingerprint, previous):
        old_event, payload, old_stream, position = previous
        original = self._store._open("requests", (request.hex(), old_event.hex()), payload)
        if old_event != event_key or not hmac.compare_digest(original, fingerprint):
            raise IdentityConflict("request identity already committed with different content")
        if old_stream != stream or position is None:
            raise EventUnavailable("request result unavailable")
        event = self._store._read_event(db, self._stream, stream, position)
        normalized = encode(replace(event, sequence=1), self._stream)
        if not hmac.compare_digest(hashlib.sha256(normalized).digest(), fingerprint):
            raise EventUnavailable("request result integrity failure")
        return event


class SyntheticConsumer:
    """Counts admitted occurrences in one exact subscription."""

    def __init__(self, store, subscription):
        if type(subscription) is not Subscription or subscription not in store._subscriptions:
            raise PermissionError("event subscription unavailable")
        self._store = store
        self._subscription = subscription
        self._stream = store._stream_id(subscription.stream)
        self._id = store._index(
            "subscription", self._stream.hex(), subscription.consumer_ref.hex,
            subscription.purpose_ref.hex, subscription.projection_version,
        )
        self._binding = (self._id.hex(),)

    def _require_subscription(self, subscription):
        if type(subscription) is not Subscription or subscription != self._subscription:
            raise PermissionError("event subscription unavailable")

    def _read_event(self, db, position):
        return self._store._read_event(db, self._subscription.stream, self._stream, position)

    def _state(self, db):
        row = db.execute("SELECT payload FROM progress WHERE subscription=?", (self._id,)).fetchone()
        if row is None:
            return None, 0
        position, identifier, count = json.loads(self._store._open("progress", self._binding, row[0]))
        event = self._read_event(db, position)
        if identifier != event.event_id.hex or count != position:
            raise _StreamFault("integrity")
        return self._checkpoint(event), count

    def _failure(self, db):
        row = db.execute("SELECT payload FROM delivery_failures WHERE subscription=?", (self._id,)).fetchone()
        return json.loads(self._store._open("delivery_failures", self._binding, row[0])) if row else None

    def _checkpoint(self, event):
        return Checkpoint(self._subscription, event.sequence, event.event_id, Disposition.APPLIED)

    def _record_failure(self, db, failure, reason):
        attempts = failure[0] + 1 if failure else 1
        db.execute(
            "INSERT INTO delivery_failures VALUES (?, ?) ON CONFLICT(subscription) DO UPDATE SET payload=excluded.payload",
            (self._id, self._store._seal("delivery_failures", self._binding, _wire((attempts, reason)))),
        )
        return DeliveryStatus.QUARANTINED if attempts >= _MAX_ATTEMPTS else DeliveryStatus.RETRY

    def _require_available(self, db):
        if self._failure(db):
            raise EventUnavailable("synthetic projection withheld")

    def read_checkpoint(self, subscription: Subscription):
        self._require_subscription(subscription)
        with self._store._connection() as db:
            self._require_available(db)
            checkpoint, _ = self._state(db)
            return checkpoint

    def read_committed(self, subscription: Subscription, *, after: int, through: int, limit: int):
        self._require_subscription(subscription)
        if (
            any(type(value) is not int for value in (after, through, limit))
            or not 0 <= after <= through or not 1 <= limit <= 128
        ):
            raise ValueError("invalid delivery window")
        with self._store._connection() as db:
            self._require_available(db)
            checkpoint, _ = self._state(db)
            if after != (checkpoint.sequence if checkpoint else 0):
                raise EventUnavailable("delivery must start at the current checkpoint")
            end = min(through, self._store._tail(db, self._stream), after + limit)
            return tuple(self._delivery(db, position) for position in range(after + 1, end + 1))

    def _delivery(self, db, position):
        event = self._read_event(db, position)
        return CommittedDelivery(self._checkpoint(event), event)

    def _save_projection(self, db, checkpoint, state):
        value = _wire((checkpoint.sequence, checkpoint.event_id.hex, state))
        db.execute(
            "INSERT INTO progress VALUES (?, ?) ON CONFLICT(subscription) DO UPDATE SET payload=excluded.payload",
            (self._id, self._store._seal("progress", self._binding, value)),
        )
        db.execute("DELETE FROM delivery_failures WHERE subscription=?", (self._id,))

    def commit_projection(self, expected, checkpoint: Checkpoint, state: int) -> None:
        if type(checkpoint) is not Checkpoint:
            raise ValueError("expected checkpoint")
        self._require_subscription(checkpoint.subscription)
        if type(state) is not int or state != checkpoint.sequence:
            raise ValueError("invalid synthetic projection count")
        with self._store._connection() as db:
            self._require_available(db)
            current, count = self._state(db)
            if current == checkpoint:
                return
            if (
                current != expected or checkpoint.sequence != count + 1
                or checkpoint.sequence > self._store._tail(db, self._stream)
            ):
                raise EventUnavailable("projection checkpoint changed")
            if checkpoint != self._delivery(db, checkpoint.sequence).checkpoint:
                raise EventUnavailable("delivery identity changed")
            self._save_projection(db, checkpoint, state)

    def deliver_next(self) -> DeliveryStatus:
        """Attempt one position. The caller controls scheduling."""
        with self._store._connection() as db:
            failure = self._failure(db)
            if failure and failure[0] >= _MAX_ATTEMPTS:
                return DeliveryStatus.QUARANTINED
            try:
                _, count = self._state(db)
                tail = self._store._tail(db, self._stream)
                if count == tail and not failure:
                    return DeliveryStatus.IDLE
                if count >= tail:
                    raise _StreamFault("missing_position")
                delivery = self._delivery(db, count + 1)
            except _StreamFault as exc:
                return self._record_failure(db, failure, exc.code)
            self._save_projection(db, delivery.checkpoint, _count_occurrence(count, delivery.event.payload))
            return DeliveryStatus.APPLIED

    def projection(self) -> int:
        with self._store._connection() as db:
            self._require_available(db)
            return self._state(db)[1]


def _count_occurrence(count: int, fact: Fact) -> int:
    """Count one validated occurrence. Its content cannot trigger behavior."""
    return count + 1
