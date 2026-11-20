"""Witnessed synthetic replay over the Stage 6C outbox."""

import hashlib
import json
from contextlib import ExitStack, contextmanager
from datetime import datetime
from enum import Enum
from heapq import heappop, heappush
from sqlite3 import Error as SQLiteError
from time import monotonic
from typing import ContextManager, Optional, Protocol
from uuid import UUID, uuid4

from jarvos.application.events.contracts import EventType, ScopedReference, require_id
from jarvos.application.events.replay import (
    TRANSLATION_VERSION, ProjectionPage, ReplayLimits, ReplayPolicy, ReplayPolicyView, ReplayScope,
    VisibleOccurrence, translate,
)
from jarvos.domain.events.facts import LifecycleState

from .event_sqlite import EventUnavailable, SyntheticEventStore, _wire

_VERSION = 1
_MAX_GENERATION_RECORDS = 1024
_TABLE = "synthetic_replay_v1"


class WitnessHead(Protocol):
    @property
    def current(self) -> Optional[bytes]: ...

    @property
    def pending(self) -> Optional[bytes]: ...

    def prepare(self, expected: Optional[bytes], candidate: bytes) -> None: ...

    def finalize(self, candidate: bytes) -> None: ...


class ReplayWitness(Protocol):
    def guard(self, profile: bytes) -> ContextManager[WitnessHead]:
        """Lock and verify a head held independently of the SQLite restore set."""


class ReplayStatus(str, Enum):
    PAUSED = "paused"
    PUBLISHED = "published"


def _withheld():
    return EventUnavailable("synthetic projection withheld")


class SyntheticReplay:
    """Bound projection driver. It exposes no publisher or raw replay results."""

    def __init__(
        self, store: SyntheticEventStore, scope: ReplayScope, policy: ReplayPolicy,
        witness: ReplayWitness, *, clock=monotonic,
    ):
        if type(scope) is not ReplayScope or any(sub not in store._subscriptions for sub in scope.subscriptions):
            raise PermissionError("synthetic projection unavailable")
        self._store = store
        self._scope = scope
        self._policy = policy
        self._witness = witness
        self._clock = clock
        self._streams = tuple((sub.stream, store._stream_id(sub.stream)) for sub in scope.subscriptions)
        first = scope.subscriptions[0]
        self._profile = store._index(
            "replay", tuple(key.hex() for _, key in self._streams), first.consumer_ref.hex,
            first.purpose_ref.hex, first.projection_version,
        )
        self._binding = (self._profile.hex(), _VERSION)
        with store._connection() as db:
            db.execute(
                f"CREATE TABLE IF NOT EXISTS {_TABLE} (profile BLOB PRIMARY KEY NOT NULL, payload BLOB NOT NULL)"
            )

    @contextmanager
    def _transaction(self):
        candidate = None
        with self._policy.guard(self._scope) as view, ExitStack() as guards:
            if (
                type(view) is not ReplayPolicyView or view.scope != self._scope
                or view.lifecycle is not LifecycleState.OPERATIONAL or not view.consent
            ):
                raise _withheld()
            with self._store._connection() as db:
                head = guards.enter_context(self._witness.guard(self._profile))
                state, current = self._load(db, head)
                if state["floor"] is not None:
                    self._check_source(db, state["floor"])
                previous = _wire(state)
                yield db, view, state
                payload = _wire(state)
                if payload != previous:
                    candidate = self._save(db, head, current, payload)
            if candidate is not None:
                head.finalize(candidate)
                if head.current != candidate or head.pending is not None:
                    raise _withheld()

    def _load(self, db, head):
        row = db.execute(f"SELECT payload FROM {_TABLE} WHERE profile=?", (self._profile,)).fetchone()
        if row is None:
            state = {"active": None, "candidate": None, "floor": None}
            current = None
        else:
            payload = self._store._open(_TABLE, self._binding, row[0])
            state, current = json.loads(payload), hashlib.sha256(payload).digest()
        if head.pending is not None:
            if current != head.pending:
                raise _withheld()
            head.finalize(current)
        if current != head.current or head.pending is not None:
            raise _withheld()
        return state, current

    def _save(self, db, head, current, payload):
        # Stage the transaction before preparing. Failure before preparation stays retryable.
        db.execute(
            f"INSERT INTO {_TABLE} VALUES (?, ?) ON CONFLICT(profile) DO UPDATE SET payload=excluded.payload",
            (self._profile, self._store._seal(_TABLE, self._binding, payload)),
        )
        candidate = hashlib.sha256(payload).digest()
        head.prepare(current, candidate)
        if head.pending != candidate or head.current != current:
            raise _withheld()
        return candidate

    def _anchor(self, db, stream, position):
        if position == 0:
            return None
        row = db.execute(
            "SELECT payload FROM outbox WHERE stream=? AND sequence=? AND length(payload)<=16384", (stream, position)
        ).fetchone()
        if row is None:
            raise _withheld()
        return hashlib.sha256(row[0]).hexdigest()

    def _check_source(self, db, marks, *, complete=False):
        for (_, stream), (position, anchor) in zip(self._streams, marks):
            if self._store._tail(db, stream) < position or self._anchor(db, stream, position) != anchor:
                raise _withheld()
            if complete:
                count = db.execute(
                    "SELECT COUNT(*) FROM outbox WHERE stream=? AND sequence BETWEEN 1 AND ?", (stream, position),
                ).fetchone()[0]
                if count != position:
                    raise _withheld()

    def start(self, limits: ReplayLimits) -> UUID:
        """Pin an ordered watermark vector and supersede any staged generation."""
        if type(limits) is not ReplayLimits:
            raise ValueError("expected replay limits")
        generation = uuid4()
        with self._transaction() as (db, view, state):
            marks = []
            for _, stream in self._streams:
                position = self._store._tail(db, stream)
                marks.append([position, self._anchor(db, stream, position)])
            if sum(position for position, _ in marks) > _MAX_GENERATION_RECORDS:
                raise _withheld()
            state["floor"] = marks
            state["candidate"] = {
                "id": generation.hex, "frontier": view.frontier.hex, "seen": view.now.isoformat(),
                "marks": marks, "offsets": [0] * len(marks), "rows": [],
                "limits": [limits.records, limits.bytes, limits.milliseconds],
                "translation": TRANSLATION_VERSION,
            }
        return generation

    def _measure(self, db, stream, position):
        row = db.execute(
            "SELECT length(o.payload) + length(s.payload) + length(a.payload) "
            "FROM outbox o JOIN source_mutations s ON s.event=o.event JOIN audit_intents a ON a.event=o.event "
            "WHERE o.stream=? AND o.sequence=?", (stream, position),
        ).fetchone()
        if row is None or row[0] is None:
            raise _withheld()
        return row[0]

    def _scan(self, db, view, run, deadline):
        records, remaining, _ = run["limits"]
        for index, (bound, stream) in enumerate(self._streams):
            stop = run["marks"][index][0]
            while run["offsets"][index] < stop:
                if records == 0 or self._clock() >= deadline:
                    return False
                position = run["offsets"][index] + 1
                size = self._measure(db, stream, position)
                if size > remaining:
                    return False
                event = self._store._read_event(db, bound, stream, position)
                row = _replay_row(event, view)
                if self._clock() >= deadline:
                    return False
                run["rows"].append(row)
                run["offsets"][index] = position
                records -= 1
                remaining -= size
        return True

    def step(self, generation: UUID) -> ReplayStatus:
        """Advance one bounded slice. This control status is internal to the test driver."""
        require_id(generation)
        started = self._clock()
        with self._transaction() as (db, view, state):
            run = state["candidate"]
            if run is None and state["active"] is not None and state["active"]["id"] == generation.hex:
                self._active_rows(db, view, state)
                return ReplayStatus.PUBLISHED
            if (
                run is None or run["id"] != generation.hex or run["frontier"] != view.frontier.hex
                or run["translation"] != TRANSLATION_VERSION or view.now < datetime.fromisoformat(run["seen"])
            ):
                raise _withheld()
            deadline = started + run["limits"][2] / 1000
            if self._scan(db, view, run, deadline):
                self._check_source(db, run["marks"], complete=True)
                rows, expires = _visible_rows(run["rows"], view.now)
                if self._clock() < deadline:
                    state["active"] = {
                        "id": run["id"], "frontier": run["frontier"], "marks": run["marks"],
                        "rows": rows, "expires": expires, "released": view.now.isoformat(),
                        "translation": TRANSLATION_VERSION,
                    }
                    state["candidate"] = None
                    return ReplayStatus.PUBLISHED
            run["seen"] = view.now.isoformat()
            return ReplayStatus.PAUSED

    def read_page(self, *, offset: int = 0, limit: int = 20) -> ProjectionPage:
        """Read only visible positions, under current policy and witness locks."""
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("invalid projection page window")
        try:
            with self._transaction() as (db, view, state):
                rows = self._active_rows(db, view, state)
                entries = tuple(
                    VisibleOccurrence(UUID(hex=identifier), EventType(kind))
                    for identifier, kind in rows[offset:offset + limit]
                )
                return ProjectionPage(len(rows), entries, offset + limit < len(rows))
        except (EventUnavailable, SQLiteError):
            raise _withheld() from None

    def _active_rows(self, db, view, state):
        active = state["active"]
        if (
            active is None or active["frontier"] != view.frontier.hex
            or active["translation"] != TRANSLATION_VERSION
            or view.now < datetime.fromisoformat(active["released"])
            or (active["expires"] is not None and view.now >= datetime.fromisoformat(active["expires"]))
        ):
            raise _withheld()
        self._check_source(db, active["marks"], complete=True)
        return active["rows"]


