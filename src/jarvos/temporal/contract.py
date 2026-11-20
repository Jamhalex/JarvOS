"""Immutable temporal evidence and pure comparison rules."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from contextvars import ContextVar
from typing import Protocol


class ClockStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class TimeUncertainty(StrEnum):
    NONE_CLAIMED = "none-claimed"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class TimeClassification(StrEnum):
    INITIAL = "initial"
    CONSISTENT = "consistent"
    WALL_REGRESSION = "wall-regression"
    FORWARD_MOVEMENT = "unexpected-forward-movement"
    MISSING_OBSERVATION = "missing-observation"
    BOOT_CHANGED = "boot-identity-changed"
    ELAPSED_INCONSISTENCY = "elapsed-time-inconsistency"
    UNCERTAIN = "uncertain-evidence"


@dataclass(frozen=True)
class ClockReading:
    observed_at_utc: datetime | None
    monotonic_ns: int | None
    suspend_aware_ns: int | None
    boot_identity: str | None
    wall_status: ClockStatus
    monotonic_status: ClockStatus
    suspend_status: ClockStatus
    boot_status: ClockStatus
    uncertainty: TimeUncertainty
    uncertainty_ns: int | None = None

    def __post_init__(self):
        if self.observed_at_utc is not None and (
            self.observed_at_utc.tzinfo is None or self.observed_at_utc.utcoffset() is None
            or self.observed_at_utc.utcoffset().total_seconds() != 0
        ):
            raise ValueError("Wall observation must be timezone-aware UTC")
        if self.monotonic_ns is not None and (type(self.monotonic_ns) is not int or self.monotonic_ns < 0):
            raise ValueError("Monotonic observation must be nonnegative integer nanoseconds")
        if self.suspend_aware_ns is not None and (
            type(self.suspend_aware_ns) is not int or self.suspend_aware_ns < 0
        ):
            raise ValueError("Suspend-aware observation must be nonnegative integer nanoseconds")
        if self.boot_identity is not None and (type(self.boot_identity) is not str or not self.boot_identity):
            raise ValueError("Boot identity must be a nonempty opaque string")
        if type(self.uncertainty_ns) is not int and self.uncertainty_ns is not None:
            raise ValueError("Uncertainty must be integer nanoseconds")
        if self.uncertainty_ns is not None and self.uncertainty_ns < 0:
            raise ValueError("Uncertainty cannot be negative")
        self._check_pair(self.wall_status, self.observed_at_utc, "wall")
        self._check_pair(self.monotonic_status, self.monotonic_ns, "monotonic")
        self._check_pair(self.suspend_status, self.suspend_aware_ns, "suspend")
        self._check_pair(self.boot_status, self.boot_identity, "boot")
        if self.uncertainty is TimeUncertainty.ESTIMATED and self.uncertainty_ns is None:
            raise ValueError("Estimated uncertainty requires a bound")
        if self.uncertainty is not TimeUncertainty.ESTIMATED and self.uncertainty_ns is not None:
            raise ValueError("Only estimated uncertainty may carry a bound")

    @staticmethod
    def _check_pair(status, value, name):
        if not isinstance(status, ClockStatus):
            raise ValueError(f"{name} status must be explicit")
        if (status is ClockStatus.AVAILABLE) != (value is not None):
            raise ValueError("Available clock evidence must have a value and unavailable evidence must not")


class TemporalSource(Protocol):
    def observe(self) -> ClockReading:
        """Return one immutable observation. This method never authorizes an operation."""


_active_context: ContextVar["TransactionTemporalContext | None"] = ContextVar(
    "jarvos_transaction_temporal_context", default=None
)


class TransactionTemporalContext:
    """Observation owner for exactly one admitted transaction."""

    __slots__ = ("_source", "_reading", "_token", "_active", "_used")

    def __init__(self, source: TemporalSource):
        self._source = source
        self._reading: ClockReading | None = None
        self._token = None
        self._active = False
        self._used = False

    def __enter__(self):
        if self._used:
            raise RuntimeError("Temporal context cannot be reused")
        if _active_context.get() is not None:
            raise RuntimeError("A transaction temporal context is already active")
        self._token = _active_context.set(self)
        self._active = True
        self._used = True
        try:
            self._reading = self._source.observe()
            if not isinstance(self._reading, ClockReading):
                raise TypeError("Temporal source must return ClockReading")
        except BaseException:
            self._clear()
            raise
        return self

    def _clear(self):
        if self._token is not None:
            _active_context.reset(self._token)
        self._token = None
        self._reading = None
        self._active = False

    def __exit__(self, exc_type, exc, traceback):
        self._clear()

    @property
    def reading(self) -> ClockReading:
        if not self._active or self._reading is None:
            raise RuntimeError("No active transaction temporal observation")
        return self._reading

    def refresh(self) -> ClockReading:
        if not self._active:
            raise RuntimeError("Cannot refresh an inactive transaction context")
        reading = self._source.observe()
        if not isinstance(reading, ClockReading):
            raise TypeError("Temporal source must return ClockReading")
        self._reading = reading
        return reading


def current_transaction_time() -> TransactionTemporalContext:
    context = _active_context.get()
    if context is None or not context._active:
        raise RuntimeError("No transaction temporal context is active")
    return context


@dataclass(frozen=True)
class TimeAssessment:
    classification: TimeClassification
    wall_delta_ns: int | None
    monotonic_delta_ns: int | None
    suspend_aware_delta_ns: int | None
    uncertainty_ns: int | None


def assess(previous: ClockReading | None, current: ClockReading | None) -> TimeAssessment:
    """Compare observations without choosing a drift tolerance or granting authority."""
    if current is None:
        return TimeAssessment(TimeClassification.MISSING_OBSERVATION, None, None, None, None)
    if previous is None:
        classification = (TimeClassification.UNCERTAIN if current.uncertainty is not TimeUncertainty.NONE_CLAIMED
                          or ClockStatus.UNAVAILABLE in (current.wall_status, current.monotonic_status)
                          else TimeClassification.INITIAL)
        return TimeAssessment(classification, None, None, None, current.uncertainty_ns)
    if ClockStatus.UNAVAILABLE in (previous.wall_status, current.wall_status,
                                   previous.monotonic_status, current.monotonic_status):
        return TimeAssessment(TimeClassification.MISSING_OBSERVATION, None, None, None, None)
    bounds = [v for v in (previous.uncertainty_ns, current.uncertainty_ns) if v is not None]
    uncertainty = max(bounds) if bounds else None
    if (previous.uncertainty is not TimeUncertainty.NONE_CLAIMED
            or current.uncertainty is not TimeUncertainty.NONE_CLAIMED):
        return TimeAssessment(TimeClassification.UNCERTAIN, None, None, None, uncertainty)
    if previous.boot_status is ClockStatus.UNAVAILABLE or current.boot_status is ClockStatus.UNAVAILABLE:
        return TimeAssessment(TimeClassification.MISSING_OBSERVATION, None, None, None, uncertainty)
    if previous.boot_identity != current.boot_identity:
        return TimeAssessment(TimeClassification.BOOT_CHANGED, None, None, None, uncertainty)
    wall_delta = int((current.observed_at_utc - previous.observed_at_utc).total_seconds() * 1_000_000_000)
    monotonic_delta = current.monotonic_ns - previous.monotonic_ns
    suspend_delta = None
    if (previous.suspend_aware_ns is not None and current.suspend_aware_ns is not None
            and previous.suspend_status is ClockStatus.AVAILABLE
            and current.suspend_status is ClockStatus.AVAILABLE):
        suspend_delta = current.suspend_aware_ns - previous.suspend_aware_ns
    if wall_delta < 0:
        classification = TimeClassification.WALL_REGRESSION
    elif monotonic_delta < 0 or (suspend_delta is not None and suspend_delta < 0):
        classification = TimeClassification.ELAPSED_INCONSISTENCY
    elif suspend_delta is not None and suspend_delta >= monotonic_delta:
        classification = TimeClassification.CONSISTENT
    elif wall_delta > monotonic_delta:
        classification = TimeClassification.FORWARD_MOVEMENT
    else:
        classification = TimeClassification.CONSISTENT
    return TimeAssessment(classification, wall_delta, monotonic_delta, suspend_delta, uncertainty)
