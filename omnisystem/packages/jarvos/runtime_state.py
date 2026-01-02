"""Persistence for the JarvOS heartbeat runtime state."""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _state_path() -> str:
    return os.path.join(_runtime_dir(), "heartbeat", "state.json")


def load_state() -> Dict[str, Any]:
    """Load the persisted heartbeat state."""
    path = _state_path()
    if not os.path.exists(path):
        return {
            "turn": 0,
            "last_input": "",
            "last_action_type": "",
            "last_decision": "",
            "last_audit_id": "",
            "updated_at": "",
        }
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def persist_state(state: Dict[str, Any]) -> None:
    """Persist heartbeat state to disk."""
    path = _state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    state = dict(state)
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=True, indent=2)


def state_path() -> str:
    """Expose the state path for callers/tests."""
    return _state_path()
