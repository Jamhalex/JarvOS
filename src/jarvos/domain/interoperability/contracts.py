"""Immutable records for the initial, read-only interoperability profile."""

from dataclasses import dataclass, field
from enum import Enum
from uuid import UUID


PROTOCOL_VERSION = 1
MAX_INTEGER = (1 << 63) - 1
MAX_CIPHERTEXT = 64 * 1024


class TrustRefusal(ValueError):
    """A contract or transition failed closed."""


def require_id(value: UUID) -> None:
    if type(value) is not UUID or not value.int:
        raise TrustRefusal("invalid opaque identifier")


def require_number(value: int, minimum: int = 0) -> None:
    if type(value) is not int or not minimum <= value <= MAX_INTEGER:
        raise TrustRefusal("invalid version, revision or time")


def require_bytes(value: bytes, minimum: int, maximum: int) -> None:
    if type(value) is not bytes or not minimum <= len(value) <= maximum:
        raise TrustRefusal("invalid binary field")


def require_type(value, expected) -> None:
    if type(value) is not expected:
        raise TrustRefusal("invalid record type")


@dataclass(frozen=True)
class AuthorityIdentity:
    installation: UUID
    epoch: int
    key_fingerprint: bytes

    def __post_init__(self) -> None:
        require_id(self.installation)
        require_number(self.epoch, 1)
        require_bytes(self.key_fingerprint, 32, 32)


@dataclass(frozen=True)
class DeviceRef:
    authority: AuthorityIdentity
    device_id: UUID
    generation: int

    def __post_init__(self) -> None:
        require_type(self.authority, AuthorityIdentity)
        require_id(self.device_id)
        require_number(self.generation, 1)


@dataclass(frozen=True)
class DeviceIdentity:
    ref: DeviceRef
    key_fingerprint: bytes
    label: str
    protocol: int = PROTOCOL_VERSION

    def __post_init__(self) -> None:
        require_type(self.ref, DeviceRef)
        require_bytes(self.key_fingerprint, 32, 32)
        if self.key_fingerprint == self.ref.authority.key_fingerprint:
            raise TrustRefusal("ambiguous authority and device keys")
        if type(self.label) is not str or not 1 <= len(self.label) <= 64 or not self.label.isprintable():
            raise TrustRefusal("invalid device label")
        if type(self.protocol) is not int or self.protocol != PROTOCOL_VERSION:
            raise TrustRefusal("unsupported device protocol")


@dataclass(frozen=True)
class Validity:
    issued: int
    expires: int

    def __post_init__(self) -> None:
        require_number(self.issued)
        require_number(self.expires, self.issued + 1)

    def includes(self, now: int) -> bool:
        require_number(now)
        return self.issued <= now < self.expires


@dataclass(frozen=True)
class PairingOffer:
    candidate: DeviceIdentity
    challenge: UUID
    transcript: bytes
    validity: Validity

    def __post_init__(self) -> None:
        require_type(self.candidate, DeviceIdentity)
        require_id(self.challenge)
        require_bytes(self.transcript, 32, 32)
        require_type(self.validity, Validity)


@dataclass(frozen=True)
class PairingResponse:
    candidate: DeviceIdentity
    challenge: UUID
    transcript: bytes
    proof: bytes = field(repr=False)

    def __post_init__(self) -> None:
        require_type(self.candidate, DeviceIdentity)
        require_id(self.challenge)
        require_bytes(self.transcript, 32, 32)
        require_bytes(self.proof, 1, 512)


