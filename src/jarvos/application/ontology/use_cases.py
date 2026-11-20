"""Unwired application use cases for Stage 2 simulation."""

from contextlib import contextmanager
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from hmac import new as hmac_digest
import json
from typing import Callable, Optional, Tuple

from jarvos.domain.ontology import (
    ClaimRevision, EntityRef, EvidenceVersion, Partition, Recorded, RevisionDisposition, VersionRef,
)
from jarvos.domain.ontology.models import code
from jarvos.domain.ontology.temporal import utc

from .ports import (
    Access, Actor, AuthorizedView, CommitResult, CommittedEvent, CursorState, GovernancePort,
    Grant, OntologyEventPort, OntologyPrivacyPort, OntologyReadPort, OntologyWritePort,
    Operation, ReplayDisposition, SerializationPort, Snapshot, ValidatedChange, VerifiedPrivacyIntent, WriteGuard,
)
from .projection import KnowledgePage, available_claims, project, record_is_current


class Restricted(PermissionError):
    """Uniform response for unavailable, out-of-scope or stale operations."""

    def __init__(self):
        super().__init__("Ontology operation restricted")


@dataclass(frozen=True)
class Query:
    partition: Partition
    purpose: str
    subjects: Tuple[EntityRef, ...]
    valid_at: datetime
    limit: int = 20
    recorded_at: Optional[datetime] = None
    cursor: Optional[str] = None


@dataclass(frozen=True)
class Command:
    operation: Operation
    partition: Partition
    purpose: str
    request_id: str
    expected_revision: int
    head: Optional[VersionRef] = None
    claim: Optional[ClaimRevision] = None
    evidence: Tuple[EvidenceVersion, ...] = ()


@dataclass(frozen=True)
class Suppression:
    partition: Partition
    purpose: str
    request_id: str
    expected_revision: int
    target: VersionRef


_DRAFT_POSITION = Recorded(datetime(2000, 1, 1, tzinfo=timezone.utc), 1)
_WRITE_OPERATIONS = (Operation.RECORD, Operation.CORRECT, Operation.CHANGE, Operation.RETRACT)


def _scope(partition, purpose, resources):
    _request_code(purpose)
    if not isinstance(partition, Partition) or any(
        not isinstance(ref, (EntityRef, VersionRef)) or ref.partition != partition for ref in resources
    ):
        raise Restricted()


def _request_code(value):
    try:
        code(value)
    except ValueError:
        raise Restricted() from None


def _revision(revision):
    if type(revision) is not int or revision < 0:
        raise Restricted()


def _known_records(snapshot):
    history = snapshot.history
    return {item.ref for item in (*history.claims, *history.evidence)}


def _recorded_cutoff(snapshot, at):
    history = snapshot.history
    if at is None:
        return history.latest_sequence
    # A historical time selects a recorded prefix, including an atomic supersession.
    return min(
        (item.recorded.sequence - 1 for item in (*history.claims, *history.evidence, *history.dispositions)
         if item.recorded.at > at),
        default=history.latest_sequence,
    )


def _fingerprint_value(value):
    if isinstance(value, datetime):
        return ["utc", utc(value).isoformat()]
    if is_dataclass(value):
        return [type(value).__name__, *(getattr(value, field.name) for field in fields(value))]
    raise TypeError("Unsupported ontology fingerprint value")


