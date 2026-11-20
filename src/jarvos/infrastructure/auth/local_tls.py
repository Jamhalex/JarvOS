"""Private verification contracts for an explicitly trusted fixture TLS identity."""

from dataclasses import dataclass
from hmac import compare_digest
import ipaddress
import ssl

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from jarvos.infrastructure.storage.key_custody import KeyIdentity, KeyPurpose


@dataclass(frozen=True)
class LocalTlsTrust:
    hostname: str
    certificate: KeyIdentity

    def __post_init__(self):
        if (self.hostname not in {"localhost", "127.0.0.1"}
                or self.certificate.purpose is not KeyPurpose.TLS_CERTIFICATE):
            raise ValueError("Invalid local TLS trust selection")

    def verify(self, pem: bytes, *, installation: str):
        if installation != self.certificate.installation:
            raise PermissionError("TLS certificate belongs to another installation")
        self.certificate.verify(pem)
        if pem.count(b"-----BEGIN CERTIFICATE-----") != 1:
            raise PermissionError("Local TLS trust requires a single pinned leaf")
        try:
            cert = x509.load_pem_x509_certificate(pem)
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        except (ValueError, x509.ExtensionNotFound):
            raise PermissionError("Local TLS certificate has no usable identity") from None
        peer_names = san.get_values_for_type(x509.DNSName if self.hostname == "localhost" else x509.IPAddress)
        expected = self.hostname if self.hostname == "localhost" else ipaddress.ip_address(self.hostname)
        if expected not in peer_names:
            raise PermissionError("TLS certificate does not identify the selected local endpoint")
        return cert

    def verify_pair(self, pem: bytes, private_pem: bytes, key: KeyIdentity, *, installation: str):
        cert = self.verify(pem, installation=installation)
        if ((key.purpose, key.installation, key.generation)
                != (KeyPurpose.TLS_PRIVATE_KEY, installation, self.certificate.generation)):
            raise PermissionError("TLS key has a different custody identity")
        try:
            private = serialization.load_pem_private_key(key.verify(private_pem), password=None)
        except (TypeError, ValueError):
            raise PermissionError("TLS private key is invalid") from None
        encoding = serialization.Encoding.DER
        format = serialization.PublicFormat.SubjectPublicKeyInfo
        if cert.public_key().public_bytes(encoding, format) != private.public_key().public_bytes(encoding, format):
            raise PermissionError("TLS certificate and private key do not match")

    def client_context(self, pem: bytes, *, installation: str):
        self.verify(pem, installation=installation)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.hostname_checks_common_name = False
        context.load_verify_locations(cadata=pem.decode("ascii"))
        return context


    def verify_peer(self, peer_der: bytes, pem: bytes, *, installation: str):
        """Compare the negotiated peer leaf before sending protected requests."""
        cert = self.verify(pem, installation=installation)
        if type(peer_der) is not bytes or not compare_digest(
            peer_der, cert.public_bytes(serialization.Encoding.DER)
        ):
            raise PermissionError("TLS peer differs from the pinned leaf")
