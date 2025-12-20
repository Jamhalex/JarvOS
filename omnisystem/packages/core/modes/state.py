import json
import os
from datetime import datetime, timezone

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.core.modes.mode_types import Modes


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _state_path() -> str:
    return os.path.join(_runtime_dir(), "mode", "state.json")


def get_mode() -> str:
    path = _state_path()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("active_mode", Modes.READ_ONLY.value)
    return Modes.READ_ONLY.value


def set_mode(mode: str, actor: str = "user") -> None:
    path = _state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    previous = get_mode()
    payload = {
        "active_mode": mode,
        "set_at": datetime.now(timezone.utc).isoformat(),
        "set_by": actor,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=2)
    log_audit(
        what="mode_change",
        why="user changed operating mode",
        data_used={"from": previous, "to": mode},
        decision="ALLOW",
        confidence=1.0,
    )
