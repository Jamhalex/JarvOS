"""JarvOS heartbeat runtime loop helpers."""

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from omnisystem.packages.core.consent_audit import (
    create_consent,
    get_consent,
    is_consent_revoked,
    is_consent_valid,
    log_audit,
)
from omnisystem.packages.core.experiments.frankenstein import kill_switch_engaged
from omnisystem.packages.core.kernel.action_gate import HIGH_STAKES_ACTIONS
from omnisystem.packages.core.kernel.audit import write_audit
from omnisystem.packages.core.kernel.policy import HIGH_STAKES_EVENTS, PolicyEngine, evaluate_event
from omnisystem.packages.core.kernel.schema import validate_action_schema
from omnisystem.packages.core.policy.sensitivity import SENSITIVE_TAGS, is_sanctuary
from omnisystem.packages.jarvos.registry import ActionRegistry
from omnisystem.packages.jarvos.runtime_state import load_state, persist_state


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


@dataclass
class HeartbeatResult:
    """Outcome payload for a heartbeat turn."""

    decision: str
    reason: str
    action_type: str
    output: Any
    audit_id: str
    confidence: float
    high_stakes: bool
    sanctuary_hit: bool
    sensitivity: Dict[str, Any]
    policy: Dict[str, Any]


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


def _retention_seconds(retention: str) -> int:
    if not retention:
        return 0
    value = retention.strip().lower()
    if value in {"session", "none"}:
        return 0
    if value.endswith("d"):
        try:
            return int(value[:-1]) * 86400
        except ValueError:
            return 0
    if value.endswith("h"):
        try:
            return int(value[:-1]) * 3600
        except ValueError:
            return 0
    return 0


def _intent_payload(request: HeartbeatRequest, action_type: str, high_stakes: bool) -> Dict[str, Any]:
    privilege_level = 2 if high_stakes else 1
    payload = {
        "name": action_type,
        "privilege_level": privilege_level,
        "purpose": request.purpose,
        "scope": request.scope,
        "retention_seconds": _retention_seconds(request.retention),
        "confidence": request.confidence,
        "data_sources": ["user_input"],
        "channel": request.source,
    }
    return payload


def _policy_check(
    action: Dict[str, Any],
    event: Dict[str, Any],
    consent_scope: str,
    consent_id: str,
    high_stakes: bool,
) -> Tuple[str, str, Dict[str, Any]]:
    policy_engine = PolicyEngine()
    allowed = policy_engine.evaluate(action)
    if not allowed.allowed:
        return "REFUSE", allowed.reason, {"engine": "policy_engine", "detail": allowed.reason}

    if high_stakes and not consent_id:
        return "REFUSE", "Consent required for high-stakes action", {
            "engine": "policy_event",
            "detail": "missing_consent",
        }

    event_decision = evaluate_event(event, consent_id, actor_role="user", consent_scope=consent_scope)
    return event_decision["decision"], event_decision["reason"], event_decision


def _write_audit(audit_path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(audit_path) or ".", exist_ok=True)
    write_audit(audit_path, "HEARTBEAT", payload)


