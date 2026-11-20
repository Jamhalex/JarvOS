"""Opt-in synthetic bridge from canonical lifecycle audit to one local history."""

import hmac
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from sqlite3 import Connection, Row
from typing import Tuple
from uuid import UUID

from jarvos.application.events.contracts import EventEnvelope, EventType, Namespace, Producer, ScopedReference, SourceKey
from jarvos.application.lifecycle_history_read import HistoryPage, TransitionView
from jarvos.application.events.replay import ReplayLimits, ReplayPolicyView, ReplayScope
from jarvos.application.owner_privacy import lifecycle_state
from jarvos.domain.events.facts import LifecycleState, TransitionApplied
from jarvos.governance.enforcement import LIFECYCLE_POLICY_REVISION, OPERATIONAL, require_rule, require_transition
from jarvos.governance.kernel.state_machine import TRANSITIONS

from . import lifecycle
from .enforcement import LocalEnforcementStore, _binding, _digest
from .event_replay import SyntheticReplay
from .event_sqlite import EventUnavailable, SyntheticEventStore, _wire

_PURPOSE = "synthetic.lifecycle.history"
_MAX_TRANSITIONS = 1024
_RULES = {row["event"]: (row["source"], row["destination"]) for row in TRANSITIONS}


def _withheld():
    return EventUnavailable("synthetic lifecycle history withheld")


def _ref(key, stream, kind, *values):
    data = _wire((_PURPOSE, stream.partition.installation.hex, stream.stream_ref.hex, kind, values))
    return UUID(bytes=hmac.digest(key, data, "sha256")[:16])


def _transition_rows(db, principal, key, canonical, snapshot, revision, state):
    rows = db.execute(
        "SELECT d.*, a.kind AS authorized_kind, a.actor AS authorized_actor, a.reference AS authorized_ref,"
        " c.kind AS committed_kind, c.actor AS committed_actor, c.reference AS committed_ref, c.created AS committed_at"
        " FROM lifecycle_dispositions d LEFT JOIN journal a ON a.id=d.authorization_id"
        " LEFT JOIN journal c ON c.id=d.disposition_id WHERE d.outcome='committed'"
        " ORDER BY d.resulting_revision LIMIT ?", (_MAX_TRANSITIONS + 1,),
    ).fetchall()
    if revision != len(rows) or revision > _MAX_TRANSITIONS:
        raise _withheld()
    dedup = snapshot.get("event_dedup_index", {})
    if type(dedup) is not dict or len(dedup) != revision:
        raise _withheld()
    observations = {}
    for event_id, entry in dedup.items():
        if (
            type(entry) is not dict or entry.get("status") != "processed"
            or not entry.get("verified_binding") or type(entry["verified_binding"]) is not str
        ):
            raise _withheld()
        _, event_ref = canonical._lifecycle_refs(key, principal, event_id, "", "")
        observations[event_ref] = (entry.get("event_type"), entry.get("previous_state"), entry.get("next_state"))
    expected_source = "INIT"
    history = []
    for position, row in enumerate(rows, 1):
        command, source, destination = row["command"], row["source"], row["destination"]
        if (
            row["actor"] != principal or row["reason"] != "COMMITTED"
            or row["policy_revision"] != LIFECYCLE_POLICY_REVISION
            or row["source_revision"] != position - 1 or row["resulting_revision"] != position
            or source != expected_source
            or (command, source, destination) != observations.pop(row["event_ref"], None)
            or (row["authorized_kind"], row["committed_kind"]) != ("lifecycle.authorize", "lifecycle.committed")
            or row["authorized_actor"] != principal or row["committed_actor"] != principal
            or row["authorized_ref"] != row["event_ref"] or row["committed_ref"] != row["event_ref"]
        ):
            raise _withheld()
        require_transition(command, source, destination, "owner")
        declared_source, declared_destination = _RULES[command]
        if declared_destination == "*":
            declared_destination = history[-1] if history else None
        if declared_source not in ("*", source) or declared_destination != destination:
            raise _withheld()
        history.append(source)
        expected_source = destination
    if expected_source != state or snapshot.get("state_history", []) != history:
        raise _withheld()
    return rows


@dataclass(frozen=True)
class _SourceView:
    db: Connection
    actor: Row
    key: bytes
    state: str
    events: Tuple[EventEnvelope, ...]


