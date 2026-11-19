from jarvos.paths import repository_path

import os
from datetime import datetime, timedelta

from jarvos.infrastructure.storage.crypto import create_new_key, is_crypto_available
from jarvos.infrastructure.storage.access_guard import init_core_access_token

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except Exception:
    x509 = None


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        repository_path('omnisystem/.runtime'),
    )


def _ensure_keys_dir(runtime_dir: str) -> str:
    keys_dir = os.path.join(runtime_dir, "keys")
    os.makedirs(keys_dir, exist_ok=True)
    return keys_dir


def _ensure_tls(keys_dir: str) -> None:
    if not is_crypto_available() or x509 is None:
        raise RuntimeError("TLS certificate generation requires cryptography")
    key_path = os.path.join(keys_dir, "omnisystem_tls.key")
    cert_path = os.path.join(keys_dir, "omnisystem_tls.crt")
    if os.path.exists(key_path) and os.path.exists(cert_path):
        return
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Omnisystem"),
            x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        ]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.utcnow() - timedelta(days=1))
        .not_valid_after(datetime.utcnow() + timedelta(days=365))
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


def main() -> int:
    runtime_dir = _runtime_dir()
    keys_dir = _ensure_keys_dir(runtime_dir)
    data_core_key = os.path.join(keys_dir, "data_core.key")
    if not os.path.exists(data_core_key):
        create_new_key(data_core_key)
    init_core_access_token(os.path.join(keys_dir, "core_access.token"))
    _ensure_tls(keys_dir)
    print(f"Security material initialized in {keys_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
