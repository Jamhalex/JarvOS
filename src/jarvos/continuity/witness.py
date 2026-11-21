"""Versioned evidence records for a separately held installation witness."""

from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
import json
import re
from typing import Protocol

from jarvos.temporal.frontier import InstallationBinding


VERSION = 1
MAX_SEQUENCE = 2**63 - 1
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _digest(value: str, label: str) -> None:
    if type(value) is not str or _DIGEST.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")


class WitnessPurpose(StrEnum):
    STORAGE_CONTINUITY = "storage-continuity"


class WitnessDisposition(StrEnum):
    UNINITIALIZED = "uninitialized"
    FINALIZED = "finalized"
    PREPARED = "prepared"
    RETIRED = "retired"
    UNAVAILABLE = "unavailable"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True, slots=True)
class WitnessIdentity:
    version: int
    installation: InstallationBinding
    witness_id: str
    purpose: WitnessPurpose
    generation: int
    key_fingerprint: str

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != VERSION:
            raise ValueError("Unsupported witness identity version")
        if type(self.installation) is not InstallationBinding:
            raise ValueError("Exact installation binding required")
        _digest(self.witness_id, "Witness ID")
        if type(self.purpose) is not WitnessPurpose or self.purpose is not WitnessPurpose.STORAGE_CONTINUITY:
            raise ValueError("Storage-continuity key purpose required")
        if type(self.generation) is not int or not 1 <= self.generation <= MAX_SEQUENCE:
            raise ValueError("Positive witness key generation required")
        _digest(self.key_fingerprint, "Witness key fingerprint")


@dataclass(frozen=True, slots=True)
class StorageCommitment:
    version: int
    witness: WitnessIdentity
    sequence: int
    previous_state_ref: str | None
    previous_commitment_ref: str | None
    state_ref: str
    temporal_frontier_ref: str
    canonical_denial_ref: str
    privacy_ref: str

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != VERSION:
            raise ValueError("Unsupported commitment version")
        if type(self.witness) is not WitnessIdentity:
            raise ValueError("Exact witness identity required")
        if type(self.sequence) is not int or not 0 <= self.sequence <= MAX_SEQUENCE:
            raise ValueError("Invalid commitment sequence")
        if self.sequence == 0:
            if self.previous_state_ref is not None or self.previous_commitment_ref is not None:
                raise ValueError("Initial commitment has no predecessor")
        else:
            _digest(self.previous_state_ref, "Previous state reference")
            _digest(self.previous_commitment_ref, "Previous commitment reference")
        for label in ("state_ref", "temporal_frontier_ref", "canonical_denial_ref", "privacy_ref"):
            _digest(getattr(self, label), label)


@dataclass(frozen=True, slots=True)
class WitnessPreparation:
    version: int
    previous: StorageCommitment
    candidate: StorageCommitment

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != VERSION:
            raise ValueError("Unsupported preparation version")
        if type(self.previous) is not StorageCommitment or type(self.candidate) is not StorageCommitment:
            raise ValueError("Exact previous and candidate commitments required")
        if (self.previous.witness != self.candidate.witness
                or self.previous.sequence >= MAX_SEQUENCE
                or self.candidate.sequence != self.previous.sequence + 1
                or self.candidate.previous_state_ref != self.previous.state_ref
                or self.candidate.previous_commitment_ref != commitment_ref(self.previous)):
            raise ValueError("Preparation must advance one exact installation commitment")


@dataclass(frozen=True, slots=True)
class WitnessInspection:
    disposition: WitnessDisposition
    committed: StorageCommitment | None = None
    prepared: WitnessPreparation | None = None
    version: int = VERSION

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != VERSION:
            raise ValueError("Unsupported witness inspection version")
        if type(self.disposition) is not WitnessDisposition:
            raise ValueError("Typed witness disposition required")
        if self.disposition in {WitnessDisposition.UNINITIALIZED, WitnessDisposition.UNAVAILABLE,
                                WitnessDisposition.UNCERTAIN}:
            if self.committed is not None or self.prepared is not None:
                raise ValueError("Unavailable evidence cannot expose a trusted commitment")
        elif type(self.committed) is not StorageCommitment:
            raise ValueError("Committed witness evidence required")
        if self.disposition is WitnessDisposition.PREPARED:
            if type(self.prepared) is not WitnessPreparation or self.prepared.previous != self.committed:
                raise ValueError("Preparation must retain the last finalized commitment")
        elif self.prepared is not None:
            raise ValueError("Only prepared state carries a candidate")


@dataclass(frozen=True, slots=True)
class WitnessAcknowledgment:
    disposition: WitnessDisposition
    commitment_ref: str
    sequence: int
    authenticator: str
    version: int = VERSION

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != VERSION:
            raise ValueError("Unsupported witness acknowledgment version")
        if type(self.disposition) is not WitnessDisposition or self.disposition not in {
            WitnessDisposition.PREPARED, WitnessDisposition.FINALIZED,
        }:
            raise ValueError("Only preparation or finalization can be acknowledged")
        _digest(self.commitment_ref, "Commitment reference")
        if type(self.sequence) is not int or not 0 <= self.sequence <= MAX_SEQUENCE:
            raise ValueError("Invalid acknowledged sequence")
        _digest(self.authenticator, "Acknowledgment authenticator")


def _identity_data(value: WitnessIdentity) -> dict:
    return {"version": value.version, "installation_binding": value.installation.fingerprint,
            "witness_id": value.witness_id, "purpose": value.purpose.value,
            "generation": value.generation, "key_fingerprint": value.key_fingerprint}


