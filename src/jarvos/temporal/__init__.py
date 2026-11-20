"""Typed observations of local time sources, independent of authorization."""

from .contract import ClockReading, ClockStatus, TimeAssessment, TimeClassification, assess
from .contract import TemporalSource, TimeUncertainty
from .testing import DeterministicTimeSource

__all__ = ["ClockReading", "ClockStatus", "DeterministicTimeSource", "TemporalSource",
           "TimeAssessment", "TimeClassification", "TimeUncertainty", "assess"]
