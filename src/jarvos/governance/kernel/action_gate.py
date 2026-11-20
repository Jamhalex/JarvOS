from dataclasses import dataclass
from typing import Callable, Dict, List
from urllib.parse import urlparse

from jarvos.governance.kernel.policy import SANCTUARY_CATEGORIES
from jarvos.governance.risk_score import score as risk_score
from jarvos.governance.mode_policy import apply_mode_overrides


HIGH_STAKES_ACTIONS = {"DELETE_ALL", "EXPORT_ALL_RAW", "TRANSFER_DATA"}
EXTERNAL_ACTIONS = {"SEND_HTTP", "SEND_EMAIL", "RUN_AUTOMATION_FLOW"}


@dataclass(frozen=True)
class ActionGateInputs:
    get_mode: Callable[[], str]
    get_site: Callable[[str], Dict]
    create_site: Callable[[str], Dict]
    load_active_pack: Callable[[], Dict]
    is_allowed: Callable[[str, str], bool]
    get_consent: Callable[[str], dict]
    is_consent_valid: Callable[[str], bool]
    log_audit: Callable[..., str]


def _has_sanctuary_tag(params: Dict) -> List[str]:
    tags = []
    for item in params.get("sensitivity_tags") or []:
        tags.append(str(item).lower())
    for item in params.get("categories") or []:
        tags.append(str(item).lower())
    return [tag for tag in tags if tag in SANCTUARY_CATEGORIES]


def _extract_categories(params: Dict) -> List[str]:
    tags = []
    for item in params.get("sensitivity_tags") or []:
        tags.append(str(item).lower())
    for item in params.get("categories") or []:
        tags.append(str(item).lower())
    return tags


