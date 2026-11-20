"""Projection-only replay contracts for synthetic installation profiles."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import ContextManager, FrozenSet, Mapping, Protocol, Tuple
from types import MappingProxyType
from uuid import UUID

from jarvos.domain.events.facts import LifecycleState, SuppressionRecorded, SuppressionRecordedV2

from .contracts import EventEnvelope, EventType, ScopedReference, require_id
from .ports import Subscription
from .registry import validate_event


@dataclass(frozen=True)
class ReplayScope:
    subscriptions: Tuple[Subscription, ...]

    def __post_init__(self) -> None:
        subs = self.subscriptions
        if type(subs) is not tuple or not 1 <= len(subs) <= 16 or any(type(s) is not Subscription for s in subs):
            raise ValueError("invalid replay subscriptions")
        first = subs[0]
        binding = (first.stream.partition, first.consumer_ref, first.purpose_ref, first.projection_version)
        if any((s.stream.partition, s.consumer_ref, s.purpose_ref, s.projection_version) != binding for s in subs):
            raise ValueError("replay subscriptions must share one projection binding")
        if len(set(subs)) != len(subs):
            raise ValueError("duplicate replay stream")
        ordered = sorted(subs, key=lambda s: (s.stream.producer.value, s.stream.stream_ref.hex))
        object.__setattr__(self, "subscriptions", tuple(ordered))


@dataclass(frozen=True)
class ReplayLimits:
    records: int
    bytes: int
    milliseconds: int

    def __post_init__(self) -> None:
        for value, maximum in ((self.records, 128), (self.bytes, 4 * 1024 * 1024), (self.milliseconds, 10_000)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError("invalid replay limit")


def _utc(value):
    return type(value) is datetime and value.tzinfo is timezone.utc


@dataclass(frozen=True)
class ReplayPolicyView:
    scope: ReplayScope
    lifecycle: LifecycleState
    consent: bool
    frontier: UUID
    now: datetime
    retention: Mapping[ScopedReference, datetime]
    visible: FrozenSet[ScopedReference]
    suppressed: FrozenSet[ScopedReference]

    def __post_init__(self) -> None:
        require_id(self.frontier)
        if (
            type(self.scope) is not ReplayScope or type(self.lifecycle) is not LifecycleState
            or type(self.consent) is not bool or not _utc(self.now)
        ):
            raise ValueError("invalid replay policy")
        partition = self.scope.subscriptions[0].stream.partition
        retention = dict(self.retention)
        visible = frozenset(self.visible)
        suppressed = frozenset(self.suppressed)
        if any(type(ref) is not ScopedReference or ref.partition != partition for ref in (
            *retention, *visible, *suppressed,
        )):
            raise ValueError("invalid replay policy scope")
        if any(not _utc(deadline) for deadline in retention.values()):
            raise ValueError("invalid replay retention")
        object.__setattr__(self, "retention", MappingProxyType(retention))
        object.__setattr__(self, "visible", visible)
        object.__setattr__(self, "suppressed", suppressed)


class ReplayPolicy(Protocol):
    def guard(self, scope: ReplayScope) -> ContextManager[ReplayPolicyView]:
        """Hold the exact current test policy stable through commit or release."""


@dataclass(frozen=True)
class VisibleOccurrence:
    event_id: UUID
    kind: EventType


@dataclass(frozen=True)
class ProjectionPage:
    count: int
    entries: Tuple[VisibleOccurrence, ...]
    has_more: bool


TRANSLATION_VERSION = 1
_REPLAY_SCHEMAS = frozenset({
    (1, EventType.TRANSITION_APPLIED, 1),
    (1, EventType.SUPPRESSION_RECORDED, 1),
    (1, EventType.SUPPRESSION_RECORDED, 2),
})


def translate(event: EventEnvelope) -> EventEnvelope:
    """Translate only an explicitly registered synthetic shape, keeping source identity."""
    validate_event(event, event.stream)
    if (event.envelope_version, event.event_type, event.schema_version) not in _REPLAY_SCHEMAS:
        raise ValueError("unsupported replay schema")
    if type(event.payload) is SuppressionRecorded:
        fact = event.payload
        return replace(event, schema_version=2, payload=SuppressionRecordedV2(fact.version_ref, fact.frontier_revision))
    return event
