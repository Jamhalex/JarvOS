from typing import Dict, List

from omnisystem.packages.core.consent_audit import get_consent, is_consent_valid, log_audit
from omnisystem.packages.core.kernel.policy import SANCTUARY_CATEGORIES


HIGH_STAKES_ACTIONS = {"DELETE_ALL", "EXPORT_ALL_RAW", "TRANSFER_DATA"}


def _has_sanctuary_tag(params: Dict) -> List[str]:
    tags = []
    for item in params.get("sensitivity_tags") or []:
        tags.append(str(item).lower())
    for item in params.get("categories") or []:
        tags.append(str(item).lower())
    return [tag for tag in tags if tag in SANCTUARY_CATEGORIES]


def evaluate_action(action_request: Dict, actor_role: str = "jarvos") -> Dict:
    consent_id = str(action_request.get("consent_id", ""))
    confidence = float(action_request.get("confidence") or 0.0)
    scope = str(action_request.get("scope", ""))
    action_type = str(action_request.get("action_type", ""))
    params = action_request.get("params") or {}

    if not consent_id or not is_consent_valid(consent_id):
        audit_id = log_audit(
            what=f"ACTION:{action_type}",
            why="Missing or invalid consent",
            data_used={"consent_id": consent_id},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing or invalid consent", "audit_id": audit_id}

    consent = get_consent(consent_id)
    consent_scope = str(consent.get("scope", ""))
    if scope and scope.lower() not in consent_scope.lower():
        audit_id = log_audit(
            what=f"ACTION:{action_type}",
            why="Consent scope mismatch",
            data_used={"scope": scope, "consent_scope": consent_scope},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Consent scope mismatch", "audit_id": audit_id}

    sanctuary_tags = _has_sanctuary_tag(params)
    if sanctuary_tags:
        if not all(tag in consent_scope.lower() for tag in sanctuary_tags):
            audit_id = log_audit(
                what=f"ACTION:{action_type}",
                why="Sanctuary tag requires explicit consent scope",
                data_used={"tags": sanctuary_tags},
                decision="REFUSE",
                confidence=confidence,
            )
            return {
                "decision": "REFUSE",
                "reason": "Sanctuary tag requires explicit consent scope",
                "audit_id": audit_id,
            }

    high_stakes = action_type in HIGH_STAKES_ACTIONS
    if high_stakes and actor_role != "user":
        audit_id = log_audit(
            what=f"ACTION:{action_type}",
            why="High-stakes action blocked for role",
            data_used={"actor_role": actor_role},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "High-stakes action blocked", "audit_id": audit_id}

    if high_stakes and confidence < 0.8:
        audit_id = log_audit(
            what=f"ACTION:{action_type}",
            why="Insufficient confidence for high-stakes action",
            data_used={"confidence": confidence},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Low confidence", "audit_id": audit_id}

    if not high_stakes and confidence < 0.5:
        audit_id = log_audit(
            what=f"ACTION:{action_type}",
            why="Low confidence",
            data_used={"confidence": confidence},
            decision="DEGRADE",
            confidence=confidence,
        )
        return {"decision": "DEGRADE", "reason": "Low confidence", "audit_id": audit_id}

    audit_id = log_audit(
        what=f"ACTION:{action_type}",
        why="Action allowed",
        data_used={"action_type": action_type},
        decision="ALLOW",
        confidence=confidence,
    )
    return {"decision": "ALLOW", "reason": "Action allowed", "audit_id": audit_id}
