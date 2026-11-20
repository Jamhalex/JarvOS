"""Deterministic valid time and recording positions supplied by the caller."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class Match(str, Enum):
    NONE = "none"
    POSSIBLE = "possible"
    DEFINITE = "definite"


def utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("An aware datetime is required")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Recorded:
    at: datetime
    sequence: int

    def __post_init__(self):
        object.__setattr__(self, "at", utc(self.at))
        if type(self.sequence) is not int or self.sequence < 1:
            raise ValueError("Recording sequence must be a positive integer")


@dataclass(frozen=True)
class TimeBoundary:
    kind: str
    earliest: Optional[datetime] = None
    latest: Optional[datetime] = None

    def __post_init__(self):
        if self.kind in ("unbounded", "unknown"):
            if self.earliest is not None or self.latest is not None:
                raise ValueError("Open and unknown boundaries have no timestamps")
        elif self.kind in ("exact", "approximate"):
            earliest, latest = utc(self.earliest), utc(self.latest)
            if earliest > latest or (earliest == latest) != (self.kind == "exact"):
                raise ValueError("Invalid time boundary range")
            object.__setattr__(self, "earliest", earliest)
            object.__setattr__(self, "latest", latest)
        else:
            raise ValueError("Unknown boundary kind")

    @classmethod
    def exact(cls, instant: datetime) -> "TimeBoundary":
        return cls("exact", instant, instant)


def _before(start, end):
    """Compare interval bounds where None denotes the open edge on either side."""
    return start is None or end is None or start < end


def _contains(start, end, instant):
    return (start is None or start <= instant) and (end is None or instant < end)


@dataclass(frozen=True)
class ValidTime:
    kind: str
    start: Optional[TimeBoundary] = None
    end: Optional[TimeBoundary] = None

    def __post_init__(self):
        if self.kind == "unknown" and self.start is None and self.end is None:
            return
        if self.kind == "point" and isinstance(self.start, TimeBoundary) and self.end is None:
            if self.start.kind != "unbounded":
                return
        if self.kind == "interval" and isinstance(self.start, TimeBoundary) and isinstance(self.end, TimeBoundary):
            if _before(self.start.earliest, self.end.latest):
                return
        raise ValueError("Invalid valid-time shape or empty interval")

    def at(self, instant: datetime) -> Match:
        return self.overlap(ValidTime("point", TimeBoundary.exact(instant)))

    def precedes(self, other: "ValidTime") -> bool:
        """Return true when every possible occurrence ends before the other begins."""
        end = self.end if self.kind == "interval" else self.start
        start = other.start
        if end is None or start is None or end.latest is None or start.earliest is None:
            return False
        if self.kind == "point":
            return end.latest < start.earliest
        return end.latest <= start.earliest

    def _guaranteed_interval(self):
        if self.start.kind == "unknown" or self.end.kind == "unknown":
            return None
        start, end = self.start.latest, self.end.earliest
        return (start, end) if _before(start, end) else None

    def overlap(self, other: "ValidTime") -> Match:
        if self.kind == "unknown" or other.kind == "unknown":
            return Match.POSSIBLE
        if self.kind == other.kind == "point":
            left, right = self.start, other.start
            if left.kind == "unknown" or right.kind == "unknown":
                return Match.POSSIBLE
            if left.latest < right.earliest or right.latest < left.earliest:
                return Match.NONE
            return Match.DEFINITE if left.kind == right.kind == "exact" else Match.POSSIBLE
        if self.kind == "point":
            return other.overlap(self)
        if other.kind == "point":
            point = other.start
            if point.kind == "unknown":
                return Match.POSSIBLE
            if ((self.start.earliest is not None and point.latest < self.start.earliest)
                    or not _before(point.earliest, self.end.latest)):
                return Match.NONE
            core = self._guaranteed_interval()
            if core and all(_contains(*core, instant) for instant in (point.earliest, point.latest)):
                return Match.DEFINITE
            return Match.POSSIBLE
        if not (_before(self.start.earliest, other.end.latest) and _before(other.start.earliest, self.end.latest)):
            return Match.NONE
        # All possible starts precede the other interval's earliest possible end.
        # An unknown inward bound cannot establish guaranteed overlap.
        if ("unknown" not in (self.start.kind, self.end.kind, other.start.kind, other.end.kind)
                and _before(self.start.latest, other.end.earliest)
                and _before(other.start.latest, self.end.earliest)):
            return Match.DEFINITE
        return Match.POSSIBLE
