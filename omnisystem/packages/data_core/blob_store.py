import os
from typing import Tuple

from omnisystem.packages.core.crypto.crypto import decrypt_bytes, encrypt_bytes, load_or_create_key
from omnisystem.packages.data_core.utils.hash import sha256_file


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _blob_path(blob_id: str) -> str:
    prefix = blob_id[:2]
    second = blob_id[2:4]
    return os.path.join(_runtime_dir(), "data_core", "blobs", prefix, second, f"{blob_id}.bin")


def _key_path() -> str:
    return os.path.join(_runtime_dir(), "data_core", "keys", "data_core.key")


def store_blob(path: str) -> Tuple[str, bool]:
    blob_id = sha256_file(path)
    blob_path = _blob_path(blob_id)
    if os.path.exists(blob_path):
        return blob_id, False
    os.makedirs(os.path.dirname(blob_path), exist_ok=True)
    key = load_or_create_key(_key_path())
    with open(path, "rb") as f:
        plaintext = f.read()
    ciphertext = encrypt_bytes(key, plaintext)
    with open(blob_path, "wb") as f:
        f.write(ciphertext)
    return blob_id, True


def read_blob(blob_id: str) -> bytes:
    blob_path = _blob_path(blob_id)
    key = load_or_create_key(_key_path())
    with open(blob_path, "rb") as f:
        ciphertext = f.read()
    return decrypt_bytes(key, ciphertext)