class OntologyApplication:
    def __init__(self, governance: GovernancePort, serialization: SerializationPort,
                 read: OntologyReadPort, write: OntologyWritePort, privacy: OntologyPrivacyPort,
                 events: OntologyEventPort, *, clock: Callable[[], datetime], fingerprint_key: bytes):
        if type(fingerprint_key) is not bytes or len(fingerprint_key) < 32:
            raise ValueError("An internal fingerprint key is required")
        self._governance = governance
        self._serialization = serialization
        self._read = read
        self._write = write
        self._privacy = privacy
        self._events = events
        self._clock = clock
        self._key = fingerprint_key

    def _fingerprint(self, value):
        encoded = json.dumps(
            ("ontology-request-v1", value), default=_fingerprint_value,
            ensure_ascii=True, separators=(",", ":"), allow_nan=False,
        ).encode("ascii")
        return hmac_digest(self._key, encoded, sha256).hexdigest()

    def _now(self):
        try:
            return utc(self._clock())
        except (TypeError, ValueError):
            raise Restricted() from None

    @contextmanager
    def _transaction(self):
        try:
            with self._serialization.transaction():
                yield
        except Restricted:
            raise
        except OSError:
            raise Restricted() from None

    def _authorize(self, actor, access):
        grant = self._governance.authorize(actor, access)
        if (grant.access != access or not grant.principal
                or not set(access.resources) <= grant.resources
                or any(ref.partition != access.partition for ref in grant.resources)):
            raise Restricted()
        return grant

    def _recheck(self, actor, grant):
        if self._authorize(actor, grant.access) != grant:
            raise Restricted()

    def _snapshot(self, grant):
        snapshot = self._read.snapshot(grant)
        if snapshot.history.context.partition != grant.access.partition:
            raise Restricted()
        _revision(snapshot.revision)
        _revision(snapshot.privacy_revision)
        return snapshot

    @staticmethod
    def _view(grant, snapshot):
        return AuthorizedView(grant, snapshot.revision, snapshot.privacy_revision)

    def query(self, actor: Actor, query: Query) -> KnowledgePage:
        access, valid_at, recorded_at = self._read_access(query)
        subjects = access.resources
        with self._transaction():
            grant = self._authorize(actor, access)
            snapshot = self._snapshot(grant)
            offset, cursor = 0, None
            as_of = _recorded_cutoff(snapshot, recorded_at)
            if query.cursor is not None:
                cursor = self._read.resolve_cursor(query.cursor)
                if cursor is None or (cursor.principal, cursor.access) != (grant.principal, access):
                    raise Restricted()
                as_of, offset = cursor.recorded_sequence, cursor.offset
                if not 0 <= as_of <= snapshot.history.latest_sequence:
                    raise Restricted()
            self._recheck(actor, grant)
            visible = project(snapshot, grant, subjects, valid_at, as_of, self._now())
            signature = self._fingerprint(("visible", visible))
            if cursor is not None and (cursor.visible_fingerprint != signature or not 0 < offset < len(visible)):
                raise Restricted()
            end = offset + query.limit
            continuation = CursorState(grant.principal, access, as_of, signature, end) if end < len(visible) else None

            def check_release():
                self._recheck(actor, grant)
                if project(snapshot, grant, subjects, valid_at, as_of, self._now()) != visible:
                    raise Restricted()

            check_release()
            view = replace(self._view(grant, snapshot), final_check=check_release)
            next_cursor = self._read.release(view, continuation)
            return KnowledgePage(visible[offset:end], next_cursor)

    def _read_access(self, query):
        if (type(query.subjects) is not tuple or not 1 <= len(query.subjects) <= 25
                or any(not isinstance(ref, EntityRef) for ref in query.subjects)
                or len(set(query.subjects)) != len(query.subjects)
                or type(query.limit) is not int or not 1 <= query.limit <= 25):
            raise Restricted()
        _scope(query.partition, query.purpose, query.subjects)
        if query.cursor is not None:
            _request_code(query.cursor)
        try:
            valid_at = utc(query.valid_at)
            recorded_at = utc(query.recorded_at) if query.recorded_at is not None else None
        except ValueError:
            raise Restricted() from None
        subjects = tuple(sorted(query.subjects))
        access = Access(Operation.READ, query.partition, query.purpose, subjects,
                        self._fingerprint(("query", valid_at, recorded_at, query.limit)))
        return access, valid_at, recorded_at

    def _write_access(self, command):
        if not isinstance(command.operation, Operation) or command.operation not in _WRITE_OPERATIONS:
            raise Restricted()
        _request_code(command.request_id)
        _revision(command.expected_revision)
        if (type(command.evidence) is not tuple or len(command.evidence) > 25
                or any(not isinstance(item, EvidenceVersion) for item in command.evidence)):
            raise Restricted()
        if (command.head is None) != (command.operation == Operation.RECORD):
            raise Restricted()
        if command.head is not None and (not isinstance(command.head, VersionRef) or command.head.record_kind != "claim"):
            raise Restricted()
        if command.operation == Operation.RETRACT:
            if command.claim is not None or command.evidence:
                raise Restricted()
        elif not isinstance(command.claim, ClaimRevision):
            raise Restricted()

        resources = []
        if command.head is not None:
            resources.append(command.head)
        claim = command.claim
        if claim is not None:
            links = {link.evidence for link in claim.evidence}
            resources.extend((claim.ref, claim.subject, *sorted(links)))
            if isinstance(claim.value, EntityRef):
                resources.append(claim.value)
            if any(item.ref not in links for item in command.evidence):
                raise Restricted()
        resources.extend(item.ref for item in command.evidence)
        for item in command.evidence:
            if item.derivation:
                resources.extend(item.derivation.required_inputs)
        resources = tuple(dict.fromkeys(resources))
        if len(resources) > 64:
            raise Restricted()
        _scope(command.partition, command.purpose, resources)
        draft = replace(command, claim=replace(claim, recorded=_DRAFT_POSITION) if claim else None,
                        evidence=tuple(replace(item, recorded=_DRAFT_POSITION) for item in command.evidence))
        return Access(command.operation, command.partition, command.purpose, resources,
                      self._fingerprint(("command", draft)))

    def execute(self, actor: Actor, command: Command) -> CommitResult:
        access = self._write_access(command)
        with self._transaction():
            grant = self._authorize(actor, access)
            snapshot = self._snapshot(grant)
            self._recheck(actor, grant)
            now = self._now()
            guard = WriteGuard(self._view(grant, snapshot), command.request_id)
            previous = self._write.previous(guard)
            if previous is not None:
                self._check_retry(snapshot, command, grant, now)
                return previous
            if snapshot.revision != command.expected_revision:
                raise Restricted()
            for item in command.evidence:
                if not record_is_current(item, grant, now):
                    raise Restricted()
                if item.origin == "declared" and item.attributed_actor_ref != grant.principal:
                    raise Restricted()
            if command.head is not None and command.head not in {
                claim.ref for claim in available_claims(snapshot, snapshot.history, grant, now)
            }:
                raise Restricted()
            try:
                change = self._apply(snapshot, command, access, now)
            except ValueError:
                raise Restricted() from None
            if command.claim is not None and change.resource not in {
                claim.ref for claim in available_claims(snapshot, change.history, grant, now)
            }:
                raise Restricted()
            def check_commit():
                self._recheck(actor, grant)
                # Retention is current at commit, including evidence not named by the draft.
                later = self._now()
                if later < now or any(not record_is_current(item, grant, later) for item in command.evidence):
                    raise Restricted()
                if command.claim is not None and change.resource not in {
                    claim.ref for claim in available_claims(snapshot, change.history, grant, later)
                }:
                    raise Restricted()
                if command.head is not None and command.head not in {
                    claim.ref for claim in available_claims(snapshot, snapshot.history, grant, later)
                }:
                    raise Restricted()

            check_commit()
            guard = replace(guard, view=replace(guard.view, final_check=check_commit))
            return self._write.commit(guard, change)

    @staticmethod
    def _check_retry(snapshot, command, grant, now):
        if command.claim is not None:
            if command.claim.ref in {claim.ref for claim in available_claims(snapshot, snapshot.history, grant, now)}:
                return
        else:
            for disposition in snapshot.history.dispositions:
                if disposition.target != command.head or disposition.kind != "retracted":
                    continue
                visible = available_claims(
                    snapshot, snapshot.history, grant, now, as_of=disposition.recorded.sequence - 1,
                )
                if any(claim.ref == command.head for claim in visible):
                    return
        raise Restricted()

    def _apply(self, snapshot, command, access, now):
        history = snapshot.history
        if any(item.recorded.at > now for item in (*history.claims, *history.evidence, *history.dispositions)):
            raise Restricted()
        sequence = history.latest_sequence
        recorded = Recorded(now, sequence + len(command.evidence) + 1)
        new_evidence = tuple(
            replace(item, recorded=Recorded(now, sequence + index))
            for index, item in enumerate(command.evidence, start=1)
        )
        history = replace(history, evidence=history.evidence + new_evidence)
        if command.operation == Operation.RETRACT:
            disposition = RevisionDisposition(command.head, "retracted", None, recorded, access.fingerprint)
            return ValidatedChange(history.retract(disposition), "claim_revision_retracted", command.head)
        claim = replace(command.claim, recorded=recorded)
        if command.operation == Operation.CORRECT:
            disposition = RevisionDisposition(command.head, "superseded", claim.ref, recorded, access.fingerprint)
            return ValidatedChange(history.correct(claim, disposition), "claim_revision_superseded", claim.ref)
        if command.operation == Operation.CHANGE:
            history = history.record_change(command.head, claim)
        else:
            history = replace(history, claims=history.claims + (claim,))
        return ValidatedChange(history, "claim_revision_recorded", claim.ref)

    def _suppression_access(self, command):
        if not isinstance(command.target, VersionRef):
            raise Restricted()
        _scope(command.partition, command.purpose, (command.target,))
        _revision(command.expected_revision)
        _request_code(command.request_id)
        return Access(Operation.SUPPRESS, command.partition, command.purpose, (command.target,),
                      self._fingerprint(("suppress", command)))

    def suppress(self, actor: Actor, command: Suppression) -> CommitResult:
        access = self._suppression_access(command)
        with self._transaction():
            grant = self._authorize(actor, access)
            snapshot = self._snapshot(grant)
            self._recheck(actor, grant)
            guard = WriteGuard(self._view(grant, snapshot), command.request_id)
            previous = self._write.previous(guard)
            if previous is not None:
                return previous
            if snapshot.revision != command.expected_revision or command.target not in _known_records(snapshot):
                raise Restricted()
            def check_privacy():
                self._recheck(actor, grant)
                self._now()

            guard = replace(guard, view=replace(guard.view, final_check=check_privacy))
            return self._privacy.suppress(VerifiedPrivacyIntent(guard, command.target, self._now()))

    def replay(self, actor: Actor, event: CommittedEvent, *, purpose: str) -> None:
        if event.schema_version != 1 or event.kind not in {
            "claim_revision_recorded", "claim_revision_superseded", "claim_revision_retracted", "projection_suppressed",
        }:
            raise Restricted()
        _request_code(event.event_id)
        _scope(event.partition, purpose, (event.resource,))
        access = Access(Operation.REPLAY, event.partition, purpose, (event.resource,),
                        self._fingerprint(("replay", event)))
        with self._transaction():
            grant = self._authorize(actor, access)
            snapshot = self._snapshot(grant)
            if self._events.read_committed(grant, event.event_id) != event:
                raise Restricted()
            if event.privacy_revision > snapshot.privacy_revision:
                raise Restricted()
            available = {claim.ref for claim in available_claims(snapshot, snapshot.history, grant, self._now())}
            disposition = ReplayDisposition.VISIBLE if event.resource in available else ReplayDisposition.WITHHELD
            self._recheck(actor, grant)
            self._events.checkpoint(self._view(grant, snapshot), event, disposition)