def evaluate_action(action_request: Dict, actor_role: str = "jarvos", *, inputs: ActionGateInputs) -> Dict:
    consent_id = str(action_request.get("consent_id", ""))
    confidence = float(action_request.get("confidence") or 0.0)
    scope = str(action_request.get("scope", ""))
    action_type = str(action_request.get("action_type", ""))
    params = action_request.get("params") or {}
    mode = inputs.get_mode()
    overrides = apply_mode_overrides({"mode": mode})

    if not consent_id or not inputs.is_consent_valid(consent_id):
        audit_id = inputs.log_audit(
            what=f"ACTION:{action_type}",
            why="Missing or invalid consent",
            data_used={"consent_id": consent_id},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing or invalid consent", "audit_id": audit_id}

    consent = inputs.get_consent(consent_id)
    consent_scope = str(consent.get("scope", ""))
    if scope and scope.lower() not in consent_scope.lower():
        audit_id = inputs.log_audit(
            what=f"ACTION:{action_type}",
            why="Consent scope mismatch",
            data_used={"scope": scope, "consent_scope": consent_scope},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Consent scope mismatch", "audit_id": audit_id}

    if action_type == "SET_MODE" and actor_role != "user":
        audit_id = inputs.log_audit(
            what=f"ACTION:{action_type}",
            why="Only user can set mode",
            data_used={"actor_role": actor_role},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Role not allowed", "audit_id": audit_id}

    sanctuary_tags = _has_sanctuary_tag(params)
    if sanctuary_tags:
        if not all(tag in consent_scope.lower() for tag in sanctuary_tags):
            audit_id = inputs.log_audit(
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
        audit_id = inputs.log_audit(
            what=f"ACTION:{action_type}",
            why="High-stakes action blocked for role",
            data_used={"actor_role": actor_role},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "High-stakes action blocked", "audit_id": audit_id}

    threshold_high = 0.8 + overrides["min_confidence_delta"]
    threshold_low = 0.5 + overrides["min_confidence_delta"]
    if high_stakes and confidence < threshold_high:
        audit_id = inputs.log_audit(
            what=f"ACTION:{action_type}",
            why="Insufficient confidence for high-stakes action",
            data_used={"confidence": confidence, "mode": mode},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Low confidence", "audit_id": audit_id}

    if not high_stakes and confidence < threshold_low:
        audit_id = inputs.log_audit(
            what=f"ACTION:{action_type}",
            why="Low confidence",
            data_used={"confidence": confidence, "mode": mode},
            decision="DEGRADE",
            confidence=confidence,
        )
        return {"decision": "DEGRADE", "reason": "Low confidence", "audit_id": audit_id}

    audit_id = inputs.log_audit(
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
    *,
    inputs: ActionGateInputs,
) -> Dict:
    action_type = str(plan.get("action_type", ""))
    confidence = float(plan.get("confidence") or 0.0)
    required_scopes = [str(s).lower() for s in capability.get("required_scopes") or []]
    plan_scopes = [str(s).lower() for s in plan.get("scopes") or []]
    target = plan.get("target") or {}
    domain = ""
    if str(target.get("kind", "")).lower() == "http":
        url = str(target.get("url", ""))
        domain = urlparse(url).hostname or ""
    if str(target.get("kind", "")).lower() == "automation":
        url = str(target.get("start_url", ""))
        domain = urlparse(url).hostname or ""
    site_profile = inputs.get_site(domain) if domain else {"trust_tier": "MEDIUM"}
    if domain and not site_profile:
        site_profile = inputs.create_site(domain)
    pack = inputs.load_active_pack()
    risk = risk_score(
        {"action_type": action_type, "payload": plan.get("payload") or {}},
        site_profile,
        pack,
    )
    mode = inputs.get_mode()
    overrides = apply_mode_overrides(
        {
            "mode": mode,
            "action_type": action_type,
            "risk_level": risk["level"],
            "confidence": confidence,
            "sanctuary_hit": False,
        }
    )

    if phase == "execute" and action_type in EXTERNAL_ACTIONS and actor_role != "agent_smith":
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="External action must be executed by Agent Smith",
            data_used={"actor_role": actor_role},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "External actions require Agent Smith", "audit_id": audit_id}

    allowed_caps = set(pack.get("allowed_capabilities") or [])
    if allowed_caps and action_type not in allowed_caps:
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Action not allowed by active policy pack",
            data_used={"allowed_capabilities": list(allowed_caps), "action_type": action_type},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Capability blocked by policy pack", "audit_id": audit_id}

    if required_scopes and not all(scope in plan_scopes for scope in required_scopes):
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Missing required scope in plan",
            data_used={"required_scopes": required_scopes, "plan_scopes": plan_scopes},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing plan scope", "audit_id": audit_id}

    if not consent_id or not inputs.is_consent_valid(consent_id):
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Missing or invalid consent",
            data_used={"consent_id": consent_id},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing or invalid consent", "audit_id": audit_id}

    consent = inputs.get_consent(consent_id)
    consent_scope = str(consent.get("scope", "")).lower()
    if required_scopes and not all(scope in consent_scope for scope in required_scopes):
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Consent scope missing required scopes",
            data_used={"consent_scope": consent_scope, "required_scopes": required_scopes},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Consent scope missing", "audit_id": audit_id}

    allowed_roles = capability.get("allowed_roles") or []
    if allowed_roles and actor_role not in allowed_roles:
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Actor role not allowed",
            data_used={"actor_role": actor_role},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Role not allowed", "audit_id": audit_id}

    min_confidence = float(capability.get("min_confidence_allow") or 0.0)
    min_confidence = min(1.0, max(0.0, min_confidence + overrides["min_confidence_delta"]))
    if risk["level"] == "HIGH":
        min_confidence = min(1.0, min_confidence + 0.05)
    elif risk["level"] == "MEDIUM":
        min_confidence = min(1.0, min_confidence + 0.02)
    if confidence + 1e-9 < min_confidence:
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Confidence below minimum",
            data_used={
                "confidence": confidence,
                "minimum": min_confidence,
                "risk": {"score": risk["score"], "level": risk["level"], "top_factors": risk["breakdown"][:3]},
            },
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Low confidence", "audit_id": audit_id}

    if capability.get("sanctuary_required"):
        sanctuary_tags = _has_sanctuary_tag(plan.get("payload") or {})
        if sanctuary_tags and not all(tag in consent_scope for tag in sanctuary_tags):
            audit_id = inputs.log_audit(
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

    if str(target.get("kind", "")).lower() == "http":
        method = str(target.get("method", ""))
        url = str(target.get("url", ""))
        if not inputs.is_allowed(method, url):
            audit_id = inputs.log_audit(
                what=f"AIRLOCK:{phase}:{action_type}",
                why="HTTP target not allowlisted",
                data_used={"method": method, "url": url},
                decision="REFUSE",
                confidence=confidence,
            )
            return {"decision": "REFUSE", "reason": "HTTP target not allowlisted", "audit_id": audit_id}
    if str(target.get("kind", "")).lower() == "automation":
        url = str(target.get("start_url", ""))
        if url and not inputs.is_allowed("GET", url):
            audit_id = inputs.log_audit(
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

    blocked = set(pack.get("blocked_categories") or [])
    categories = set(_extract_categories(plan.get("payload") or {}))
    if blocked.intersection(categories):
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Blocked category in active policy pack",
            data_used={"blocked": list(blocked), "categories": list(categories)},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Blocked category", "audit_id": audit_id}

    if risk["recommended"] == "REFUSE":
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Risk score recommends refuse",
            data_used={"risk": {"score": risk["score"], "level": risk["level"], "top_factors": risk["breakdown"][:3]}},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Risk refused", "audit_id": audit_id}

    if phase == "approve" and not approval_token:
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="Missing approval token",
            data_used={"plan_id": plan.get("plan_id")},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "Missing approval token", "audit_id": audit_id}
    if phase == "approve" and overrides["require_nanny_approval"]:
        if action_type in ("SEND_HTTP", "SEND_EMAIL", "RUN_AUTOMATION_FLOW") and approval_token != "APPROVE_NANNY":
            audit_id = inputs.log_audit(
                what=f"AIRLOCK:{phase}:{action_type}",
                why="NANNY mode requires APPROVE_NANNY",
                data_used={"mode": mode},
                decision="REFUSE",
                confidence=confidence,
            )
            return {"decision": "REFUSE", "reason": "Nanny approval required", "audit_id": audit_id}
    if phase == "approve" and risk["level"] == "HIGH" and approval_token != "APPROVE_HIGH":
        audit_id = inputs.log_audit(
            what=f"AIRLOCK:{phase}:{action_type}",
            why="High-risk action requires APPROVE_HIGH",
            data_used={"risk": {"score": risk["score"], "level": risk["level"]}},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "reason": "High-risk approval required", "audit_id": audit_id}

    audit_id = inputs.log_audit(
        what=f"AIRLOCK:{phase}:{action_type}",
        why="Airlock gate allowed",
        data_used={
            "action_type": action_type,
            "capability_id": capability.get("capability_id"),
            "risk": {"score": risk["score"], "level": risk["level"], "top_factors": risk["breakdown"][:3]},
        },
        decision="ALLOW",
        confidence=confidence,
    )
    return {"decision": "ALLOW", "reason": "Allowed", "audit_id": audit_id}



def evaluate_automation(plan: dict, read_preferences, *, inputs: ActionGateInputs) -> dict:
    payload = plan.get("payload") or {}
    flow = payload.get("flow_spec") or {}
    start_url = str(flow.get("start_url", ""))
    if start_url and not inputs.is_allowed("GET", start_url):
        return {
            "decision": "REFUSE", "reason": "Automation flow start_url not allowlisted",
            "data_used": {"start_url": start_url},
        }
    for step in flow.get("steps") or []:
        if str(step.get("type", "")).upper() == "NAVIGATE":
            url = str(step.get("url") or "")
            if url and not inputs.is_allowed("GET", url):
                return {
                    "decision": "REFUSE", "reason": "Automation navigate not allowlisted",
                    "data_used": {"url": url},
                }

    prefs = read_preferences()
    pack = inputs.load_active_pack()
    overrides = apply_mode_overrides({"mode": inputs.get_mode()})
    domain = str(flow.get("domain") or "")
    site = inputs.get_site(domain) if domain else {}
    if domain and not site:
        site = inputs.create_site(domain)
    risk = risk_score({"action_type": plan.get("action_type", ""), "payload": payload}, site, pack)
    high_risk = risk["level"] == "HIGH"
    scopes = plan.get("scopes") or []
    mode = str(flow.get("mode") or "READ_ONLY").upper()
    if overrides.get("force_automation_read_only"):
        mode = "READ_ONLY"
    if mode == "SUBMIT_ENABLED" and high_risk and not payload.get("risk_override"):
        return {
            "decision": "REFUSE", "reason": "High-risk automation blocks SUBMIT_ENABLED",
            "data_used": {"risk": {"score": risk["score"], "level": risk["level"]}},
        }

    ttl = int(payload.get("ttl_minutes") or pack.get("session_ttl_minutes", 60))
    if overrides.get("session_ttl_override"):
        ttl = int(overrides["session_ttl_override"])
    controls = {
        "allow_use": not high_risk and ("external.session.use" in scopes or bool(prefs.get("allow_reuse_minutes", 0))),
        "allow_save": "external.session.save" in scopes,
        "ttl_minutes": ttl,
        "manual_confirm": bool(payload.get("manual_confirm")),
    }
    return {
        "decision": "ALLOW", "reason": "Automation preflight passed",
        "flow_spec": {**flow, "session_controls": controls, "mode": mode},
    }
