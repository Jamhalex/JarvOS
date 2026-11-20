"""Immutable, non-authorizing records for a local temporal frontier."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
import json
import re

from jarvos.temporal.contract import ClockReading, ClockStatus, TimeUncertainty


VERSION = 1
MAX_SEQUENCE = 2**63 - 1
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_FINGERPRINT = re.compile(r"[0-9a-f]{64}\Z")
_REFERENCE = re.compile(r"[0-9a-f]{32}\Z")


class ContinuityDisposition(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    RECOVERY_PENDING = "recovery-pending"


class ContinuityReason(StrEnum):
    SOURCE_UNAVAILABLE = "source-unavailable"
    WALL_REGRESSION = "wall-regression"
    FORWARD_MOVEMENT = "forward-movement"
    BOOT_CHANGED = "boot-changed"
    ELAPSED_INCONSISTENCY = "elapsed-inconsistency"
    RESTORE_AMBIGUITY = "restore-ambiguity"
    PERSISTENCE_FAILURE = "persistence-failure"


@dataclass(frozen=True)
class InstallationBinding:
    fingerprint: str

    def __post_init__(self):
        if type(self.fingerprint) is not str or _FINGERPRINT.fullmatch(self.fingerprint) is None:
            raise ValueError("Installation binding must be a lowercase SHA-256 digest")


@dataclass(frozen=True)
class FrontierRecord:
    version: int
    installation: InstallationBinding
    accepted_sequence: int
    reading: ClockReading
    disposition: ContinuityDisposition = ContinuityDisposition.ACTIVE
    reason: ContinuityReason | None = None
    recovery_reference: str | None = None

    def __post_init__(self):
        if type(self.version) is not int or self.version != VERSION:
            raise ValueError("Unsupported temporal frontier version")
        if not isinstance(self.installation, InstallationBinding):
            raise ValueError("Installation binding is required")
        if type(self.accepted_sequence) is not int or not 1 <= self.accepted_sequence <= MAX_SEQUENCE:
            raise ValueError("Accepted sequence must be a positive signed 64-bit integer")
        if not isinstance(self.reading, ClockReading) or (
            self.reading.wall_status is not ClockStatus.AVAILABLE
            or self.reading.monotonic_status is not ClockStatus.AVAILABLE
            or self.reading.boot_status is not ClockStatus.AVAILABLE
            or self.reading.uncertainty is not TimeUncertainty.NONE_CLAIMED
        ):
            raise ValueError("Accepted observation must have explicit fixture evidence")
        if not isinstance(self.disposition, ContinuityDisposition):
            raise ValueError("Continuity disposition is required")
        if self.disposition is ContinuityDisposition.ACTIVE:
            if self.reason is not None or self.recovery_reference is not None:
                raise ValueError("Active frontier cannot carry recovery state")
        elif not isinstance(self.reason, ContinuityReason):
            raise ValueError("Suspended frontier requires a typed reason")
        if self.disposition is ContinuityDisposition.RECOVERY_PENDING:
            if type(self.recovery_reference) is not str or _REFERENCE.fullmatch(self.recovery_reference) is None:
                raise ValueError("Pending recovery requires an exact reference")
        elif self.recovery_reference is not None:
            raise ValueError("Only pending recovery may carry a reference")


def _wall_ns(value: datetime) -> int:
    delta = value - _EPOCH
    return ((delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds) * 1000


def encode_frontier(frontier: FrontierRecord) -> str:
    """Encode exact source values without float timestamps or inferred evidence."""
    if not isinstance(frontier, FrontierRecord):
        raise TypeError("FrontierRecord required")
    reading = frontier.reading
    payload = {
        "version": frontier.version,
        "installation_binding": frontier.installation.fingerprint,
        "accepted_sequence": frontier.accepted_sequence,
        "observation": {
            "wall_utc_ns": _wall_ns(reading.observed_at_utc),
            "monotonic_ns": reading.monotonic_ns,
            "suspend_aware_ns": reading.suspend_aware_ns,
            "boot_identity": reading.boot_identity,
            "wall_status": reading.wall_status.value,
            "monotonic_status": reading.monotonic_status.value,
            "suspend_status": reading.suspend_status.value,
            "boot_status": reading.boot_status.value,
            "uncertainty": reading.uncertainty.value,
            "uncertainty_ns": reading.uncertainty_ns,
        },
        "disposition": frontier.disposition.value,
        "reason": frontier.reason.value if frontier.reason is not None else None,
        "recovery_reference": frontier.recovery_reference,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def decode_frontier(payload: str) -> FrontierRecord:
    if type(payload) is not str:
        raise ValueError("Temporal frontier payload must be text")
    try:
        data = json.loads(payload, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid constant")))
        if type(data) is not dict or set(data) != {
            "version", "installation_binding", "accepted_sequence", "observation",
            "disposition", "reason", "recovery_reference",
        }:
            raise ValueError("Unexpected temporal frontier fields")
        observation = data["observation"]
        if type(observation) is not dict or set(observation) != {
            "wall_utc_ns", "monotonic_ns", "suspend_aware_ns", "boot_identity", "wall_status",
            "monotonic_status", "suspend_status", "boot_status", "uncertainty", "uncertainty_ns",
        }:
            raise ValueError("Unexpected observation fields")
        wall_ns = observation["wall_utc_ns"]
        if type(wall_ns) is not int or wall_ns % 1000:
            raise ValueError("Wall observation requires exact microsecond-backed nanoseconds")
        wall = _EPOCH + timedelta(microseconds=wall_ns // 1000)
        reading = ClockReading(
            wall, observation["monotonic_ns"], observation["suspend_aware_ns"],
            observation["boot_identity"], ClockStatus(observation["wall_status"]),
            ClockStatus(observation["monotonic_status"]), ClockStatus(observation["suspend_status"]),
            ClockStatus(observation["boot_status"]), TimeUncertainty(observation["uncertainty"]),
            observation["uncertainty_ns"],
        )
        frontier = FrontierRecord(
            data["version"], InstallationBinding(data["installation_binding"]),
            data["accepted_sequence"], reading, ContinuityDisposition(data["disposition"]),
            ContinuityReason(data["reason"]) if data["reason"] is not None else None,
            data["recovery_reference"],
        )
        if encode_frontier(frontier) != payload:
            raise ValueError("Temporal frontier encoding is not canonical")
        return frontier
    except (TypeError, KeyError, OverflowError, UnicodeError, ValueError) as exc:
        raise ValueError("Temporal frontier payload is invalid") from exc
