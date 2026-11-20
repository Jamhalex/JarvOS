"""Deterministic temporal source for tests and synthetic fixtures."""

from collections.abc import Iterable

from .contract import ClockReading, TemporalSource


class DeterministicTimeSource(TemporalSource):
    def __init__(self, readings: Iterable[ClockReading]):
        self._readings = tuple(readings)
        self._index = 0

    def observe(self) -> ClockReading:
        if self._index >= len(self._readings):
            raise RuntimeError("No synthetic clock observations remain")
        reading = self._readings[self._index]
        self._index += 1
        return reading
