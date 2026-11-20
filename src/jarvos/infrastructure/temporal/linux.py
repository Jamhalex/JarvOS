"""Read-only Linux time observations. No persistence or authorization policy."""

from datetime import datetime, timezone
from pathlib import Path
import time

from jarvos.temporal.contract import ClockReading, ClockStatus, TimeUncertainty


class LinuxTemporalSource:
    def observe(self) -> ClockReading:
        wall = monotonic = suspend = boot = None
        wall_status = monotonic_status = suspend_status = boot_status = ClockStatus.UNAVAILABLE
        try:
            wall = datetime.fromtimestamp(time.time(), timezone.utc)
            wall_status = ClockStatus.AVAILABLE
        except (OSError, OverflowError, ValueError):
            pass
        try:
            monotonic = time.monotonic_ns()
            monotonic_status = ClockStatus.AVAILABLE
        except (AttributeError, OSError, OverflowError):
            pass
        clock = getattr(time, "CLOCK_BOOTTIME", None)
        if clock is not None:
            try:
                suspend = time.clock_gettime_ns(clock)
                suspend_status = ClockStatus.AVAILABLE
            except (AttributeError, OSError, OverflowError):
                pass
        try:
            candidate = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
            if candidate:
                boot = candidate
                boot_status = ClockStatus.AVAILABLE
        except (OSError, UnicodeError):
            pass
        return ClockReading(wall, monotonic, suspend, boot, wall_status, monotonic_status,
                            suspend_status, boot_status, TimeUncertainty.UNKNOWN)
