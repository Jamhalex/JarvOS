import os
from datetime import datetime, timedelta, timezone

from omnisystem.packages.core.crypto.crypto import create_new_key, is_crypto_available
from omnisystem.packages.core.data_access.guard import init_core_access_token

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except Exception:  # pragma: no cover - optional for environments without cryptography
    x509 = None


def init_runtime_security(runtime_dir: str, with_tls: bool = False) -> None:
    os.makedirs(os.path.join(runtime_dir, "keys"), exist_ok=True)
    data_key = os.path.join(runtime_dir, "keys", "data_core.key")
    if not os.path.exists(data_key):
        create_new_key(data_key)
    init_core_access_token(os.path.join(runtime_dir, "keys", "core_access.token"))
    if with_tls:
        _ensure_tls(runtime_dir)


def _ensure_tls(runtime_dir: str) -> None:
    if not is_crypto_available() or x509 is None:
        raise RuntimeError("TLS cert generation unavailable")
    key_path = os.path.join(runtime_dir, "keys", "omnisystem_tls.key")
    cert_path = os.path.join(runtime_dir, "keys", "omnisystem_tls.crt")
    if os.path.exists(key_path) and os.path.exists(cert_path):
        return
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OmniSystem"),
            x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        ]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    with open(key_path, "wb") as f:
        f.write(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
