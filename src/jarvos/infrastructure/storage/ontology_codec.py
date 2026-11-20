"""Versioned, closed JSON codec for ontology rows. No executable deserialization."""

from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import Enum
import json

from jarvos.application.ontology.ports import Access, CommittedEvent, CursorState, Operation, ReplayDisposition
from jarvos.domain.ontology import (
    Assessment, ClaimRevision, Context, DataControls, Derivation, Entity, EntityRef, EvidenceLink,
    EvidenceVersion, Literal, Partition, Recorded, RevisionDisposition, SourceRef, TimeBoundary,
    ValidTime, VersionRef,
)
from jarvos.domain.ontology.temporal import utc

_TYPES = {
    kind.__name__: kind for kind in (
        Access, Assessment, ClaimRevision, CommittedEvent, Context, CursorState, DataControls,
        Derivation, Entity, EntityRef, EvidenceLink, EvidenceVersion, Literal, Operation,
        Partition, Recorded, ReplayDisposition, RevisionDisposition, SourceRef, TimeBoundary,
        ValidTime, VersionRef,
    )
}
_MAX_BYTES = 1024 * 1024


def _pack(value):
    if isinstance(value, datetime):
        return ["utc", utc(value).isoformat()]
    if isinstance(value, Enum):
        return [type(value).__name__, value.value]
    if is_dataclass(value) and _TYPES.get(type(value).__name__) is type(value):
        return [type(value).__name__, *(_pack(getattr(value, field.name)) for field in fields(value))]
    if type(value) is tuple:
        return ["tuple", *(_pack(item) for item in value)]
    if value is None or type(value) in (str, int, bool):
        return value
    raise ValueError("Unsupported ontology encoding")


def _unpack(value):
    if value is None or type(value) in (str, int, bool):
        return value
    if type(value) is not list or not value or type(value[0]) is not str:
        raise ValueError("Invalid ontology encoding")
    tag, *items = value
    if tag == "tuple":
        return tuple(_unpack(item) for item in items)
    if tag == "utc" and len(items) == 1:
        return utc(datetime.fromisoformat(items[0]))
    kind = _TYPES[tag]
    if issubclass(kind, Enum):
        return kind(*items)
    if len(items) != len(fields(kind)):
        raise ValueError("Unexpected ontology row shape")
    return kind(*(_unpack(item) for item in items))


def encode(value):
    payload = json.dumps(_pack(value), ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(payload) > _MAX_BYTES:
        raise ValueError("Ontology payload exceeds encoding limit")
    return payload


def decode(payload):
    if len(payload) > _MAX_BYTES:
        raise ValueError("Ontology payload exceeds decoding limit")
    return _unpack(json.loads(payload))
