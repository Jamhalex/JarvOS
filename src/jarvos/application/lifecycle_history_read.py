"""Read-only contract for the synthetic canonical lifecycle history."""

from dataclasses import dataclass, field
from typing import Protocol, Tuple, runtime_checkable

from jarvos.application.microkernel.contracts import ContractVersion, ServiceContract
from jarvos.domain.events.facts import LifecycleState


@dataclass(frozen=True)
class HistoryRequest:
    token: str = field(repr=False)
    receipt: str = field(repr=False)
    offset: int = 0
    limit: int = 20


@dataclass(frozen=True)
class TransitionView:
    previous: LifecycleState
    current: LifecycleState


@dataclass(frozen=True)
class HistoryPage:
    count: int
    entries: Tuple[TransitionView, ...]
    has_more: bool


@runtime_checkable
class LifecycleHistoryReader(Protocol):
    def read_page(self, request: HistoryRequest) -> HistoryPage:
        ...


LIFECYCLE_HISTORY_READ = ServiceContract[LifecycleHistoryReader](
    "lifecycle.history-read", ContractVersion(1, 0), LifecycleHistoryReader,
)
