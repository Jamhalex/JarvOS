"""Inward ontology contracts. Trusted composition supplies all implementations."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Callable, ContextManager, FrozenSet, NewType, Optional, Protocol, Tuple, Union

from jarvos.domain.ontology import EntityRef, History, Partition, VersionRef


Actor = NewType("Actor", str)
Resource = Union[EntityRef, VersionRef]


class Operation(str, Enum):
    READ = "read"
    RECORD = "record"
    CORRECT = "correct"
    CHANGE = "change"
    RETRACT = "retract"
    SUPPRESS = "suppress"
    REPLAY = "replay"


@dataclass(frozen=True)
class Access:
    operation: Operation
    partition: Partition
    purpose: str
    resources: Tuple[Resource, ...]
    fingerprint: str


@dataclass(frozen=True)
class Grant:
    """An internal decision from injected governance, never a request payload."""

    access: Access
    principal: str
    policy_revision: int
    lifecycle_revision: int
    consent_revision: int
    resources: FrozenSet[Resource]
    active_bases: FrozenSet[str]
    scope_ids: FrozenSet[str]


class GovernancePort(Protocol):
    def authorize(self, actor: Actor, access: Access) -> Grant: ...


class SerializationPort(Protocol):
    def transaction(self) -> ContextManager[None]:
        """Serialize governance, ontology revisions and mandatory audit through release."""
        ...


@dataclass(frozen=True)
class Snapshot:
    history: History
    revision: int
    privacy_revision: int
    suppressed: FrozenSet[VersionRef]


@dataclass(frozen=True)
class AuthorizedView:
    grant: Grant
    revision: int
    privacy_revision: int
    final_check: Optional[Callable[[], None]] = None


@dataclass(frozen=True)
class CursorState:
    principal: str
    access: Access
    recorded_sequence: int
    visible_fingerprint: str
    offset: int


class OntologyReadPort(Protocol):
    def snapshot(self, grant: Grant) -> Snapshot: ...

    def resolve_cursor(self, token: str) -> Optional[CursorState]: ...

    def release(self, view: AuthorizedView, continuation: Optional[CursorState]) -> Optional[str]:
        """Check current revision/frontier and record mandatory audit before issuing a cursor."""
        ...


@dataclass(frozen=True)
class WriteGuard:
    view: AuthorizedView
    request_id: str


@dataclass(frozen=True)
class CommitResult:
    correlation: str


@dataclass(frozen=True)
class CommittedEvent:
    event_id: str
    partition: Partition
    kind: str
    schema_version: int
    resource: VersionRef
    sequence: int
    privacy_revision: int
    correlation: str


class ReplayDisposition(str, Enum):
    VISIBLE = "visible"
    WITHHELD = "withheld"


@dataclass(frozen=True)
class ValidatedChange:
    history: History
    event_kind: str
    resource: VersionRef


class OntologyWritePort(Protocol):
    def previous(self, guard: WriteGuard) -> Optional[CommitResult]:
        """Match a committed request under the current pinned revision and frontier."""
        ...

    def commit(self, guard: WriteGuard, change: ValidatedChange) -> CommitResult: ...


@dataclass(frozen=True)
class VerifiedPrivacyIntent:
    guard: WriteGuard
    target: VersionRef
    recorded_at: datetime


class OntologyPrivacyPort(Protocol):
    def suppress(self, intent: VerifiedPrivacyIntent) -> CommitResult:
        """Persist the version match, frontier and minimum audit with the outbox intent."""
        ...


class OntologyEventPort(Protocol):
    def read_committed(self, grant: Grant, event_id: str) -> Optional[CommittedEvent]: ...

    def checkpoint(self, view: AuthorizedView, event: CommittedEvent, disposition: ReplayDisposition) -> None:
        """Checkpoint one scoped committed event idempotently and in stream order."""
        ...