class _CanonicalSource:
    def __init__(self, canonical, events, scope):
        if type(scope) is not ReplayScope or len(scope.subscriptions) != 1:
            raise ValueError("expected one canonical lifecycle subscription")
        stream = scope.subscriptions[0].stream
        if (
            stream.producer is not Producer.LIFECYCLE or stream.partition.namespace is not Namespace.SYSTEM
            or type(events) is not SyntheticEventStore or events._streams != {stream}
            or events._subscriptions != {scope.subscriptions[0]}
            or not isinstance(canonical, LocalEnforcementStore) or not canonical.enrolled_only
            or canonical.directory.resolve() != lifecycle.enforcement_directory().resolve()
        ):
            raise ValueError("invalid synthetic lifecycle composition")
        self.canonical = canonical
        self.events = events
        self.scope = scope
        self.stream = stream
        self.stream_id = events._stream_id(stream)

    @contextmanager
    def guard(self, token):
        with lifecycle.writer_lock():
            snapshot = lifecycle.load_snapshot()
            if lifecycle._CANONICAL_INTENT in snapshot:
                raise _withheld()
            revision = lifecycle.snapshot_revision(snapshot)
            state = lifecycle_state()
            with self.canonical.transaction() as db:
                actor = self.canonical._session(db, token)
                if actor["channel"] != "native":
                    raise _withheld()
                require_rule("audit", "read", state, actor["role"])
                key_row = db.execute("SELECT value FROM installation_key WHERE id=1").fetchone()
                if key_row is None or type(key_row["value"]) is not bytes or len(key_row["value"]) != 32:
                    raise _withheld()
                key = key_row["value"]
                rows = _transition_rows(db, _digest(actor["principal"]), key, self.canonical, snapshot, revision, state)
                yield _SourceView(db, actor, key, state, tuple(self._event(key, row) for row in rows))

    def _event(self, key, row):
        stream = self.stream
        event_id = _ref(key, stream, "event", row["disposition_id"])
        source_key = SourceKey(_ref(key, stream, "source", row["attempt"], row["disposition_id"]), 0)
        fact = TransitionApplied(LifecycleState(row["source"]), LifecycleState(row["destination"]),
                                 row["resulting_revision"])
        return EventEnvelope(
            1, EventType.TRANSITION_APPLIED, 1, event_id, stream, fact.source_revision, source_key,
            datetime.fromtimestamp(row["committed_at"], timezone.utc), None, None, None,
            ScopedReference(stream.partition, _ref(key, stream, "visibility")),
            ScopedReference(stream.partition, _ref(key, stream, "retention")), fact,
        )

    def verify_outbox(self, db, expected, *, complete):
        tail = self.events._tail(db, self.stream_id)
        count = db.execute("SELECT COUNT(*) FROM outbox WHERE stream=?", (self.stream_id,)).fetchone()[0]
        if tail > len(expected) or count != tail or (complete and tail != len(expected)):
            raise _withheld()
        for index in range(tail):
            event = self.events._read_event(db, self.stream, self.stream_id, index + 1)
            if event != expected[index]:
                raise _withheld()
        return tail


class SyntheticLifecyclePublisher:
    """Reconcile committed lifecycle facts without invoking a source workflow."""

    def __init__(self, canonical, events, scope):
        self._source = _CanonicalSource(canonical, events, scope)

    def reconcile(self, token: str) -> None:
        source = self._source
        with source.guard(token) as authorized, source.events._connection() as db:
            tail = source.verify_outbox(db, authorized.events, complete=False)
            producer = source.events.producer(source.stream)
            for event in authorized.events[tail:]:
                result = producer._publish_in(db, event.event_id, replace(event, sequence=1))
                if result != event:
                    raise _withheld()


@dataclass(frozen=True)
class _PinnedPolicy:
    view: ReplayPolicyView

    @contextmanager
    def guard(self, scope):
        if scope != self.view.scope:
            raise _withheld()
        yield self.view


class _VerifiedReplay(SyntheticReplay):
    def __init__(self, source, policy, witness, expected):
        self._source = source
        self._expected = expected
        super().__init__(source.events, source.scope, policy, witness)

    @contextmanager
    def _transaction(self):
        with super()._transaction() as (db, view, state):
            self._source.verify_outbox(db, self._expected, complete=True)
            yield db, view, state


class SyntheticLifecycleHistory:
    """An operational-phase, receipt-bound subset of the canonical owner audit."""

    def __init__(self, canonical, events, scope, witness):
        self._source = _CanonicalSource(canonical, events, scope)
        self._witness = witness
        stream = self._source.stream
        sub = scope.subscriptions[0]
        self._receipt_resource = "/".join((
            _PURPOSE, stream.partition.installation.hex, stream.stream_ref.hex,
            sub.consumer_ref.hex, sub.purpose_ref.hex, str(sub.projection_version),
        ))

    @property
    def receipt_resource(self):
        return self._receipt_resource

    def _receipt(self, view, token, receipt):
        source = self._source
        actor = source.canonical._session(view.db, token)
        binding = _binding(view.key, "audit", "read", self.receipt_resource, _PURPOSE, ["audit.read"])
        return source.canonical._receipt(view.db, actor, receipt, binding)

    @contextmanager
    def _guard(self, token, receipt):
        source = self._source
        with source.guard(token) as view:
            if view.state != OPERATIONAL:
                raise _withheld()
            evidence = self._receipt(view, token, receipt)
            now = datetime.fromtimestamp(source.canonical.clock(), timezone.utc)
            expires = datetime.fromtimestamp(evidence["expires"], timezone.utc)
            if now >= expires:
                raise _withheld()
            frontier = _ref(
                view.key, source.stream, "frontier", self.receipt_resource,
                receipt, view.actor["verifier"], evidence["expires"], LIFECYCLE_POLICY_REVISION,
                tuple(event.event_id.hex for event in view.events),
            )
            visibility = frozenset(event.visibility_ref for event in view.events)
            retention = {event.retention_ref: expires for event in view.events}
            policy = _PinnedPolicy(ReplayPolicyView(
                source.scope, LifecycleState.OPERATIONAL, True, frontier, now, retention, visibility, frozenset(),
            ))
            yield view, _VerifiedReplay(source, policy, self._witness, view.events)
            self._receipt(view, token, receipt)

    def start(self, token: str, receipt: str, limits: ReplayLimits) -> UUID:
        with self._guard(token, receipt) as (_, replay):
            return replay.start(limits)

    def step(self, token: str, receipt: str, generation: UUID):
        with self._guard(token, receipt) as (_, replay):
            return replay.step(generation)

    def read_page(self, token: str, receipt: str, *, offset: int = 0, limit: int = 20) -> HistoryPage:
        with self._guard(token, receipt) as (authorized, replay):
            page = replay.read_page(offset=offset, limit=limit)
            facts = {event.event_id: event.payload for event in authorized.events}
            result = HistoryPage(page.count, tuple(
                TransitionView(facts[item.event_id].previous, facts[item.event_id].current) for item in page.entries
            ), page.has_more)
            self._source.canonical._append(
                authorized.db, authorized.actor["principal"], "audit.read", "",
            )
        return result
