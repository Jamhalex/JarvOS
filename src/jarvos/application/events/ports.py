"""Interfaces for local bookkeeping and projections. No runtime adapters."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol, Tuple, TypeVar
from uuid import UUID

from jarvos.domain.events.facts import validate_revision

from .contracts import EventEnvelope, Fact, Namespace, Stream, require_id
from .registry import validate_event

State = TypeVar("State")


@dataclass(frozen=True)
class Subscription:
    consumer_ref: UUID
    projection_version: int
    purpose_ref: UUID
    stream: Stream

    def __post_init__(self) -> None:
        require_id(self.consumer_ref)
        require_id(self.purpose_ref)
        validate_revision(self.projection_version)
        if type(self.stream) is not Stream or self.stream.partition.namespace is Namespace.HISTORICAL:
            raise ValueError("expected active subscription stream")


class Disposition(str, Enum):
    APPLIED = "applied"
    WITHHELD = "withheld"


@dataclass(frozen=True)
class Checkpoint:
    subscription: Subscription
    sequence: int
    event_id: UUID
    disposition: Disposition

    def __post_init__(self) -> None:
        if type(self.subscription) is not Subscription or type(self.disposition) is not Disposition:
            raise ValueError("invalid checkpoint binding")
        validate_revision(self.sequence)
        require_id(self.event_id)


@dataclass(frozen=True)
class CommittedDelivery:
    """An internal checkpoint candidate with data only for an admitted event."""

    checkpoint: Checkpoint
    event: Optional[EventEnvelope]

    def __post_init__(self) -> None:
        if type(self.checkpoint) is not Checkpoint:
            raise ValueError("expected checkpoint candidate")
        if self.checkpoint.disposition is Disposition.WITHHELD:
            if self.event is not None:
                raise ValueError("withheld delivery cannot contain event data")
            return
        if self.event is None:
            raise ValueError("applied delivery requires event data")
        validate_event(self.event, self.checkpoint.subscription.stream)
        if self.event.sequence != self.checkpoint.sequence or self.event.event_id != self.checkpoint.event_id:
            raise ValueError("delivery does not match checkpoint identity")


class PublicationPort(Protocol):
    def record(self, bound_stream: Stream, event: EventEnvelope) -> None:
        """Stage one admitted occurrence in the source transaction."""


class EventReadPort(Protocol):
    def read_committed(
        self, subscription: Subscription, *, after: int, through: int, limit: int
    ) -> Tuple[CommittedDelivery, ...]:
        """Read a bounded verified prefix with current privacy restrictions."""


class CheckpointReadPort(Protocol):
    def read_checkpoint(self, subscription: Subscription) -> Optional[Checkpoint]:
        """Read progress for the exact bound subscription."""


class ProjectionReducer(Protocol[State]):
    def reduce(self, state: State, fact: Fact) -> State:
        """Reduce an admitted fact without access to transport or operational ports."""


class ProjectionCommitPort(Protocol[State]):
    def commit_projection(
        self, expected: Optional[Checkpoint], checkpoint: Checkpoint, state: State
    ) -> None:
        """Compare and swap the projection and contiguous checkpoint atomically."""
