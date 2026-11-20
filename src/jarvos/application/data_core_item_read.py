"""Versioned port for one governed exact Data Core item read."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Protocol, Tuple, runtime_checkable

from jarvos.application.microkernel.contracts import ContractVersion, ServiceContract


@dataclass(frozen=True)
class ItemReadRequest:
    record_id: str
    authorization: Optional[str] = field(repr=False)
    receipt: Optional[str] = field(repr=False)


# Preserve the existing response, including its status, payload and audit ID.
ItemReadResponse = Tuple[int, Dict[str, Any]]


@runtime_checkable
class ExactItemReader(Protocol):
    def read_item(self, request: ItemReadRequest) -> ItemReadResponse:
        ...


EXACT_ITEM_READ = ServiceContract[ExactItemReader](
    "data-core.item-read", ContractVersion(1, 0), ExactItemReader,
)
