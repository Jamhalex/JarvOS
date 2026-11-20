"""Inward contracts for generation-scoped ontology keys."""

from dataclasses import dataclass, field
from typing import Callable, Protocol


@dataclass(frozen=True)
class KeyMaterial:
    dataset: str
    generation: int
    encryption_key: bytes = field(repr=False)
    index_key: bytes = field(repr=False)


class KeyProvider(Protocol):
    """Material is selected by authenticated database custody, never by provider recency."""

    def provision(self, dataset: str) -> KeyMaterial: ...

    def load(self, dataset: str, generation: int) -> KeyMaterial: ...

    def stage_rotation(self, current: KeyMaterial) -> KeyMaterial: ...

    def recover(self, dataset: str, generation: int, capsule: bytes, recovery_key: bytes,
                verify: Callable[[KeyMaterial], None]) -> None: ...