def _replay_row(event, view):
    ref = ScopedReference(event.stream.partition, event.event_id)
    dependency = event.causation_ref.identifier.hex if event.causation_ref else None
    if ref in view.suppressed or event.visibility_ref not in view.visible:
        return [event.event_id.hex, dependency, event.schema_version, None, None]
    deadline = view.retention.get(event.retention_ref)
    if deadline is None:
        raise _withheld()
    if view.now >= deadline:
        return [event.event_id.hex, dependency, event.schema_version, None, None]
    normalized = translate(event)
    return [event.event_id.hex, dependency, event.schema_version, normalized.event_type.value, deadline.isoformat()]


def _visible_rows(rows, now):
    """Resolve the causal graph and propagate withholding before producing a visible order."""
    positions = {row[0]: index for index, row in enumerate(rows)}
    if len(positions) != len(rows):
        raise _withheld()
    children = [[] for _ in rows]
    ready = []
    for index, (_, parent, *_) in enumerate(rows):
        if parent is None:
            heappush(ready, (index, True))
        elif parent in positions:
            children[positions[parent]].append(index)
        else:
            raise _withheld()
    visible = []
    expiry = None
    visited = 0
    while ready:
        index, parent_visible = heappop(ready)
        identifier, _, _, kind, deadline = rows[index]
        visited += 1
        admitted = parent_visible and kind is not None and now < datetime.fromisoformat(deadline)
        if admitted:
            visible.append([identifier, kind])
            expiry = deadline if expiry is None else min(deadline, expiry)
        for child in children[index]:
            heappush(ready, (child, admitted))
    if visited != len(rows):
        raise _withheld()
    return visible, expiry
