import json
import os
from base64 import urlsafe_b64decode, urlsafe_b64encode
from typing import Any, Dict, List

from omnisystem.packages.core.crypto.crypto import decrypt_bytes, encrypt_bytes, load_required_key
from omnisystem.packages.core.data_access.guard import require_access


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _features_path() -> str:
    return os.path.join(_runtime_dir(), "data_core", "derived", "twin_features.jsonl.enc")


def _key_path() -> str:
    return os.path.join(_runtime_dir(), "keys", "data_core.key")


def _load_key() -> bytes:
    return load_required_key(_key_path())


def _encrypt_entry(entry: Dict[str, Any]) -> str:
    payload = json.dumps(entry, ensure_ascii=True).encode("utf-8")
    encrypted = encrypt_bytes(_load_key(), payload)
    return urlsafe_b64encode(encrypted).decode("utf-8")


def _decrypt_entry(payload: str) -> Dict[str, Any]:
    raw = urlsafe_b64decode(payload.encode("utf-8"))
    plaintext = decrypt_bytes(_load_key(), raw)
    return json.loads(plaintext.decode("utf-8"))


def append_features(
    features: List[Dict[str, Any]], access_token: str = "", caller: str = "core"
) -> None:
    require_access(access_token, "write", "data_core.derived", caller, {"count": len(features)})
    path = _features_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for feature in features:
            f.write(_encrypt_entry(feature) + "\n")


def list_features(
    subject_id: str = "", access_token: str = "", caller: str = "core"
) -> List[Dict[str, Any]]:
    require_access(access_token, "read", "data_core.derived", caller, {"subject_id": subject_id})
    path = _features_path()
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = _decrypt_entry(line)
            except Exception:
                continue
            if subject_id and data.get("subject_id") != subject_id:
                continue
            out.append(data)
    return out
