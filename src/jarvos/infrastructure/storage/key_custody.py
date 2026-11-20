"""Purpose-bound key identity and disposable verification contracts."""

from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from hmac import compare_digest
import json
import re
from typing import Protocol

from cryptography.exceptions import InvalidTag

from jarvos.infrastructure.storage.crypto import decrypt_bytes, encrypt_bytes


class KeyPurpose(StrEnum):
    INSTALLATION_BINDING = "installation-binding"
    DATA_CORE = "data-core"
    CORE_ACCESS = "core-access"
    TLS_CERTIFICATE = "tls-certificate"
    TLS_PRIVATE_KEY = "tls-private-key"
    SESSION_VAULT = "session-vault"
    BOOTSTRAP_RECOVERY = "bootstrap-recovery"


@dataclass(frozen=True)
class KeyIdentity:
    installation: str
    purpose: KeyPurpose
    generation: int
    fingerprint: str

    def __post_init__(self):
        if (type(self.purpose) is not KeyPurpose or type(self.generation) is not int or self.generation < 1
                or any(type(value) is not str or not re.fullmatch("[0-9a-f]{64}", value)
                       for value in (self.installation, self.fingerprint))):
            raise ValueError("Invalid key identity")

    def verify(self, material: bytes) -> bytes:
        if type(material) is not bytes or not material or not compare_digest(
            sha256(material).hexdigest(), self.fingerprint
        ):
            raise PermissionError("Custody material differs from its required identity")
        return material


class KeyCustody(Protocol):
    def load(self, identity: KeyIdentity) -> bytes:
        """Return only material satisfying the exact installation, purpose and generation."""


class RecoveryEligibility(Protocol):
    def permits(self, identity: KeyIdentity) -> bool:
        """Verify externally established eligibility for this exact identity."""


def _recovery_payload(identity):
    return json.dumps(
        ["jarvos-fixture-recovery-v1", identity.installation, identity.purpose,
         identity.generation, identity.fingerprint], separators=(",", ":"),
    ).encode() + b"\n"


class FixtureKeyRecovery:
    """Offline software capsule verification. Applies no canonical state changes."""

    def __init__(self, recovery_key):
        if type(recovery_key) is not bytes or len(recovery_key) != 32:
            raise ValueError("A separate fixture recovery key is required")
        self._recovery_key = recovery_key

    def seal(self, identity: KeyIdentity, material: bytes) -> bytes:
        return encrypt_bytes(
            self._recovery_key, _recovery_payload(identity) + identity.verify(material)
        )

    def recover(self, identity: KeyIdentity, capsule: bytes, eligibility: RecoveryEligibility) -> bytes:
        if eligibility.permits(identity) is not True:
            raise PermissionError("Custody recovery is ineligible")
        try:
            payload = decrypt_bytes(self._recovery_key, capsule)
        except (InvalidTag, ValueError, TypeError):
            raise PermissionError("Custody recovery capsule is invalid") from None
        prefix = _recovery_payload(identity)
        if not payload.startswith(prefix):
            raise PermissionError("Custody recovery capsule has a different identity")
        return identity.verify(payload[len(prefix):])
