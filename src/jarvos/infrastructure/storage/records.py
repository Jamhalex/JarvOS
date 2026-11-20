from jarvos.paths import check_runtime_path, installed_runtime, runtime_directory

import copy
import json
import os
import tempfile
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime, timezone
from typing import Any, Dict

from jarvos.infrastructure.storage.audit_journal import log_audit
from jarvos.infrastructure.storage.crypto import decrypt_bytes, encrypt_bytes
from jarvos.infrastructure.storage.access_guard import require_access
from jarvos.infrastructure.storage.hashing import sha256_bytes
from jarvos.infrastructure.storage.runtime_root import load_data_core_key


def _runtime_dir() -> str:
    return runtime_directory('.runtime')


def _ensure_runtime() -> str:
    runtime_dir = _runtime_dir()
    for subdirectory in ("data_core/items", "data_core/index/by_type", "data_core/index/by_source"):
        path = os.path.join(runtime_dir, subdirectory)
        if installed_runtime():
            check_runtime_path(path, directory=True, required=True)
        else:
            os.makedirs(path, exist_ok=True)
    return runtime_dir


def _manifest_path(runtime_dir: str) -> str:
    return str(check_runtime_path(os.path.join(runtime_dir, "data_core", "manifest.jsonl.enc")))


def _master_key_path(runtime_dir: str) -> str:
    return str(check_runtime_path(os.path.join(runtime_dir, "keys", "data_core.key")))


def _load_key(runtime_dir: str) -> bytes:
    return load_data_core_key(_master_key_path(runtime_dir))


