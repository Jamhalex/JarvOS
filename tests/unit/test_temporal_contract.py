from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone

import pytest

from jarvos.temporal import (ClockReading, ClockStatus, DeterministicTimeSource,
                             TimeClassification, TimeUncertainty, assess)


def reading(seconds, mono, *, suspend=None, boot="boot-a", uncertainty=TimeUncertainty.NONE_CLAIMED,
            bound=None, wall_status=ClockStatus.AVAILABLE, mono_status=ClockStatus.AVAILABLE,
            suspend_status=None, boot_status=None):
    if suspend_status is None:
        suspend_status = ClockStatus.AVAILABLE if suspend is not None else ClockStatus.UNAVAILABLE
    if boot_status is None:
        boot_status = ClockStatus.AVAILABLE if boot is not None else ClockStatus.UNAVAILABLE
    wall = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds) if wall_status is ClockStatus.AVAILABLE else None
    return ClockReading(wall, mono if mono_status is ClockStatus.AVAILABLE else None, suspend, boot,
                        wall_status, mono_status, suspend_status, boot_status, uncertainty, bound)


def test_observation_is_immutable_and_source_is_repeatable():
    item = reading(1, 1_000_000_000)
    source = DeterministicTimeSource([item, item])
    assert source.observe() == source.observe() == item
    with pytest.raises(FrozenInstanceError):
        item.monotonic_ns = 0
    with pytest.raises(RuntimeError, match="remain"):
        source.observe()


@pytest.mark.parametrize("kwargs", [
    {"wall_status": ClockStatus.UNAVAILABLE, "wall_value": datetime(2026, 1, 1, tzinfo=timezone.utc)},
    {"mono_status": ClockStatus.UNAVAILABLE, "mono_value": 0},
    {"uncertainty": TimeUncertainty.ESTIMATED},
    {"uncertainty": TimeUncertainty.NONE_CLAIMED, "bound": 1},
    {"boot": "", "boot_status": ClockStatus.AVAILABLE},
])
def test_inconsistent_value_and_status_pairs_refuse(kwargs):
    with pytest.raises(ValueError):
        ClockReading(
            kwargs.get("wall_value", datetime(2026, 1, 1, tzinfo=timezone.utc)),
            kwargs.get("mono_value", 0),
            None, kwargs.get("boot"),
            kwargs.get("wall_status", ClockStatus.AVAILABLE),
            kwargs.get("mono_status", ClockStatus.AVAILABLE),
            ClockStatus.UNAVAILABLE,
            kwargs.get("boot_status", ClockStatus.UNAVAILABLE),
            kwargs.get("uncertainty", TimeUncertainty.NONE_CLAIMED),
            kwargs.get("bound"),
        )


@pytest.mark.parametrize("value", [-1, 1.5, True])
def test_elapsed_units_are_nonnegative_integer_nanoseconds(value):
    with pytest.raises(ValueError):
        ClockReading(datetime.now(timezone.utc), value, None, None, ClockStatus.AVAILABLE,
                     ClockStatus.AVAILABLE, ClockStatus.UNAVAILABLE, ClockStatus.UNAVAILABLE,
                     TimeUncertainty.UNKNOWN)


def test_naive_or_non_utc_wall_observations_refuse():
    for instant in (datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1)))):
        with pytest.raises(ValueError, match="UTC"):
            ClockReading(instant, 0, None, None, ClockStatus.AVAILABLE, ClockStatus.AVAILABLE,
                         ClockStatus.UNAVAILABLE, ClockStatus.UNAVAILABLE, TimeUncertainty.UNKNOWN)


def test_consistent_elapsed_progression():
    assert assess(reading(0, 100), reading(1, 1_000_000_100)).classification is TimeClassification.CONSISTENT


def test_wall_regression_and_unexpected_forward_movement():
    assert assess(reading(2, 2_000_000_000), reading(1, 3_000_000_000)).classification is TimeClassification.WALL_REGRESSION
    assert assess(reading(1, 1_000_000_000), reading(20, 2_000_000_000)).classification is TimeClassification.FORWARD_MOVEMENT


def test_unavailable_clock_evidence_is_explicit():
    missing = reading(0, 0, wall_status=ClockStatus.UNAVAILABLE)
    assert missing.observed_at_utc is None
    assert assess(reading(0, 0), missing).classification is TimeClassification.MISSING_OBSERVATION


def test_suspend_aware_time_classifies_simulated_suspend_without_tolerance():
    before = reading(0, 0, suspend=0)
    after = reading(11, 1_000_000_000, suspend=11_000_000_000)
    assert assess(before, after).classification is TimeClassification.CONSISTENT
    assert assess(before, after).suspend_aware_delta_ns == 11_000_000_000


def test_boot_change_missing_pair_and_uncertainty_are_distinct():
    assert assess(reading(0, 0, boot="boot-a"), reading(1, 1, boot="boot-b")).classification is TimeClassification.BOOT_CHANGED
    assert assess(None, reading(1, 1)).classification is TimeClassification.INITIAL
    assert assess(None, None).classification is TimeClassification.MISSING_OBSERVATION
    uncertain = reading(1, 1, uncertainty=TimeUncertainty.ESTIMATED, bound=5)
    assert assess(reading(0, 0), uncertain).classification is TimeClassification.UNCERTAIN


def test_elapsed_inconsistency_and_forward_movement_have_no_default_tolerance():
    before = reading(0, 2_000_000_000, suspend=2_000_000_000)
    after = reading(1, 1_000_000_000, suspend=1_000_000_000)
    assert assess(before, after).classification is TimeClassification.ELAPSED_INCONSISTENCY
    forward = assess(reading(0, 0), reading(3, 1_000_000_000))
    assert forward.classification is TimeClassification.FORWARD_MOVEMENT
    assert forward.wall_delta_ns == 3_000_000_000
