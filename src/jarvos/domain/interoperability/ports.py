"""Transport, time and custody boundaries for the pure transition model."""

from enum import Enum
from typing import Protocol, Union
from uuid import UUID

from .contracts import (
    AuthorityIdentity,
    CleanupAcknowledgment,
    DeviceIdentity,
    DeviceRef,
    DeviceSession,
    PairingOffer,
    PairingResponse,
    ReadGrant,
    ReadRequest,
)


class Clock(Protocol):
    def __call__(self) -> int:
        """Return time in integer seconds in the authority's clock domain."""
        ...


class Transport(Protocol):
    def send(self, frame: bytes) -> None:
        """Send one bounded frame on an explicitly selected exchange."""
        ...

    def receive(self) -> bytes:
        """Receive one bounded frame on the selected exchange."""
        ...


class OwnerAction(Enum):
    OPEN_PAIRING = "open_pairing"
    COMPLETE_PAIRING = "complete_pairing"
    CANCEL_PAIRING = "cancel_pairing"
    ISSUE_GRANT = "issue_grant"
    WITHDRAW = "withdraw"
    RETIRE = "retire"
    CLOSE = "close"


OwnerTarget = Union[PairingOffer, PairingResponse, ReadGrant, DeviceRef, UUID, AuthorityIdentity]


class OwnerVerifier(Protocol):
    def approves(
        self, proof: bytes, authority: AuthorityIdentity, action: OwnerAction, target: OwnerTarget,
    ) -> bool:
        """Verify local owner presence and exact approval, outside companion messages."""
        ...


class DeviceCustody(Protocol):
    def verifies_pairing(self, offer: PairingOffer, response: PairingResponse) -> bool:
        """Verify possession of the candidate key against the exact reviewed transcript."""
        ...

    def verifies_session(self, session: DeviceSession, request: ReadRequest) -> bool:
        """Verify the device and fresh request on the authenticated live channel."""
        ...

    def verifies_cleanup(self, device: DeviceIdentity, acknowledgment: CleanupAcknowledgment) -> bool:
        """Verify scoped cleanup proof independently of read admission."""
        ...
