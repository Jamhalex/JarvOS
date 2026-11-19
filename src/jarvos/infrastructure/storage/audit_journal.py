"""Persistence for the JSONL and legacy text audit formats."""

import json
import os
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from jarvos.paths import repository_path


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        repository_path('.runtime'),
    )


def log_audit(
    what: str,
    why: str,
    data_used: Any,
    decision: str,
    confidence: float,
    user_visible: bool = True,
    deletable: bool = True,
    metadata: Optional[Dict[str, Any]] = None,
    entry_id: Optional[str] = None,
) -> str:
    entry_id = entry_id or uuid.uuid4().hex
    entry: Dict[str, Any] = {
        "entry_id": entry_id,
        "what": what,
        "why": why,
        "data_used": data_used,
        "decision": decision,
        "confidence": confidence,
        "user_visible": user_visible,
        "deletable": deletable,
    }
    if metadata is not None:
        entry["metadata"] = metadata
    runtime_dir = _runtime_dir()
    os.makedirs(runtime_dir, exist_ok=True)
    path = os.path.join(runtime_dir, "audit.jsonl")
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    return entry_id


def write_audit(log_path: str, event_type: str, payload: dict):
    ts = datetime.utcnow().isoformat() + "Z"
    line = f"{ts} | {event_type} | {payload}\n"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line)