class PairingStatus(Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(frozen=True)
class PairingAttempt:
    offer: PairingOffer
    status: PairingStatus = PairingStatus.PENDING

    def status_at(self, now: int) -> PairingStatus:
        if self.status is PairingStatus.PENDING and not self.offer.validity.includes(now):
            return PairingStatus.EXPIRED
        return self.status


@dataclass(frozen=True)
class Projection:
    schema: UUID
    version: int
    purpose: UUID
    scope: UUID

    def __post_init__(self) -> None:
        require_id(self.schema)
        require_number(self.version, 1)
        require_id(self.purpose)
        require_id(self.scope)


@dataclass(frozen=True)
class ReplicaScope:
    device: DeviceRef
    receipt: UUID
    context: UUID
    projection: Projection

    def __post_init__(self) -> None:
        require_type(self.device, DeviceRef)
        require_id(self.receipt)
        require_id(self.context)
        require_type(self.projection, Projection)


@dataclass(frozen=True)
class ReadGrant:
    scope: ReplicaScope
    validity: Validity
    retain_until: int
    policy_revision: int
    evidence_revision: int

    def __post_init__(self) -> None:
        require_type(self.scope, ReplicaScope)
        require_type(self.validity, Validity)
        require_number(self.retain_until, self.validity.issued + 1)
        require_number(self.policy_revision, 1)
        require_number(self.evidence_revision)


@dataclass(frozen=True)
class DeviceSession:
    identity: DeviceIdentity
    session_id: UUID
    validity: Validity

    def __post_init__(self) -> None:
        require_type(self.identity, DeviceIdentity)
        require_id(self.session_id)
        require_type(self.validity, Validity)


@dataclass(frozen=True)
class ReadRequest:
    scope: ReplicaScope
    session_id: UUID
    challenge: UUID

    def __post_init__(self) -> None:
        require_type(self.scope, ReplicaScope)
        require_id(self.session_id)
        require_id(self.challenge)


@dataclass(frozen=True)
class SnapshotIdentity:
    scope: ReplicaScope
    revision: int
    source_revision: int
    privacy_revision: int
    digest: bytes

    def __post_init__(self) -> None:
        require_type(self.scope, ReplicaScope)
        require_number(self.revision, 1)
        require_number(self.source_revision)
        require_number(self.privacy_revision)
        require_bytes(self.digest, 32, 32)


class SnapshotOrder(Enum):
    NEWER = "newer"
    DUPLICATE = "duplicate"
    STALE = "stale"
    CONFLICT = "conflict"


def snapshot_order(current: SnapshotIdentity, incoming: SnapshotIdentity) -> SnapshotOrder:
    """Compare only within one exact authority, epoch and replica scope."""
    if current.scope != incoming.scope:
        raise TrustRefusal("snapshot scope mismatch")
    if incoming.revision < current.revision:
        return SnapshotOrder.STALE
    if incoming.revision == current.revision:
        return SnapshotOrder.DUPLICATE if incoming == current else SnapshotOrder.CONFLICT
    if incoming.source_revision < current.source_revision or incoming.privacy_revision < current.privacy_revision:
        return SnapshotOrder.STALE
    return SnapshotOrder.NEWER


@dataclass(frozen=True)
class SnapshotResponse:
    snapshot: SnapshotIdentity
    session_id: UUID
    challenge: UUID
    expires: int
    ciphertext: bytes = field(repr=False)

    def __post_init__(self) -> None:
        require_type(self.snapshot, SnapshotIdentity)
        require_id(self.session_id)
        require_id(self.challenge)
        require_number(self.expires, 1)
        require_bytes(self.ciphertext, 1, MAX_CIPHERTEXT)


@dataclass(frozen=True)
class CleanupDirective:
    device: DeviceRef
    cache_ref: UUID
    revision: int

    def __post_init__(self) -> None:
        require_type(self.device, DeviceRef)
        require_id(self.cache_ref)
        require_number(self.revision, 1)


@dataclass(frozen=True)
class CleanupAcknowledgment:
    directive: CleanupDirective
    proof: bytes = field(repr=False)

    def __post_init__(self) -> None:
        require_type(self.directive, CleanupDirective)
        require_bytes(self.proof, 1, 512)


class CleanupStatus(Enum):
    PENDING = "pending"
    RETRYABLE = "retryable"
    ACKNOWLEDGED = "acknowledged"
    VERIFIED = "verified"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class CleanupDisposition:
    directive: CleanupDirective
    status: CleanupStatus = CleanupStatus.PENDING
