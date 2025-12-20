from typing import Dict, List

from omnisystem.packages.core.consent_audit import get_consent, is_consent_valid, log_audit
from omnisystem.packages.core.kernel.policy import SANCTUARY_CATEGORIES
from omnisystem.packages.core.policy.allowlist import is_allowed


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


def evaluate_airlock_action(
    plan: Dict,
    capability: Dict,
    consent_id: str,
    actor_role: str,
    approval_token: str,
    phase: str,
) -> Dict:
    action_type = str(plan.get("action_type", ""))
    confidence = float(plan.get("confidence") or 0.0)
    required_scopes = [str(s).lower() for s in capability.get("required_scopes") or []]
    plan_scopes = [str(s).lower() for s in plan.get("scopes") or []]

    if required_scopes and not all(scope in plan_scopes for scope in required_scopes):
        audit_id = log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Missing required scope in plan",
            data_used={"required_scopes": required_scopes, "plan_scopes": plan_scopes},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing plan scope", "audit_id": audit_id}

    if not consent_id or not is_consent_valid(consent_id):
        audit_id = log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Missing or invalid consent",
            data_used={"consent_id": consent_id},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing or invalid consent", "audit_id": audit_id}

    consent = get_consent(consent_id)
    consent_scope = str(consent.get("scope", "")).lower()
    if required_scopes and not all(scope in consent_scope for scope in required_scopes):
        audit_id = log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Consent scope missing required scopes",
            data_used={"consent_scope": consent_scope, "required_scopes": required_scopes},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Consent scope missing", "audit_id": audit_id}

    allowed_roles = capability.get("allowed_roles") or []
    if allowed_roles and actor_role not in allowed_roles:
        audit_id = log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Actor role not allowed",
            data_used={"actor_role": actor_role},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Role not allowed", "audit_id": audit_id}

    min_confidence = float(capability.get("min_confidence_allow") or 0.0)
    if confidence < min_confidence:
        audit_id = log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Confidence below minimum",
            data_used={"confidence": confidence, "minimum": min_confidence},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Low confidence", "audit_id": audit_id}

    if capability.get("sanctuary_required"):
        sanctuary_tags = _has_sanctuary_tag(plan.get("payload") or {})
        if sanctuary_tags and not all(tag in consent_scope for tag in sanctuary_tags):
            audit_id = log_audit(
                what=f"AIRLOCK:{phase}:{action_type}",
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

    target = plan.get("target") or {}
    if str(target.get("kind", "")).lower() == "http":
        method = str(target.get("method", ""))
        url = str(target.get("url", ""))
        if not is_allowed(method, url):
            audit_id = log_audit(
                what=f"AIRLOCK:{phase}:{action_type}",
                why="HTTP target not allowlisted",
                data_used={"method": method, "url": url},
                decision="REFUSE",
                confidence=confidence,
            )
            return {"decision": "REFUSE", "reason": "HTTP target not allowlisted", "audit_id": audit_id}
    if str(target.get("kind", "")).lower() == "automation":
        url = str(target.get("start_url", ""))
        if url and not is_allowed("GET", url):
            audit_id = log_audit(
                what=f"AIRLOCK:{phase}:{action_type}",
                why="Automation start_url not allowlisted",
                data_used={"url": url},
                decision="REFUSE",
                confidence=confidence,
            )
            return {
                "decision": "REFUSE",
                "reason": "Automation start_url not allowlisted",
                "audit_id": audit_id,
            }

    if phase == "approve" and not approval_token:
        audit_id = log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Missing approval token",
            data_used={"plan_id": plan.get("plan_id")},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing approval token", "audit_id": audit_id}

    audit_id = log_audit(
        what=f"AIRLOCK:{phase}:{action_type}",
        why="Airlock gate allowed",
        data_used={"action_type": action_type, "capability_id": capability.get("capability_id")},
        decision="ALLOW",
        confidence=confidence,
    )
    return {"decision": "ALLOW", "reason": "Allowed", "audit_id": audit_id}
