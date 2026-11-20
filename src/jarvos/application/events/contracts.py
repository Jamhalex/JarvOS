"""Scoped application events and publication identity rules."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Union
from uuid import UUID

from jarvos.domain.events.facts import SuppressionRecorded, SuppressionRecordedV2, TransitionApplied, validate_revision

Fact = Union[TransitionApplied, SuppressionRecorded, SuppressionRecordedV2]


class Namespace(str, Enum):
    SYSTEM = "system"
    CONTEXT = "context"
    HISTORICAL = "historical"


class Producer(str, Enum):
    LIFECYCLE = "lifecycle"
    PRIVACY = "privacy"


class EventType(str, Enum):
    TRANSITION_APPLIED = "lifecycle.transition_applied"
    SUPPRESSION_RECORDED = "privacy.suppression_recorded"


def require_id(value: UUID) -> None:
    if type(value) is not UUID or not value.int:
        raise ValueError("expected opaque identifier")


@dataclass(frozen=True)
class Partition:
    installation: UUID
    namespace: Namespace
    context_ref: Optional[UUID]

    def __post_init__(self) -> None:
        require_id(self.installation)
        if type(self.namespace) is not Namespace:
            raise ValueError("unknown namespace")
        if self.namespace is Namespace.SYSTEM:
            if self.context_ref is not None:
                raise ValueError("system partition has no user context")
        else:
            require_id(self.context_ref)


@dataclass(frozen=True)
class Stream:
    partition: Partition
    producer: Producer
    stream_ref: UUID

    def __post_init__(self) -> None:
        if type(self.partition) is not Partition or type(self.producer) is not Producer:
            raise ValueError("invalid stream binding")
        require_id(self.stream_ref)


@dataclass(frozen=True)
class ScopedReference:
    partition: Partition
    identifier: UUID

    def __post_init__(self) -> None:
        if type(self.partition) is not Partition:
            raise ValueError("invalid reference partition")
        require_id(self.identifier)


@dataclass(frozen=True)
class SourceKey:
    commit_ref: UUID
    ordinal: int

    def __post_init__(self) -> None:
        require_id(self.commit_ref)
        if type(self.ordinal) is not int or self.ordinal < 0:
            raise ValueError("expected nonnegative source ordinal")


@dataclass(frozen=True)
class EventEnvelope:
    envelope_version: int
    event_type: EventType
    schema_version: int
    event_id: UUID
    stream: Stream
    sequence: int
    source_key: SourceKey
    recorded_at: datetime
    occurred_at: Optional[datetime]
    correlation_ref: Optional[ScopedReference]
    causation_ref: Optional[ScopedReference]
    visibility_ref: ScopedReference
    retention_ref: ScopedReference
    payload: Fact

    def __post_init__(self) -> None:
        validate_revision(self.envelope_version)
        validate_revision(self.schema_version)
        validate_revision(self.sequence)
        require_id(self.event_id)
        if type(self.event_type) is not EventType or type(self.stream) is not Stream:
            raise ValueError("invalid event or stream type")
        if type(self.source_key) is not SourceKey or type(self.payload) not in (
            TransitionApplied, SuppressionRecorded, SuppressionRecordedV2,
        ):
            raise ValueError("invalid source key or domain fact")
        times = (self.recorded_at,) if self.occurred_at is None else (self.recorded_at, self.occurred_at)
        if any(type(value) is not datetime or value.tzinfo is not timezone.utc for value in times):
            raise ValueError("expected UTC event timestamps")
        references = [self.visibility_ref, self.retention_ref]
        references.extend(ref for ref in (self.correlation_ref, self.causation_ref) if ref is not None)
        if any(type(ref) is not ScopedReference or ref.partition != self.stream.partition for ref in references):
            raise ValueError("event reference lies outside its partition")
        if self.causation_ref is not None and self.causation_ref.identifier == self.event_id:
            raise ValueError("event cannot cause itself")


class IdentityRelation(str, Enum):
    DISTINCT = "distinct"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"


def compare_identity(existing: EventEnvelope, candidate: EventEnvelope) -> IdentityRelation:
    """Compare two admitted records. A persistence adapter must enforce uniqueness."""
    if existing == candidate:
        return IdentityRelation.DUPLICATE
    same_partition = existing.stream.partition == candidate.stream.partition
    same_id = same_partition and existing.event_id == candidate.event_id
    same_position = existing.stream == candidate.stream and existing.sequence == candidate.sequence
    same_source = (
        same_partition and existing.stream.producer == candidate.stream.producer
        and existing.source_key == candidate.source_key
    )
    if same_id or same_position or same_source:
        return IdentityRelation.CONFLICT
    return IdentityRelation.DISTINCT
