from typing import Dict, Optional


CAPABILITIES = {
    "email.filesystem_outbox": {
        "capability_id": "email.filesystem_outbox",
        "action_type": "SEND_EMAIL",
        "risk_level": "HIGH",
        "required_scopes": ["external.send.email"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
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
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.9,
        "sanctuary_required": True,
        "connector": "http",
    },
    "automation.dom_airlock": {
        "capability_id": "automation.dom_airlock",
        "action_type": "RUN_AUTOMATION_FLOW",
        "risk_level": "HIGH",
        "required_scopes": ["external.automation.run"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.95,
        "sanctuary_required": True,
        "connector": "automation",
    },
    "session.save": {
        "capability_id": "session.save",
        "action_type": "SAVE_SESSION",
        "risk_level": "HIGH",
        "required_scopes": ["external.session.save"],
        "allowed_roles": ["jarvos", "agent_smith"],
        "min_confidence_allow": 0.95,
        "sanctuary_required": False,
        "connector": "session",
    },
    "session.use": {
        "capability_id": "session.use",
        "action_type": "USE_SESSION",
        "risk_level": "MEDIUM",
        "required_scopes": ["external.session.use"],
        "allowed_roles": ["jarvos", "agent_smith"],
        "min_confidence_allow": 0.8,
        "sanctuary_required": False,
        "connector": "session",
    },
    "twin.build": {
        "capability_id": "twin.build",
        "action_type": "BUILD_TWIN",
        "risk_level": "MEDIUM",
        "required_scopes": ["twin.build"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.8,
        "sanctuary_required": False,
        "connector": "twin",
    },
    "twin.view": {
        "capability_id": "twin.view",
        "action_type": "VIEW_TWIN",
        "risk_level": "LOW",
        "required_scopes": ["twin.view"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.5,
        "sanctuary_required": False,
        "connector": "twin",
    },
    "policy.apply": {
        "capability_id": "policy.apply",
        "action_type": "APPLY_RECOMMENDATION",
        "risk_level": "MEDIUM",
        "required_scopes": ["policy.apply"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.8,
        "sanctuary_required": False,
        "connector": "policy",
    },
    "immune.apply": {
        "capability_id": "immune.apply",
        "action_type": "APPLY_COUNTERMEASURE",
        "risk_level": "MEDIUM",
        "required_scopes": ["immune.apply"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.8,
        "sanctuary_required": False,
        "connector": "immune",
    },
    "mode.set": {
        "capability_id": "mode.set",
        "action_type": "SET_MODE",
        "risk_level": "MEDIUM",
        "required_scopes": ["system.mode.set"],
        "allowed_roles": ["user"],
        "min_confidence_allow": 0.8,
        "sanctuary_required": False,
        "connector": "system",
    },
    "memory.analyze": {
        "capability_id": "memory.analyze",
        "action_type": "MEMORY_ANALYZE_TIMELINE",
        "risk_level": "MEDIUM",
        "required_scopes": ["memory.analyze"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.6,
        "sanctuary_required": False,
        "connector": "memory",
    },
    "memory.reconstruct": {
        "capability_id": "memory.reconstruct",
        "action_type": "MEMORY_RECONSTRUCT",
        "risk_level": "MEDIUM",
        "required_scopes": ["memory.reconstruct"],
        "allowed_roles": ["jarvos", "agent_smith", "user"],
        "min_confidence_allow": 0.7,
        "sanctuary_required": False,
        "connector": "memory",
    },
}


def get_capability(capability_id: str) -> Optional[Dict]:
    return CAPABILITIES.get(capability_id)


def find_capability_for_action(action_type: str) -> Optional[Dict]:
    for capability in CAPABILITIES.values():
        if capability.get("action_type") == action_type:
            return capability
    return None
