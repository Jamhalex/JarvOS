from typing import Any, Dict, List


def propose_countermeasures(intervention: Dict[str, Any]) -> List[Dict[str, Any]]:
    actions = []
    for action in intervention.get("suggested_actions") or []:
        action_type = action.get("type")
        params = action.get("params") or {}
        if action_type == "COOLDOWN":
            actions.append({"type": "COOLDOWN", "params": params})
        if action_type == "BLOCK_DOMAIN":
            actions.append({"type": "BLOCK_DOMAIN", "params": params})
        if action_type == "REQUIRE_CONFIRM":
            actions.append({"type": "REQUIRE_CONFIRM", "params": params})
        if action_type == "LIMIT_SESSION":
            actions.append({"type": "LIMIT_SESSION", "params": params})
        if action_type == "DISABLE_AUTOMATION":
            actions.append({"type": "DISABLE_AUTOMATION", "params": params})
    return actions
