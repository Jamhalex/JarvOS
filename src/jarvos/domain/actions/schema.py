"""
JarvOS Kernel: Action Schema Validation

Validates required fields for ACTION_REQUESTED payloads.
"""

from typing import Any, Dict, Tuple


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def validate_action_schema(action: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Returns (ok, reason).
    For privilege >= 2, require purpose/scope/retention_seconds/confidence|uncertainty/data_sources.
    """
    if not isinstance(action, dict):
        return False, "Action payload must be a dict"

    name = action.get("name")
    if not _is_nonempty_str(name):
        return False, "Missing or invalid action name"

    privilege = action.get("privilege_level")
    if not isinstance(privilege, int) or privilege < 0 or privilege > 3:
        return False, "Invalid privilege level"

    if privilege < 2:
        return True, "ok"

    if not _is_nonempty_str(action.get("purpose")):
        return False, "Missing purpose (required for privilege >= 2)"

    scope = action.get("scope")
    if not (_is_nonempty_str(scope) or isinstance(scope, dict)):
        return False, "Missing scope (required for privilege >= 2)"

    retention_seconds = action.get("retention_seconds")
    if not isinstance(retention_seconds, (int, float)):
        return False, "Missing retention_seconds (required for privilege >= 2)"
    if retention_seconds < 0:
        return False, "retention_seconds must be >= 0"

    confidence = action.get("confidence")
    uncertainty = action.get("uncertainty")
    if confidence is None and uncertainty is None:
        return False, "Missing confidence or uncertainty (required for privilege >= 2)"
    if confidence is not None:
        if not isinstance(confidence, (int, float)):
            return False, "Confidence must be a number between 0 and 1"
        if confidence < 0.0 or confidence > 1.0:
            return False, "Confidence must be between 0 and 1"
    if uncertainty is not None:
        if not isinstance(uncertainty, (int, float)):
            return False, "Uncertainty must be a number between 0 and 1"
        if uncertainty < 0.0 or uncertainty > 1.0:
            return False, "Uncertainty must be between 0 and 1"

    data_sources = action.get("data_sources")
    if not isinstance(data_sources, list):
        return False, "Missing data_sources list (required for privilege >= 2)"
    for src in data_sources:
        if not _is_nonempty_str(src):
            return False, "data_sources must contain non-empty strings"

    return True, "ok"
