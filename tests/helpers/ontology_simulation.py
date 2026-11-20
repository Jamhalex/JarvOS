"""In-memory adapters for synthetic ontology tests only."""

from contextlib import contextmanager
from dataclasses import replace
from threading import RLock
from uuid import uuid4

from jarvos.application.ontology.ports import (
    Actor, CommitResult, CommittedEvent, Grant, Operation, Snapshot,
)
from jarvos.application.ontology.use_cases import Restricted


OWNER = Actor("synthetic-owner-session")
OTHER_SESSION = Actor("synthetic-other-session")
REPLAYER = Actor("synthetic-projection-worker")
PURPOSE = "synthetic-review"


class Simulation:
    def __init__(self, history, now):
        partition = history.context.partition
        self.snapshots = {partition: Snapshot(history, 0, 0, frozenset())}
        self.actors = {
            OWNER: ("synthetic-owner", partition),
            OTHER_SESSION: ("synthetic-other", partition),
            REPLAYER: ("synthetic-projection", partition),
        }
        self.resources = set()
        self.bases = {"synthetic-basis", "synthetic-optional"}
        self.revoked_bases = set()
        self.basis_expiries = {}
        self.scopes = {"synthetic-scope"}
        self.held = set()
        self.now = now
        self.policy_revision = 0
        self.lifecycle_revision = 0
        self.consent_revision = 0
        self.state = "OPERATIONAL"
        self.enabled = set(Operation)
        self.fail_audit = False
        self.calls = []
        self.audit = []
        self.requests = {}
        self.events = []
        self.cursors = {}
        self.checkpoints = {}
        self.after_snapshot = None
        self.lock = RLock()

    @contextmanager
    def transaction(self):
        with self.lock:
            yield

    def authorize(self, actor, access):
        self.calls.append("authorize")
        if actor not in self.actors or access.purpose != PURPOSE or access.operation not in self.enabled:
            raise Restricted()
        principal, partition = self.actors[actor]
        if partition != access.partition or not set(access.resources) <= self.resources:
            raise Restricted()
        if (actor == REPLAYER) != (access.operation == Operation.REPLAY):
            raise Restricted()
        if self.state != "OPERATIONAL" and not (self.state == "REVOKED" and access.operation == Operation.SUPPRESS):
            raise Restricted()
        if access.operation == Operation.SUPPRESS and any(ref in self.held for ref in access.resources):
            raise Restricted()
        active_bases = {
            basis for basis in self.bases - self.revoked_bases
            if basis not in self.basis_expiries or self.now < self.basis_expiries[basis]
        }
        return Grant(
            access, principal, self.policy_revision, self.lifecycle_revision, self.consent_revision,
            frozenset(ref for ref in self.resources if ref.partition == partition),
            frozenset(active_bases), frozenset(self.scopes),
        )

    def withdraw(self, basis):
        with self.lock:
            if basis not in self.revoked_bases:
                self.revoked_bases.add(basis)
                self.consent_revision += 1

    def snapshot(self, grant):
        self.calls.append("snapshot")
        snapshot = self.snapshots[grant.access.partition]
        if self.after_snapshot is not None:
            change, self.after_snapshot = self.after_snapshot, None
            change()
        return snapshot

    def resolve_cursor(self, token):
        return self.cursors.get(token)

    def _check_view(self, view):
        snapshot = self.snapshots[view.grant.access.partition]
        if (snapshot.revision, snapshot.privacy_revision) != (view.revision, view.privacy_revision):
            raise Restricted()
        if self.fail_audit:
            raise OSError("Synthetic journal is unavailable")
        return snapshot

    def release(self, view, continuation):
        self.calls.append("release")
        self._check_view(view)
        self.audit.append((view.grant.access.operation, view.grant.access.fingerprint))
        if continuation is None:
            return None
        token = uuid4().hex
        self.cursors[token] = continuation
        return token

    @staticmethod
    def _request_key(grant, request_id):
        return grant.access.partition, grant.principal, request_id

    def previous(self, guard):
        self._check_view(guard.view)
        grant = guard.view.grant
        stored = self.requests.get(self._request_key(grant, guard.request_id))
        if stored is None:
            return None
        access, result = stored
        if access != grant.access:
            raise Restricted()
        return result

    def _commit(self, guard, updated, kind, resource):
        access = guard.view.grant.access
        result = CommitResult(uuid4().hex)
        event = CommittedEvent(
            uuid4().hex, access.partition, kind, 1, resource,
            1 + sum(item.partition == access.partition for item in self.events),
            updated.privacy_revision, result.correlation,
        )
        self.snapshots[access.partition] = updated
        self.requests[self._request_key(guard.view.grant, guard.request_id)] = (access, result)
        self.audit.append((access.operation, access.fingerprint))
        self.events.append(event)
        return result

    def commit(self, guard, change):
        self.calls.append("commit")
        current = self._check_view(guard.view)
        return self._commit(guard, replace(current, history=change.history, revision=current.revision + 1),
                            change.event_kind, change.resource)

    def suppress(self, intent):
        self.calls.append("suppress")
        current = self._check_view(intent.guard.view)
        if intent.target in current.suppressed:
            raise Restricted()
        updated = replace(
            current, revision=current.revision + 1, privacy_revision=current.privacy_revision + 1,
            suppressed=current.suppressed | {intent.target},
        )
        return self._commit(intent.guard, updated, "projection_suppressed", intent.target)

    def read_committed(self, grant, event_id):
        self.calls.append("event")
        return next(
            (event for event in self.events if event.event_id == event_id and event.partition == grant.access.partition),
            None,
        )

    def checkpoint(self, view, event, disposition):
        self.calls.append("checkpoint")
        self._check_view(view)
        key = view.grant.principal, event.partition
        previous = self.checkpoints.setdefault(key, {})
        if event.sequence in previous:
            if previous[event.sequence][0] != event.event_id:
                raise Restricted()
            # A duplicate can only narrow the previously visible projection.
            if disposition.value == "withheld":
                previous[event.sequence] = (event.event_id, disposition)
            return
        if event.sequence != len(previous) + 1:
            raise Restricted()
        previous[event.sequence] = (event.event_id, disposition)
