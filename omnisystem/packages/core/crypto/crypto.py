import base64
import os
from typing import Optional

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except Exception:  # pragma: no cover - depends on runtime
    AESGCM = None


def is_crypto_available() -> bool:
    return AESGCM is not None


def load_or_create_key(path: str) -> bytes:
    if AESGCM is None:
        raise RuntimeError("Crypto backend unavailable")
    if os.path.exists(path):
        with open(path, "rb") as f:
            raw = f.read().strip()
        return base64.urlsafe_b64decode(raw)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    key = AESGCM.generate_key(bit_length=256)
    with open(path, "wb") as f:
        f.write(base64.urlsafe_b64encode(key))
    return key


def load_required_key(path: str) -> bytes:
    if AESGCM is None:
        raise RuntimeError("Crypto backend unavailable")
    if not os.path.exists(path):
        raise RuntimeError(f"Required key missing: {path}")
    with open(path, "rb") as f:
        raw = f.read().strip()
    return base64.urlsafe_b64decode(raw)


def create_new_key(path: str) -> bytes:
    if AESGCM is None:
        raise RuntimeError("Crypto backend unavailable")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    key = AESGCM.generate_key(bit_length=256)
    with open(path, "wb") as f:
        f.write(base64.urlsafe_b64encode(key))
    return key


def encrypt_bytes(key: bytes, plaintext: bytes, nonce: Optional[bytes] = None) -> bytes:
    if AESGCM is None:
        raise RuntimeError("Crypto backend unavailable")
    aes = AESGCM(key)
    nonce_bytes = nonce or os.urandom(12)
    ciphertext = aes.encrypt(nonce_bytes, plaintext, None)
    return nonce_bytes + ciphertext


def decrypt_bytes(key: bytes, ciphertext: bytes) -> bytes:
    if AESGCM is None:
        raise RuntimeError("Crypto backend unavailable")
    aes = AESGCM(key)
    nonce = ciphertext[:12]
    payload = ciphertext[12:]
    return aes.decrypt(nonce, payload, None)
