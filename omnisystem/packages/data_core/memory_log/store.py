import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _path() -> str:
    return os.path.join(_runtime_dir(), "data_core", "derived", "memory_log.jsonl")


def append_memory_entry(entry: Dict[str, Any]) -> str:
    entry_id = entry.get("memory_id") or uuid.uuid4().hex
    entry["memory_id"] = entry_id
    if not entry.get("timestamp"):
        entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    entry.setdefault("deletable", True)
    path = _path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    return entry_id


def list_memory_entries(limit: int = 100) -> List[Dict[str, Any]]:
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
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items[-limit:]


def get_memory_entry(memory_id: str) -> Dict[str, Any]:
    for item in list_memory_entries(limit=1000):
        if item.get("memory_id") == memory_id:
            return item
    return {}
