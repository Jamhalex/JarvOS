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
    return os.path.join(_runtime_dir(), "immune", "interventions.jsonl")


def _load() -> List[Dict[str, Any]]:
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
    return items


def _write(items: List[Dict[str, Any]]) -> None:
    path = _path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=True) + "\n")


def list_interventions(subject_id: str = "") -> List[Dict[str, Any]]:
    items = _load()
    if not subject_id:
        return items
    return [item for item in items if item.get("subject_id") == subject_id]


def add_intervention(intervention: Dict[str, Any]) -> Dict[str, Any]:
    if not intervention.get("intervention_id"):
        intervention["intervention_id"] = uuid.uuid4().hex
    if not intervention.get("created_at"):
        intervention["created_at"] = datetime.now(timezone.utc).isoformat()
    items = _load()
    items.append(intervention)
    _write(items)
    return intervention


def update_intervention(intervention_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    items = _load()
    for idx, item in enumerate(items):
        if item.get("intervention_id") == intervention_id:
            item.update(updates)
            items[idx] = item
            _write(items)
            return item
    return {}


def get_intervention(intervention_id: str) -> Dict[str, Any]:
    for item in _load():
        if item.get("intervention_id") == intervention_id:
            return item
    return {}
