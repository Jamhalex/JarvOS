import json
import os
import uuid
from typing import Any, Dict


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
    return runtime_dir


def _manifest_path(runtime_dir: str) -> str:
    return os.path.join(runtime_dir, "data_core", "manifest.json")


def store_record(record: Dict[str, Any]) -> str:
    record_id = uuid.uuid4().hex
    runtime_dir = _ensure_runtime()
    items_dir = os.path.join(runtime_dir, "data_core", "items")
    record_path = os.path.join(items_dir, f"{record_id}.json")
    with open(record_path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=True, indent=2)

    manifest_path = _manifest_path(runtime_dir)
    manifest = {"items": []}
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except json.JSONDecodeError:
            manifest = {"items": []}
    items = list(manifest.get("items") or [])
    items.append(record_id)
    manifest["items"] = items
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=True, indent=2)
    return record_id
