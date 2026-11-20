"""Replaceable local rollback-witness contract."""

from dataclasses import dataclass
from typing import Optional, Protocol


@dataclass(frozen=True)
class Commitment:
    dataset: str
    generation: int
    root: str


@dataclass(frozen=True)
class Preparation:
    previous: Commitment
    candidate: Commitment
    rotation_only: bool = False


@dataclass(frozen=True)
class WitnessState:
    committed: Commitment
    prepared: Optional[Preparation] = None


class RollbackWitness(Protocol):
    """Implementations protect state independently of the SQLite restore set."""

    def inspect(self) -> WitnessState: ...

    def initialize(self, initial: Commitment) -> None: ...

    def prepare(self, transition: Preparation) -> None: ...

    def finalize(self, transition: Preparation) -> None: ...

    def abort_rotation(self, transition: Preparation) -> None:
        """Advance to the candidate number with the verified unchanged parent root."""
        ...
