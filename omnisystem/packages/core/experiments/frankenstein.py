"""Runtime flags and helpers for the Frankenstein experiment."""

import os
from typing import Dict

from omnisystem.packages.core.consent_audit import log_audit


EXPERIMENT_NAME = "frankenstein"


def is_frankenstein_mode() -> bool:
    """Return True when the experiment flag enables Frankenstein mode."""
    return os.environ.get("OMNISYSTEM_EXPERIMENT", "").strip().lower() == EXPERIMENT_NAME


def kill_switch_engaged() -> bool:
    """Return True when the kill switch environment flag is enabled."""
    value = os.environ.get("OMNISYSTEM_KILL_SWITCH", "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def flag_snapshot() -> Dict[str, object]:
    """Return a snapshot of experiment-related runtime flags."""
    return {
        "experiment": os.environ.get("OMNISYSTEM_EXPERIMENT", ""),
        "frankenstein_mode": is_frankenstein_mode(),
        "kill_switch": kill_switch_engaged(),
    }


def log_experiment_flags(source: str = "runtime") -> str:
    """Log the experiment flags at startup and return the audit id."""
    payload = {"source": source, **flag_snapshot()}
    return log_audit(
        what="EXPERIMENT_FLAGS",
        why="runtime flags",
        data_used=payload,
        decision="ALLOW",
        confidence=1.0,
    )
