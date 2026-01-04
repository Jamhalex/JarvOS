from typing import Any, Dict

PRODUCT = "OmniSystem"
CORE = "JarvOS"
STORAGE = "DataCore"
INGESTOR = "AgentSmith"

_COMPONENT_ALIASES = {
    "jarvos": CORE,
    "jarvis": CORE,
    "data core": STORAGE,
    "datacore": STORAGE,
    "data_core": STORAGE,
    "agent smith": INGESTOR,
    "agent_smith": INGESTOR,
    "agentsmith": INGESTOR,
}

_SYSTEM_ALIASES = {
    "omnisystem": PRODUCT,
}


def _normalize_key(value: str) -> str:
    return " ".join(str(value).strip().lower().replace("-", " ").replace("_", " ").split())


def canonical_component(value: str) -> str:
    if not value:
        return ""
    if value in (CORE, STORAGE, INGESTOR):
        return value
    normalized = _normalize_key(value)
    if normalized in _COMPONENT_ALIASES:
        return _COMPONENT_ALIASES[normalized]
    for alias, canonical in _COMPONENT_ALIASES.items():
        if normalized.startswith(alias + " "):
            return canonical
    return ""


def canonical_system(value: str) -> str:
    if not value:
        return ""
    if value == PRODUCT:
        return value
    normalized = _normalize_key(value)
    return _SYSTEM_ALIASES.get(normalized, "")


def component_from_payload(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("component", "source", "created_by", "actor_role", "actor", "proposer", "caller"):
        component = canonical_component(str(payload.get(key, "")))
        if component:
            return component
    return ""


def add_system_component(payload: Dict[str, Any], component: str = "") -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return payload
    if component:
        payload.setdefault("component", component)
    payload.setdefault("system", PRODUCT)
    return payload
