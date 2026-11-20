"""Persistence contracts owned by governance."""

from dataclasses import dataclass
from typing import Callable, ContextManager, Protocol


class ConsentStore(Protocol):
    def get(self, consent_id: str) -> dict: ...
    def grant(self, purpose: str, scope: str, retention: str, source: str) -> str: ...
    def revoke(self, consent_id: str) -> bool: ...


class EvidenceMapStore(Protocol):
    def load(self) -> dict: ...
    def save(self, records: dict) -> None: ...


@dataclass(frozen=True)
class AuditJournal:
    append: Callable[..., str]
    tail: Callable[[int], list]


@dataclass(frozen=True)
class LifecycleStore:
    transaction: Callable[[], ContextManager]
    commit: Callable[[dict, dict], None]
    read: Callable[[], dict]


@dataclass(frozen=True)
class ConsentLedger:
    get: Callable[[str], dict]
    grant: Callable[[str, str, str, str], str]
    revoke: Callable[[str], bool]


class ExecutionClaims(Protocol):
    """Storage contract for the proposed cutover, without an active implementation."""

    def reserve(self, decision_id: str, fingerprint: str, lifecycle_revision: int) -> bool: ...
    def report(self, decision_id: str, outcome: str) -> None: ...
