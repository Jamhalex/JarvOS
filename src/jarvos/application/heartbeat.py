"""Verified local Heartbeat echo."""

from dataclasses import dataclass, field
from typing import Any, Dict, List


HIGH_STAKES_KEYWORDS = {
    "delete all": "DELETE_ALL",
    "export all": "EXPORT_ALL_RAW",
    "transfer data": "TRANSFER_DATA",
}

SENSITIVE_KEYWORDS = {
    "health": "health",
    "medical": "health",
    "bank": "finance",
    "tax": "finance",
    "child": "child",
    "minor": "child",
    "biometric": "biometric",
}


@dataclass
class HeartbeatRequest:
    """Normalized input request for the heartbeat runtime."""

    text: str
    source: str = "cli"
    action_type: str = ""
    purpose: str = "user command"
    scope: str = "local.command"
    retention: str = "session"
    confidence: float = 0.9
    consent_id: str = ""
    consent_provided: bool = False
    params: Dict[str, Any] = field(default_factory=dict)


def normalize_input(text: str) -> str:
    """Normalize user input deterministically."""
    return " ".join((text or "").strip().split())


def classify_text(text: str) -> Dict[str, Any]:
    """Classify text for sensitivity tags."""
    lowered = text.lower()
    tags: List[str] = []
    for token, tag in SENSITIVE_KEYWORDS.items():
        if token in lowered:
            tags.append(tag)
    confidence = 0.7 if tags else 0.3
    return {"tags": sorted(set(tags)), "confidence": confidence}


def _choose_action_type(text: str, requested: str) -> str:
    if requested:
        return requested.upper()
    lowered = text.lower()
    for token, action in HIGH_STAKES_KEYWORDS.items():
        if token in lowered:
            return action
    if not text:
        return "NOOP"
    return "ECHO"


def verified_echo_input(text):
    normalized = normalize_input(text)
    if not normalized or classify_text(normalized)["tags"] or _choose_action_type(normalized, "") != "ECHO":
        raise PermissionError("Only ordinary local echo is available")
    return normalized


def run_verified_echo(token, request: HeartbeatRequest):
    """Authorize and return ordinary input without legacy turn storage or implicit grants."""
    from jarvos.application.owner_privacy import lifecycle_state, owner_privacy_store
    from jarvos.infrastructure.storage.lifecycle import writer_lock

    if request.action_type not in {"", "ECHO"} or request.params or request.consent_provided:
        raise PermissionError("Legacy metadata cannot authorize a Heartbeat action")
    normalized = verified_echo_input(request.text)
    with writer_lock():
        audit_id = owner_privacy_store().authorize_heartbeat(
            token, lifecycle_state(), normalized, request.consent_id or None,
        )
    return {"decision": "ALLOW", "action_type": "ECHO", "output": normalized, "audit_id": audit_id}
