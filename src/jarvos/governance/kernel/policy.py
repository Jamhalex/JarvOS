"""
JarvOS Kernel: Policy Engine

Enforces the JarvOS Constitution.
Every action must be approved or denied here.
"""

from datetime import datetime

from jarvos.governance.sensitivity import SENSITIVE_TAGS


SANCTUARY_CATEGORIES = set(SENSITIVE_TAGS)
HIGH_STAKES_EVENTS = {
    "IMPORT_TAKEOUT_FOLDER",
    "INGEST_PHONE_BACKUP",
    "DSAR_CREATE",
    "DSAR_EXPORT_INGEST",
}


def _event_categories(event: dict) -> set:
    event_type = str(event.get("event_type", ""))
    payload = event.get("payload") or {}
    categories = set()
    if event_type == "COOKIE_ACCEPTED":
        for item in payload.get("categories") or []:
            categories.add(str(item).lower())
    for tag in payload.get("tags") or []:
        categories.add(str(tag).lower())
    for tag in payload.get("sensitivity_tags") or []:
        categories.add(str(tag).lower())
    return categories


def _is_high_stakes(event: dict) -> bool:
    event_type = str(event.get("event_type", ""))
    if event_type in HIGH_STAKES_EVENTS:
        return True
    categories = _event_categories(event)
    return bool(categories.intersection(SANCTUARY_CATEGORIES))


def evaluate_event(event: dict, consent_id: str, actor_role: str, consent_scope: str) -> dict:
    confidence = float(event.get("confidence") or 0.0)
    categories = _event_categories(event)
    high_stakes = _is_high_stakes(event)
    sanctuary_hit = bool(categories.intersection(SANCTUARY_CATEGORIES))

    if sanctuary_hit:
        scope = (consent_scope or "").lower()
        if not all(category in scope for category in categories.intersection(SANCTUARY_CATEGORIES)):
            return {
                "decision": "REFUSE",
                "reason": "Sanctuary category requires explicit consent scope",
                "confidence_used": confidence,
                "high_stakes": high_stakes,
                "sanctuary_hit": True,
            }

    if high_stakes and actor_role != "user":
        return {
            "decision": "REFUSE",
            "reason": "High-stakes event requires user role",
            "confidence_used": confidence,
            "high_stakes": True,
            "sanctuary_hit": sanctuary_hit,
        }

    if high_stakes and confidence < 0.8:
        return {
            "decision": "REFUSE",
            "reason": "Insufficient confidence for high-stakes event",
            "confidence_used": confidence,
            "high_stakes": True,
            "sanctuary_hit": sanctuary_hit,
        }

    if not high_stakes and confidence < 0.5:
        return {
            "decision": "DEGRADE",
            "reason": "Low confidence",
            "confidence_used": confidence,
            "high_stakes": False,
            "sanctuary_hit": sanctuary_hit,
        }

    return {
        "decision": "ALLOW",
        "reason": "Policy check passed",
        "confidence_used": confidence,
        "high_stakes": high_stakes,
        "sanctuary_hit": sanctuary_hit,
    }


class PolicyDecision:
    def __init__(self, allowed: bool, reason: str):
        self.allowed = allowed
        self.reason = reason
        self.timestamp = datetime.utcnow()


class PolicyEngine:
    def _effective_confidence(self, action: dict) -> float:
        confidence = action.get("confidence")
        if isinstance(confidence, (int, float)):
            return float(confidence)

        uncertainty = action.get("uncertainty")
        if isinstance(uncertainty, (int, float)):
            return max(0.0, min(1.0, 1.0 - float(uncertainty)))

        return 1.0

    def evaluate(self, action: dict) -> PolicyDecision:
        """
        Evaluate an action against constitutional rules.

        action must declare:
        - name
        - privilege_level
        """

        privilege = action.get("privilege_level")

        if privilege is None:
            return PolicyDecision(
                allowed=False,
                reason="Missing privilege level declaration"
            )

        if not isinstance(privilege, int) or privilege < 0 or privilege > 3:
            return PolicyDecision(
                allowed=False,
                reason="Invalid privilege level"
            )

        confidence = self._effective_confidence(action)
        if privilege >= 2:
            if confidence < 0.5:
                return PolicyDecision(
                    allowed=False,
                    reason="Insufficient confidence for high-stakes action"
                )

        return PolicyDecision(
            allowed=True,
            reason="Policy check passed"
        )



def evaluate_folder_policy(event, consent_id, actor_role, consent_scope, mode):
    result = evaluate_event(event, consent_id, actor_role, consent_scope)
    decision = result["decision"]
    mode = mode()
    confidence = event["confidence"]
    if mode == "NANNY":
        if decision == "ALLOW" and confidence < 0.8:
            decision = "DEGRADE"
        if decision in ("ALLOW", "DEGRADE") and confidence < 0.6:
            decision = "REFUSE"
    if mode == "FREE" and decision == "DEGRADE" and confidence >= 0.6:
        decision = "ALLOW"
    if mode == "copy":
        scope = consent_scope.lower()
        if "vault_copy" not in scope:
            decision = "REFUSE"
            result["reason"] = "Copy mode requires vault_copy consent scope"
        if confidence < 0.8:
            decision = "REFUSE"
            result["reason"] = "Insufficient confidence for copy mode"
        if any(tag not in scope for tag in event["payload"]["sensitivity_tags"]):
            decision = "REFUSE"
            result["reason"] = "Sanctuary tag requires explicit consent scope"
    return {**result, "decision": decision}