def run_heartbeat(
    request: HeartbeatRequest,
    registry: ActionRegistry,
    audit_path: str,
) -> HeartbeatResult:
    """Run a single heartbeat turn and return the outcome."""
    if kill_switch_engaged():
        audit_id = log_audit(
            what="KILL_SWITCH",
            why="Kill switch engaged",
            data_used={"source": "heartbeat", "action_type": request.action_type},
            decision="PAUSE",
            confidence=1.0,
        )
        state_update = {
            "turn": int(load_state().get("turn", 0)) + 1,
            "last_input": normalize_input(request.text),
            "last_action_type": "KILL_SWITCH",
            "last_decision": "PAUSED",
            "last_audit_id": audit_id,
        }
        persist_state(state_update)
        return HeartbeatResult(
            decision="REFUSE",
            reason="Kill switch engaged; system paused.",
            action_type="KILL_SWITCH",
            output="Kill switch engaged. System paused.",
            audit_id=audit_id,
            confidence=1.0,
            high_stakes=False,
            sanctuary_hit=False,
            sensitivity={"tags": [], "confidence": 0.0},
            policy={"kill_switch": True},
        )
    state = load_state()
    normalized = normalize_input(request.text)
    action_type = _choose_action_type(normalized, request.action_type)
    if action_type == "WRITE_FILE" and isinstance(request.params, dict):
        path = str(request.params.get("path", "")).strip()
        mode = str(request.params.get("mode", "write")).strip().lower()
        verb = "append" if mode == "append" else "write"
        normalized = f"{verb} {path} [redacted]".strip()
    sensitivity = classify_text(normalized)
    tags = sensitivity.get("tags") or []
    consent_provided = request.consent_provided or bool(request.consent_id)
    if consent_provided and not request.consent_id:
        request.consent_id = create_consent(
            purpose=request.purpose,
            scope=request.scope,
            retention=request.retention,
            source=request.source,
        )
    high_stakes = action_type in HIGH_STAKES_ACTIONS or action_type in HIGH_STAKES_EVENTS or bool(
        set(tags).intersection(SENSITIVE_TAGS)
    )
    if high_stakes and not request.action_type and request.confidence >= 0.9:
        request.confidence = 0.6

    action = _intent_payload(request, action_type, high_stakes)
    ok, reason = validate_action_schema(action)
    policy_detail: Dict[str, Any] = {"schema_ok": ok}
    preflight_error = ""
    if isinstance(request.params, dict):
        preflight_error = str(request.params.get("preflight_error", "")).strip()
    if preflight_error:
        decision = "REFUSE"
        outcome_reason = preflight_error
        policy_detail["preflight_error"] = preflight_error
    elif not ok:
        decision = "REFUSE"
        outcome_reason = reason
    elif not consent_provided and (high_stakes or tags):
        decision = "REFUSE"
        outcome_reason = "Consent metadata required for sensitive or high-stakes action"
        policy_detail["consent_required"] = True
    elif request.consent_id and is_consent_revoked(request.consent_id):
        decision = "REFUSE"
        outcome_reason = "Consent revoked"
        policy_detail["consent_revoked"] = True
    else:
        consent_scope = ""
        if request.consent_id:
            if not is_consent_valid(request.consent_id):
                decision = "REFUSE"
                outcome_reason = "Missing or invalid consent"
                policy_detail["consent_valid"] = False
            else:
                consent = get_consent(request.consent_id)
                consent_scope = str(consent.get("scope", ""))
                decision, outcome_reason, policy_detail = _policy_check(
                    action,
                    {"event_type": action_type, "payload": {"tags": tags}, "confidence": request.confidence},
                    consent_scope=consent_scope,
                    consent_id=request.consent_id,
                    high_stakes=high_stakes,
                )
        else:
            decision, outcome_reason, policy_detail = _policy_check(
                action,
                {"event_type": action_type, "payload": {"tags": tags}, "confidence": request.confidence},
                consent_scope="",
                consent_id="",
                high_stakes=high_stakes,
            )

    output = ""
    if decision == "ALLOW":
        execution = registry.execute(action_type, action, {"input": normalized, "params": request.params})
        if not execution.get("ok", False):
            decision = "REFUSE"
            outcome_reason = execution.get("reason", "Execution refused")
        else:
            output_format = ""
            if isinstance(request.params, dict):
                output_format = str(request.params.get("output_format", ""))
            if output_format == "json" and "output_json" in execution:
                output = execution.get("output_json")
            else:
                output = execution.get("output", "")
    elif decision == "DEGRADE":
        output = "Request acknowledged but not executed (low confidence)."
    else:
        output = "Request refused."

    timestamp = datetime.now(timezone.utc).isoformat()
    consent_revoked = is_consent_revoked(request.consent_id) if request.consent_id else False
    audit_payload = {
        "what": f"HEARTBEAT:{action_type}",
        "why": normalized,
        "data_used": {
            "input": normalized,
            "action_type": action_type,
            "sensitivity": sensitivity,
            "consent_id": request.consent_id,
            "consent": {
                "consent_id": request.consent_id,
                "revoked": consent_revoked,
                "provided": consent_provided,
            },
            "policy": policy_detail,
            "state_snapshot": state,
        },
        "outcome": decision,
        "confidence": request.confidence,
        "timestamp": timestamp,
    }
    audit_id = log_audit(
        what=f"HEARTBEAT:{action_type}",
        why=normalized or "empty input",
        data_used=audit_payload["data_used"],
        decision=decision,
        confidence=request.confidence,
    )
    _write_audit(audit_path, audit_payload)

    state_update = {
        "turn": int(state.get("turn", 0)) + 1,
        "last_input": normalized,
        "last_action_type": action_type,
        "last_decision": decision,
        "last_audit_id": audit_id,
    }
    persist_state(state_update)

    return HeartbeatResult(
        decision=decision,
        reason=outcome_reason,
        action_type=action_type,
        output=output,
        audit_id=audit_id,
        confidence=request.confidence,
        high_stakes=high_stakes,
        sanctuary_hit=is_sanctuary(tags),
        sensitivity=sensitivity,
        policy=policy_detail,
    )
