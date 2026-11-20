"""Domain-owned payload shapes for the initial synthetic profile."""

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class LifecycleState(str, Enum):
    INIT = "INIT"
    AUTHORITY_CONFIRMED = "AUTHORITY_CONFIRMED"
    LIMITS_DEFINED = "LIMITS_DEFINED"
    RELATION_MODE_SET = "RELATION_MODE_SET"
    MINIMAL_CORE_ACTIVE = "MINIMAL_CORE_ACTIVE"
    OPERATIONAL = "OPERATIONAL"
    PAUSED = "PAUSED"
    REVOKED = "REVOKED"
    ERROR_SAFE = "ERROR_SAFE"


def validate_revision(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("expected positive revision")


@dataclass(frozen=True)
class TransitionApplied:
    previous: LifecycleState
    current: LifecycleState
    source_revision: int

    def __post_init__(self) -> None:
        if type(self.previous) is not LifecycleState or type(self.current) is not LifecycleState:
            raise ValueError("expected lifecycle states")
        if self.previous == self.current:
            raise ValueError("expected a change of lifecycle state")
        validate_revision(self.source_revision)


@dataclass(frozen=True)
class SuppressionRecorded:
    # Record IDs are resolved only within the envelope's exact context.
    version_ref: UUID
    frontier_revision: int

    def __post_init__(self) -> None:
        if type(self.version_ref) is not UUID or not self.version_ref.int:
            raise ValueError("expected opaque version reference")
        validate_revision(self.frontier_revision)


@dataclass(frozen=True)
class SuppressionRecordedV2:
    version_ref: UUID
    privacy_revision: int

    def __post_init__(self) -> None:
        SuppressionRecorded(self.version_ref, self.privacy_revision)
