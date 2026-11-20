"""Closed, deterministic v1 message codec without transport or key operations."""

import json
from dataclasses import fields, is_dataclass
from typing import Union
from uuid import UUID

from .contracts import (
    PROTOCOL_VERSION,
    CleanupAcknowledgment,
    CleanupDirective,
    PairingOffer,
    PairingResponse,
    ReadRequest,
    SnapshotResponse,
    TrustRefusal,
)


Message = Union[PairingOffer, PairingResponse, ReadRequest, SnapshotResponse,
                CleanupDirective, CleanupAcknowledgment]
MAX_FRAME = 144 * 1024

_MESSAGE_TYPES = {
    "pairing-offer": PairingOffer,
    "pairing-response": PairingResponse,
    "read-request": ReadRequest,
    "snapshot-response": SnapshotResponse,
    "cleanup-directive": CleanupDirective,
    "cleanup-ack": CleanupAcknowledgment,
}
_MESSAGE_NAMES = {kind: name for name, kind in _MESSAGE_TYPES.items()}


def _wire(value):
    if type(value) is UUID:
        return value.hex
    if type(value) is bytes:
        return value.hex()
    if is_dataclass(value):
        return {field.name: _wire(getattr(value, field.name)) for field in fields(value)}
    return value


def encode(message: Message) -> bytes:
    name = _MESSAGE_NAMES.get(type(message))
    if name is None:
        raise TrustRefusal("unsupported message type")
    return json.dumps(
        {"version": PROTOCOL_VERSION, "type": name, "body": _wire(message)},
        sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")


def _unique_object(items):
    value = dict(items)
    if len(value) != len(items):
        raise TrustRefusal("ambiguous message fields")
    return value


def _unwire(value, kind):
    if kind is UUID or kind is bytes:
        if type(value) is not str:
            raise TrustRefusal("invalid encoded field")
        result = UUID(hex=value) if kind is UUID else bytes.fromhex(value)
        if _wire(result) != value:
            raise TrustRefusal("noncanonical encoded field")
        return result
    if kind in (str, int):
        if type(value) is not kind:
            raise TrustRefusal("invalid encoded field")
        return value
    schema = fields(kind)
    if type(value) is not dict or value.keys() != {field.name for field in schema}:
        raise TrustRefusal("unknown or missing message fields")
    return kind(**{field.name: _unwire(value[field.name], field.type) for field in schema})


def decode(frame: bytes) -> Message:
    if type(frame) is not bytes or not 1 <= len(frame) <= MAX_FRAME:
        raise TrustRefusal("invalid frame size")
    try:
        envelope = json.loads(frame.decode("utf-8"), object_pairs_hook=_unique_object)
        if type(envelope) is not dict or envelope.keys() != {"version", "type", "body"}:
            raise TrustRefusal("invalid message envelope")
        if type(envelope["version"]) is not int or envelope["version"] != PROTOCOL_VERSION:
            raise TrustRefusal("unsupported protocol version")
        name = envelope["type"]
        if type(name) is not str or name not in _MESSAGE_TYPES:
            raise TrustRefusal("unsupported message type")
        return _unwire(envelope["body"], _MESSAGE_TYPES[name])
    except TrustRefusal:
        raise
    except (ValueError, TypeError, RecursionError):
        raise TrustRefusal("invalid interoperability frame") from None
