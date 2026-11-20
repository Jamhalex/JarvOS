from jarvos.paths import check_runtime_path, runtime_directory

import json
import os
import uuid
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime, timezone
from typing import Any, Dict, List

from jarvos.infrastructure.storage.crypto import decrypt_bytes, encrypt_bytes
from jarvos.infrastructure.storage.access_guard import require_access
from jarvos.infrastructure.storage.runtime_root import load_data_core_key


def _runtime_dir() -> str:
    return runtime_directory('omnisystem/.runtime')


def _path() -> str:
    return str(check_runtime_path(os.path.join(_runtime_dir(), "data_core", "derived", "memory_log.jsonl.enc")))


def _key_path() -> str:
    return str(check_runtime_path(os.path.join(_runtime_dir(), "keys", "data_core.key")))


def _load_key() -> bytes:
    path = _key_path()
    return load_data_core_key(path)


def _encrypt_entry(entry: Dict[str, Any]) -> str:
    payload = json.dumps(entry, ensure_ascii=True).encode("utf-8")
    encrypted = encrypt_bytes(_load_key(), payload)
    return urlsafe_b64encode(encrypted).decode("utf-8")


def _decrypt_entry(payload: str) -> Dict[str, Any]:
    raw = urlsafe_b64decode(payload.encode("utf-8"))
    plaintext = decrypt_bytes(_load_key(), raw)
    return json.loads(plaintext.decode("utf-8"))


def append_memory_entry(
    entry: Dict[str, Any], access_token: str = "", caller: str = "core"
) -> str:
    require_access(access_token, "write", "data_core.memory_log", caller, {"type": entry.get("type")})
    entry_id = entry.get("entry_id") or entry.get("memory_id") or uuid.uuid4().hex
    entry["entry_id"] = entry_id
    entry["memory_id"] = entry_id
    if not entry.get("timestamp"):
        entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    entry.setdefault("deletable", True)
    path = _path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(_encrypt_entry(entry) + "\n")
    return entry_id


def list_memory_entries(
    limit: int = 100, access_token: str = "", caller: str = "core"
) -> List[Dict[str, Any]]:
    require_access(access_token, "read", "data_core.memory_log", caller, {"limit": limit})
    path = _path()
    if not os.path.exists(path):
        return []
    items = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(_decrypt_entry(line))
            except Exception:
                continue
    return items[-limit:]


def get_memory_entry(
    memory_id: str, access_token: str = "", caller: str = "core"
) -> Dict[str, Any]:
    for item in list_memory_entries(limit=1000, access_token=access_token, caller=caller):
        if item.get("memory_id") == memory_id:
            return item
    return {}
