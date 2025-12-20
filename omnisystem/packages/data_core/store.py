import copy
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.data_core.utils.hash import sha256_bytes


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _ensure_runtime() -> str:
    runtime_dir = _runtime_dir()
    os.makedirs(runtime_dir, exist_ok=True)
    items_dir = os.path.join(runtime_dir, "data_core", "items")
    os.makedirs(items_dir, exist_ok=True)
    index_dir = os.path.join(runtime_dir, "data_core", "index")
    os.makedirs(index_dir, exist_ok=True)
    os.makedirs(os.path.join(index_dir, "by_type"), exist_ok=True)
    os.makedirs(os.path.join(index_dir, "by_source"), exist_ok=True)
    return runtime_dir


def _manifest_path(runtime_dir: str) -> str:
    return os.path.join(runtime_dir, "data_core", "manifest.jsonl")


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


def _append_manifest(runtime_dir: str, record: Dict[str, Any]) -> None:
    entry = {
        "record_id": record.get("record_id"),
        "event_type": record.get("event_type"),
        "source": record.get("source"),
        "ingested_at": record.get("provenance", {}).get("ingested_at"),
    }
    manifest_path = _manifest_path(runtime_dir)
    with open(manifest_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True) + "\n")


def _append_index(runtime_dir: str, record: Dict[str, Any]) -> None:
    event_type = str(record.get("event_type", ""))
    source = str(record.get("source", ""))
    entry = {
        "record_id": record.get("record_id"),
        "ingested_at": record.get("provenance", {}).get("ingested_at"),
    }
    if event_type:
        path = os.path.join(runtime_dir, "data_core", "index", "by_type", f"{event_type}.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    if source:
        path = os.path.join(runtime_dir, "data_core", "index", "by_source", f"{source}.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=True) + "\n")


def store_record(record: Dict[str, Any]) -> str:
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

    items_dir = os.path.join(runtime_dir, "data_core", "items")
    record_path = os.path.join(items_dir, f"{record_id}.json")
    if os.path.exists(record_path):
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

    with open(record_path, "w", encoding="utf-8") as f:
        json.dump(record_copy, f, ensure_ascii=True, indent=2)

    _append_manifest(runtime_dir, record_copy)
    _append_index(runtime_dir, record_copy)
    return record_id


def rebuild_manifest() -> None:
    runtime_dir = _ensure_runtime()
    items_dir = os.path.join(runtime_dir, "data_core", "items")
    manifest_path = _manifest_path(runtime_dir)
    if os.path.exists(manifest_path):
        os.remove(manifest_path)

    for name in sorted(os.listdir(items_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(items_dir, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                record = json.load(f)
        except json.JSONDecodeError:
            continue
        _append_manifest(runtime_dir, record)
