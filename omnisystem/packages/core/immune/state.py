import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _path() -> str:
    return os.path.join(_runtime_dir(), "immune", "state.json")


def load_state() -> Dict[str, Any]:
    path = _path()
    if not os.path.exists(path):
        return {
            "cooldowns": {},
            "blocklist": [],
            "require_confirm": [],
            "disabled_automation_domains": [],
            "session_ttl_minutes": None,
        }
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state: Dict[str, Any]) -> Dict[str, Any]:
    path = _path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=True, indent=2)
    return state


def apply_countermeasure(action: Dict[str, Any], domain: str = "") -> Dict[str, Any]:
    state = load_state()
    action_type = action.get("type")
    params = action.get("params") or {}
    if action_type == "COOLDOWN":
        hours = int(params.get("hours") or 24)
        until = datetime.now(timezone.utc) + timedelta(hours=hours)
        if domain:
            state["cooldowns"][domain] = until.isoformat()
    if action_type == "BLOCK_DOMAIN":
        if domain and domain not in state["blocklist"]:
            state["blocklist"].append(domain)
    if action_type == "REQUIRE_CONFIRM":
        if domain and domain not in state["require_confirm"]:
            state["require_confirm"].append(domain)
    if action_type == "LIMIT_SESSION":
        minutes = int(params.get("minutes") or 10)
        state["session_ttl_minutes"] = minutes
    if action_type == "DISABLE_AUTOMATION":
        if domain and domain not in state["disabled_automation_domains"]:
            state["disabled_automation_domains"].append(domain)
    return save_state(state)
