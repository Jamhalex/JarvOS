from typing import Dict, Optional


CAPABILITIES = {
    "email.filesystem_outbox": {
        "capability_id": "email.filesystem_outbox",
        "action_type": "SEND_EMAIL",
        "risk_level": "HIGH",
        "required_scopes": ["external.send.email"],
        "allowed_roles": ["jarvos", "agent_smith"],
        "min_confidence_allow": 0.9,
        "sanctuary_required": True,
        "connector": "filesystem_outbox",
    }
    ,
    "http.allowlist": {
        "capability_id": "http.allowlist",
        "action_type": "SEND_HTTP",
        "risk_level": "HIGH",
        "required_scopes": ["external.send.http"],
        "allowed_roles": ["jarvos", "agent_smith"],
        "min_confidence_allow": 0.9,
        "sanctuary_required": True,
        "connector": "http",
    },
}


def get_capability(capability_id: str) -> Optional[Dict]:
    return CAPABILITIES.get(capability_id)


def find_capability_for_action(action_type: str) -> Optional[Dict]:
    for capability in CAPABILITIES.values():
        if capability.get("action_type") == action_type:
            return capability
    return None