def _commitment_data(value: StorageCommitment) -> dict:
    return {"version": value.version, "witness": _identity_data(value.witness),
            "sequence": value.sequence, "previous_state_ref": value.previous_state_ref,
            "previous_commitment_ref": value.previous_commitment_ref,
            "state_ref": value.state_ref, "temporal_frontier_ref": value.temporal_frontier_ref,
            "canonical_denial_ref": value.canonical_denial_ref, "privacy_ref": value.privacy_ref}


def _preparation_data(value: WitnessPreparation) -> dict:
    return {"version": value.version, "previous": _commitment_data(value.previous),
            "candidate": _commitment_data(value.candidate)}


def _canonical(data: dict) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def encode_identity(value: WitnessIdentity) -> str:
    if type(value) is not WitnessIdentity:
        raise TypeError("WitnessIdentity required")
    return _canonical(_identity_data(value))


def encode_commitment(value: StorageCommitment) -> str:
    if type(value) is not StorageCommitment:
        raise TypeError("StorageCommitment required")
    return _canonical(_commitment_data(value))


def commitment_ref(value: StorageCommitment) -> str:
    return sha256(encode_commitment(value).encode("ascii")).hexdigest()


def encode_preparation(value: WitnessPreparation) -> str:
    if type(value) is not WitnessPreparation:
        raise TypeError("WitnessPreparation required")
    return _canonical(_preparation_data(value))


def encode_inspection(value: WitnessInspection) -> str:
    if type(value) is not WitnessInspection:
        raise TypeError("WitnessInspection required")
    return _canonical({"version": value.version, "disposition": value.disposition.value,
                       "committed": _commitment_data(value.committed) if value.committed else None,
                       "prepared": _preparation_data(value.prepared) if value.prepared else None})


def encode_acknowledgment(value: WitnessAcknowledgment) -> str:
    if type(value) is not WitnessAcknowledgment:
        raise TypeError("WitnessAcknowledgment required")
    return _canonical({"version": value.version, "disposition": value.disposition.value,
                       "commitment_ref": value.commitment_ref,
                       "sequence": value.sequence, "authenticator": value.authenticator})


def _unique_pairs(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate witness field")
    return data


def _load(encoded: str) -> dict:
    if type(encoded) is not str or len(encoded) > 8192:
        raise ValueError("Bounded witness JSON required")
    try:
        data = json.loads(encoded, object_pairs_hook=_unique_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON constant")))
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid witness JSON") from exc
    if type(data) is not dict:
        raise ValueError("Witness object required")
    return data


def _fields(data, names):
    if type(data) is not dict or set(data) != set(names):
        raise ValueError("Unexpected witness fields")


def _parse_identity(data):
    _fields(data, {"version", "installation_binding", "witness_id", "purpose", "generation", "key_fingerprint"})
    return WitnessIdentity(data["version"], InstallationBinding(data["installation_binding"]),
                           data["witness_id"], WitnessPurpose(data["purpose"]), data["generation"],
                           data["key_fingerprint"])


def _parse_commitment(data):
    _fields(data, {"version", "witness", "sequence", "previous_state_ref", "state_ref",
                   "previous_commitment_ref", "temporal_frontier_ref", "canonical_denial_ref", "privacy_ref"})
    return StorageCommitment(data["version"], _parse_identity(data["witness"]), data["sequence"],
                             data["previous_state_ref"], data["previous_commitment_ref"],
                             data["state_ref"], data["temporal_frontier_ref"],
                             data["canonical_denial_ref"], data["privacy_ref"])


def _parse_preparation(data):
    _fields(data, {"version", "previous", "candidate"})
    return WitnessPreparation(data["version"], _parse_commitment(data["previous"]),
                              _parse_commitment(data["candidate"]))


def decode_identity(encoded: str) -> WitnessIdentity:
    return _parse_identity(_load(encoded))


def decode_commitment(encoded: str) -> StorageCommitment:
    return _parse_commitment(_load(encoded))


def decode_preparation(encoded: str) -> WitnessPreparation:
    return _parse_preparation(_load(encoded))


def decode_inspection(encoded: str) -> WitnessInspection:
    data = _load(encoded)
    _fields(data, {"version", "disposition", "committed", "prepared"})
    return WitnessInspection(WitnessDisposition(data["disposition"]),
                             _parse_commitment(data["committed"]) if data["committed"] is not None else None,
                             _parse_preparation(data["prepared"]) if data["prepared"] is not None else None,
                             data["version"])


def decode_acknowledgment(encoded: str) -> WitnessAcknowledgment:
    data = _load(encoded)
    _fields(data, {"version", "disposition", "commitment_ref", "sequence", "authenticator"})
    return WitnessAcknowledgment(WitnessDisposition(data["disposition"]), data["commitment_ref"],
                                 data["sequence"], data["authenticator"], data["version"])


class WitnessUnavailable(OSError):
    """No trustworthy witness response is available."""


class WitnessUncertain(OSError):
    """The witness may have changed but cannot confirm an exact outcome."""


class WitnessConflict(PermissionError):
    """Exact commitment, identity or sequence differs from the witness."""


class StorageContinuityWitness(Protocol):
    def initialize(self, initial: StorageCommitment) -> WitnessAcknowledgment: ...
    def inspect(self) -> WitnessInspection: ...
    def prepare(self, transition: WitnessPreparation) -> WitnessAcknowledgment: ...
    def finalize(self, transition: WitnessPreparation) -> WitnessAcknowledgment: ...
    def verify_acknowledgment(self, acknowledgment: WitnessAcknowledgment,
                              expected: StorageCommitment) -> None: ...
