"""Closed registry for synthetic event schemas."""

from types import MappingProxyType
from typing import NamedTuple, Type

from jarvos.domain.events.facts import SuppressionRecorded, SuppressionRecordedV2, TransitionApplied

from .contracts import EventEnvelope, EventType, Fact, Namespace, Producer, Stream


class EventSchema(NamedTuple):
    producer: Producer
    namespace: Namespace
    fact_type: Type[Fact]


SCHEMAS = MappingProxyType({
    (1, EventType.TRANSITION_APPLIED, 1): EventSchema(Producer.LIFECYCLE, Namespace.SYSTEM, TransitionApplied),
    (1, EventType.SUPPRESSION_RECORDED, 1): EventSchema(Producer.PRIVACY, Namespace.CONTEXT, SuppressionRecorded),
    (1, EventType.SUPPRESSION_RECORDED, 2): EventSchema(Producer.PRIVACY, Namespace.CONTEXT, SuppressionRecordedV2),
})


def validate_event(event: EventEnvelope, bound_stream: Stream) -> EventSchema:
    """Check against a stream supplied by composition, independently of the envelope."""
    if type(event) is not EventEnvelope or type(bound_stream) is not Stream:
        raise ValueError("expected event envelope and bound stream")
    if event.stream != bound_stream or bound_stream.partition.namespace is Namespace.HISTORICAL:
        raise ValueError("event is outside the admitted stream")
    schema = SCHEMAS.get((event.envelope_version, event.event_type, event.schema_version))
    if schema is None:
        raise ValueError("unsupported event schema")
    if (
        bound_stream.producer is not schema.producer
        or bound_stream.partition.namespace is not schema.namespace
        or type(event.payload) is not schema.fact_type
    ):
        raise ValueError("event is incompatible with its registered schema")
    return schema
