"""Deterministic JSON for synthetic fixtures, without storage or delivery adapters."""

import json
import re
from datetime import datetime
from uuid import UUID

from jarvos.domain.events.facts import (
    LifecycleState, SuppressionRecorded, SuppressionRecordedV2, TransitionApplied, validate_revision,
)

from .contracts import EventEnvelope, EventType, Namespace, Partition, Producer, ScopedReference, SourceKey, Stream
from .registry import SCHEMAS, validate_event

_MAX_BYTES = 8192
_ENVELOPE_FIELDS = (
    "envelope_version", "event_type", "schema_version", "event_id", "stream",
    "sequence", "source_key", "recorded_at", "occurred_at", "correlation_ref",
    "causation_ref", "visibility_ref", "retention_ref", "payload",
)


def _fields(obj, *names):
    if type(obj) is not dict or obj.keys() != set(names):
        raise ValueError("invalid event fields")
    return (obj[name] for name in names)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate event field")
        result[key] = value
    return result


def _uuid(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("expected canonical opaque identifier")
    return UUID(hex=value)


def _time(value):
    if type(value) is not str or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}\+00:00", value
    ):
        raise ValueError("expected canonical UTC time")
    return datetime.fromisoformat(value)


def _enum(kind, value):
    if type(value) is not str:
        raise ValueError("unknown event enum value")
    try:
        return kind(value)
    except ValueError:
        raise ValueError("unknown event enum value") from None


def _partition_to_wire(value):
    return {
        "installation": value.installation.hex,
        "namespace": value.namespace.value,
        "context_ref": value.context_ref.hex if value.context_ref is not None else None,
    }


def _partition_from_wire(value):
    installation, namespace, context = _fields(value, "installation", "namespace", "context_ref")
    return Partition(_uuid(installation), _enum(Namespace, namespace), None if context is None else _uuid(context))


def _reference_to_wire(value):
    if value is None:
        return None
    return {"partition": _partition_to_wire(value.partition), "identifier": value.identifier.hex}


def _reference_from_wire(value):
    if value is None:
        return None
    partition, identifier = _fields(value, "partition", "identifier")
    return ScopedReference(_partition_from_wire(partition), _uuid(identifier))


def _payload_to_wire(payload):
    if type(payload) is TransitionApplied:
        return {
            "previous": payload.previous.value,
            "current": payload.current.value,
            "source_revision": payload.source_revision,
        }
    if type(payload) is SuppressionRecorded:
        return {"version_ref": payload.version_ref.hex, "frontier_revision": payload.frontier_revision}
    return {"version_ref": payload.version_ref.hex, "privacy_revision": payload.privacy_revision}


def _payload_from_wire(fact_type, value):
    if fact_type is TransitionApplied:
        previous, current, revision = _fields(value, "previous", "current", "source_revision")
        return TransitionApplied(_enum(LifecycleState, previous), _enum(LifecycleState, current), revision)
    revision_field = "frontier_revision" if fact_type is SuppressionRecorded else "privacy_revision"
    version, revision = _fields(value, "version_ref", revision_field)
    return fact_type(_uuid(version), revision)


def encode(event: EventEnvelope, bound_stream: Stream) -> bytes:
    validate_event(event, bound_stream)
    wire = {
        "envelope_version": event.envelope_version,
        "event_type": event.event_type.value,
        "schema_version": event.schema_version,
        "event_id": event.event_id.hex,
        "stream": {
            "partition": _partition_to_wire(event.stream.partition),
            "producer": event.stream.producer.value,
            "stream_ref": event.stream.stream_ref.hex,
        },
        "sequence": event.sequence,
        "source_key": {"commit_ref": event.source_key.commit_ref.hex, "ordinal": event.source_key.ordinal},
        "recorded_at": event.recorded_at.isoformat(timespec="microseconds"),
        "occurred_at": event.occurred_at.isoformat(timespec="microseconds") if event.occurred_at else None,
        "correlation_ref": _reference_to_wire(event.correlation_ref),
        "causation_ref": _reference_to_wire(event.causation_ref),
        "visibility_ref": _reference_to_wire(event.visibility_ref),
        "retention_ref": _reference_to_wire(event.retention_ref),
        "payload": _payload_to_wire(event.payload),
    }
    data = json.dumps(wire, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(data) > _MAX_BYTES:
        raise ValueError("synthetic event exceeds size limit")
    return data


def decode(data: bytes, bound_stream: Stream) -> EventEnvelope:
    if type(data) is not bytes or len(data) > _MAX_BYTES:
        raise ValueError("invalid synthetic event bytes")
    try:
        wire = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise ValueError("malformed synthetic event JSON") from None
    (
        envelope_version, event_type, schema_version, event_id, stream, sequence,
        source_key, recorded_at, occurred_at, correlation, causation, visibility, retention, payload,
    ) = _fields(wire, *_ENVELOPE_FIELDS)
    validate_revision(envelope_version)
    validate_revision(schema_version)
    event_type = _enum(EventType, event_type)
    schema = SCHEMAS.get((envelope_version, event_type, schema_version))
    if schema is None:
        raise ValueError("unsupported event schema")
    partition, producer, stream_ref = _fields(stream, "partition", "producer", "stream_ref")
    commit, ordinal = _fields(source_key, "commit_ref", "ordinal")
    event = EventEnvelope(
        envelope_version, event_type, schema_version, _uuid(event_id),
        Stream(_partition_from_wire(partition), _enum(Producer, producer), _uuid(stream_ref)),
        sequence, SourceKey(_uuid(commit), ordinal), _time(recorded_at),
        None if occurred_at is None else _time(occurred_at),
        _reference_from_wire(correlation), _reference_from_wire(causation),
        _reference_from_wire(visibility), _reference_from_wire(retention),
        _payload_from_wire(schema.fact_type, payload),
    )
    validate_event(event, bound_stream)
    return event