def _canonical_json(record: Dict[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _record_id(record: Dict[str, Any]) -> str:
    record_copy = copy.deepcopy(record)
    record_copy.pop("record_id", None)
    record_copy.pop("consent_id", None)
    record_copy.pop("audit_id", None)
    if isinstance(record_copy.get("provenance"), dict):
        record_copy["provenance"].pop("audit_id", None)
        record_copy["provenance"].pop("consent_id", None)
        record_copy["provenance"].pop("ingested_at", None)
    canonical = _canonical_json(record_copy)
    return sha256_bytes(canonical.encode("utf-8"))


def _append_manifest(runtime_dir: str, record: Dict[str, Any], *, reconcile=False) -> None:
    entry = {
        "record_id": record.get("record_id"),
        "event_type": record.get("event_type"),
        "source": record.get("source"),
        "ingested_at": record.get("provenance", {}).get("ingested_at"),
    }
    _append_encrypted_jsonl(_manifest_path(runtime_dir), entry, runtime_dir, reconcile=reconcile)


def _append_index(runtime_dir: str, record: Dict[str, Any], *, reconcile=False) -> None:
    event_type = str(record.get("event_type", ""))
    source = str(record.get("source", ""))
    entry = {
        "record_id": record.get("record_id"),
        "ingested_at": record.get("provenance", {}).get("ingested_at"),
    }
    if event_type:
        path = os.path.join(
            runtime_dir, "data_core", "index", "by_type", f"{event_type}.jsonl.enc"
        )
        _append_encrypted_jsonl(path, entry, runtime_dir, reconcile=reconcile)
    if source:
        path = os.path.join(
            runtime_dir, "data_core", "index", "by_source", f"{source}.jsonl.enc"
        )
        _append_encrypted_jsonl(path, entry, runtime_dir, reconcile=reconcile)


def _encrypt_json(runtime_dir: str, obj: Dict[str, Any]) -> bytes:
    payload = json.dumps(obj, ensure_ascii=True).encode("utf-8")
    key = _load_key(runtime_dir)
    return encrypt_bytes(key, payload)


def _decrypt_json(runtime_dir: str, payload: bytes) -> Dict[str, Any]:
    key = _load_key(runtime_dir)
    plaintext = decrypt_bytes(key, payload)
    return json.loads(plaintext.decode("utf-8"))


def _append_encrypted_jsonl(path: str, entry: Dict[str, Any], runtime_dir: str, *, reconcile=False) -> None:
    check_runtime_path(path)
    if reconcile and os.path.exists(path):
        with open(path, encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    previous = _decrypt_json(runtime_dir, urlsafe_b64decode(line))
                    if previous.get("record_id") == entry["record_id"]:
                        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ciphertext = _encrypt_json(runtime_dir, entry)
    with open(path, "a", encoding="utf-8") as f:
        f.write(urlsafe_b64encode(ciphertext).decode("utf-8") + "\n")
        if reconcile:
            f.flush()
            os.fsync(f.fileno())


def _item_path(runtime_dir: str, record_id: str) -> str:
    return str(check_runtime_path(os.path.join(runtime_dir, "data_core", "items", f"{record_id}.json.enc")))


def store_record(
    record: Dict[str, Any], access_token: str = "", caller: str = "core", *, reconcile=False
) -> str:
    require_access(access_token, "write", "data_core.record", caller, {"event_type": record.get("event_type")})
    runtime_dir = _ensure_runtime()
    record_copy = copy.deepcopy(record)
    record_copy.setdefault("provenance", {})
    record_copy["provenance"].setdefault("event_id", record_copy.get("event_id"))
    record_copy["provenance"].setdefault("event_type", record_copy.get("event_type"))
    record_copy["provenance"].setdefault("source", record_copy.get("source"))
    record_copy["provenance"].setdefault("consent_id", record_copy.get("consent_id"))
    record_copy["provenance"].setdefault("audit_id", record_copy.get("audit_id"))
    record_copy["provenance"].setdefault(
        "ingested_at", datetime.now(timezone.utc).isoformat()
    )
    record_id = _record_id(record_copy)
    record_copy["record_id"] = record_id

    record_path = _item_path(runtime_dir, record_id)
    if os.path.exists(record_path):
        if reconcile:
            with open(record_path, "rb") as stream:
                existing = _decrypt_json(runtime_dir, stream.read())
            _append_manifest(runtime_dir, existing, reconcile=True)
            _append_index(runtime_dir, existing, reconcile=True)
            return record_id
        log_audit(
            what=f"DEDUPE:{record_id}",
            why="Record already stored",
            data_used={"record_id": record_id},
            decision="DEDUPE_HIT",
            confidence=1.0,
            user_visible=True,
            deletable=True,
        )
        return record_id

    encrypted = _encrypt_json(runtime_dir, record_copy)
    if reconcile:
        fd, temporary = tempfile.mkstemp(dir=os.path.dirname(record_path), prefix=".transition-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(encrypted)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, record_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    else:
        with open(record_path, "wb") as stream:
            stream.write(encrypted)

    _append_manifest(runtime_dir, record_copy, reconcile=reconcile)
    _append_index(runtime_dir, record_copy, reconcile=reconcile)
    return record_id


def list_records(filters: Dict[str, Any], access_token: str = "", caller: str = "core") -> list:
    require_access(access_token, "list", "data_core.records", caller, filters or {})
    runtime_dir = _ensure_runtime()
    items_dir = os.path.join(runtime_dir, "data_core", "items")
    if not os.path.exists(items_dir):
        return []
    items = []
    for name in os.listdir(items_dir):
        if not name.endswith(".json.enc"):
            continue
        path = os.path.join(items_dir, name)
        try:
            with open(path, "rb") as f:
                record = _decrypt_json(runtime_dir, f.read())
        except Exception:
            continue
        if filters.get("type") and record.get("event_type") != filters["type"]:
            continue
        if filters.get("source") and record.get("source") != filters["source"]:
            continue
        items.append(record)
    return items


def get_record(record_id: str, access_token: str = "", caller: str = "core") -> Dict[str, Any]:
    require_access(access_token, "read", "data_core.record", caller, {"record_id": record_id})
    runtime_dir = _ensure_runtime()
    path = _item_path(runtime_dir, record_id)
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        return _decrypt_json(runtime_dir, f.read())


def rebuild_manifest(access_token: str = "", caller: str = "core") -> None:
    require_access(access_token, "write", "data_core.manifest", caller, {})
    runtime_dir = _ensure_runtime()
    items_dir = os.path.join(runtime_dir, "data_core", "items")
    manifest_path = _manifest_path(runtime_dir)
    if os.path.exists(manifest_path):
        os.remove(manifest_path)

    for name in sorted(os.listdir(items_dir)):
        if not name.endswith(".json.enc"):
            continue
        path = os.path.join(items_dir, name)
        try:
            with open(path, "rb") as f:
                record = _decrypt_json(runtime_dir, f.read())
        except Exception:
            continue
        _append_manifest(runtime_dir, record)
