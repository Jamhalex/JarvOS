"""Local persistence for lifecycle snapshots and the status audit view."""

import copy
import json
import os
from datetime import datetime, timezone
from typing import List

from jarvos.paths import repository_path


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        repository_path('omnisystem/.runtime'),
    )


def _state_path() -> str:
    return os.path.join(_runtime_dir(), "jarvos_state_machine", "state.json")


def _audit_path() -> str:
    return os.path.join(_runtime_dir(), "audit.jsonl")


def load_snapshot() -> dict:
    path = _state_path()
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def persist_snapshot(snapshot: dict) -> None:
    path = _state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = copy.deepcopy(snapshot)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=2)


def read_audit_tail(limit: int) -> List[dict]:
    if limit <= 0:
        return []
    path = _audit_path()
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries[-limit:]
