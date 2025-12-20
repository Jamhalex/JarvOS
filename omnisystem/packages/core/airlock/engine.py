from typing import Any, Dict, Optional

from omnisystem.packages.core.airlock.store import (
    add_audit_id,
    create_plan,
    get_plan,
    list_plans,
    set_consent_id,
    set_status,
)
from omnisystem.packages.core.consent_audit import log_audit


def create_action_plan(
    created_by: str,
    action_type: str,
    purpose: str,
    scopes: list,
    retention: str,
    confidence: float,
    target: Dict[str, Any],
    payload: Dict[str, Any],
    consent_id: str = "",
    capability_id: Optional[str] = None,
) -> Dict[str, Any]:
    plan = create_plan(
        created_by=created_by,
        action_type=action_type,
        capability_id=capability_id or "",
        purpose=purpose,
        scopes=scopes,
        retention=retention,
        confidence=confidence,
        target=target,
        payload=payload,
        consent_id=consent_id,
    )
    audit_id = log_audit(
        what="AIRLOCK_CREATE",
        why="Action plan created",
        data_used={"plan_id": plan["plan_id"], "action_type": action_type},
        decision="ALLOW",
        confidence=confidence,
    )
    add_audit_id(plan["plan_id"], audit_id)
    return {"plan": plan, "audit_id": audit_id}


def preview_action_plan(plan_id: str) -> Dict[str, Any]:
    plan = get_plan(plan_id)
    if not plan:
        audit_id = log_audit(
            what="AIRLOCK_PREVIEW",
            why="Plan not found",
            data_used={"plan_id": plan_id},
            decision="REFUSE",
            confidence=1.0,
        )
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": {}}
    if plan.get("status") not in ("DRAFT", "PREVIEWED"):
        audit_id = log_audit(
            what="AIRLOCK_PREVIEW",
            why="Invalid status for preview",
            data_used={"plan_id": plan_id, "status": plan.get("status")},
            decision="REFUSE",
            confidence=1.0,
        )
        add_audit_id(plan_id, audit_id)
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": plan}
    updated = set_status(plan_id, "PREVIEWED")
    audit_id = log_audit(
        what="AIRLOCK_PREVIEW",
        why="Plan previewed",
        data_used={"plan_id": plan_id},
        decision="ALLOW",
        confidence=updated.get("confidence", 1.0),
    )
    add_audit_id(plan_id, audit_id)
    return {"decision": "ALLOW", "audit_id": audit_id, "plan": updated}


def approve_action_plan(
    plan_id: str, approval_token: str, actor_role: str = "user", consent_id: str = ""
) -> Dict[str, Any]:
    plan = get_plan(plan_id)
    if not plan:
        audit_id = log_audit(
            what="AIRLOCK_APPROVE",
            why="Plan not found",
            data_used={"plan_id": plan_id},
            decision="REFUSE",
            confidence=1.0,
        )
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": {}}
    if plan.get("status") not in ("PREVIEWED", "DRAFT"):
        audit_id = log_audit(
            what="AIRLOCK_APPROVE",
            why="Invalid status for approval",
            data_used={"plan_id": plan_id, "status": plan.get("status")},
            decision="REFUSE",
            confidence=1.0,
        )
        add_audit_id(plan_id, audit_id)
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": plan}
    if consent_id:
        plan = set_consent_id(plan_id, consent_id)
    if not approval_token:
        audit_id = log_audit(
            what="AIRLOCK_APPROVE",
            why="Missing approval token",
            data_used={"plan_id": plan_id},
            decision="REFUSE",
            confidence=float(plan.get("confidence") or 0.0),
        )
        add_audit_id(plan_id, audit_id)
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": plan}
    updated = set_status(plan_id, "APPROVED")
    audit_id = log_audit(
        what="AIRLOCK_APPROVE",
        why="Plan approved",
        data_used={"plan_id": plan_id, "actor_role": actor_role},
        decision="ALLOW",
        confidence=float(plan.get("confidence") or 0.0),
    )
    add_audit_id(plan_id, audit_id)
    return {"decision": "ALLOW", "audit_id": audit_id, "plan": updated}


def execute_action_plan(plan_id: str, actor_role: str = "user") -> Dict[str, Any]:
    plan = get_plan(plan_id)
    if not plan:
        audit_id = log_audit(
            what="AIRLOCK_EXECUTE",
            why="Plan not found",
            data_used={"plan_id": plan_id},
            decision="REFUSE",
            confidence=1.0,
        )
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": {}}
    if plan.get("status") != "APPROVED":
        audit_id = log_audit(
            what="AIRLOCK_EXECUTE",
            why="Plan not approved",
            data_used={"plan_id": plan_id, "status": plan.get("status")},
            decision="REFUSE",
            confidence=1.0,
        )
        add_audit_id(plan_id, audit_id)
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": plan}
    audit_id = log_audit(
        what="AIRLOCK_EXECUTE",
        why="Connector not available",
        data_used={"plan_id": plan_id, "action_type": plan.get("action_type")},
        decision="REFUSE",
        confidence=float(plan.get("confidence") or 0.0),
    )
    add_audit_id(plan_id, audit_id)
    updated = set_status(plan_id, "FAILED")
    return {"decision": "REFUSE", "audit_id": audit_id, "plan": updated}


def cancel_action_plan(plan_id: str) -> Dict[str, Any]:
    plan = get_plan(plan_id)
    if not plan:
        audit_id = log_audit(
            what="AIRLOCK_CANCEL",
            why="Plan not found",
            data_used={"plan_id": plan_id},
            decision="REFUSE",
            confidence=1.0,
        )
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": {}}
    updated = set_status(plan_id, "CANCELLED")
    audit_id = log_audit(
        what="AIRLOCK_CANCEL",
        why="Plan cancelled",
        data_used={"plan_id": plan_id},
        decision="ALLOW",
        confidence=float(updated.get("confidence") or 0.0),
    )
    add_audit_id(plan_id, audit_id)
    return {"decision": "ALLOW", "audit_id": audit_id, "plan": updated}


def list_action_plans() -> Dict[str, Any]:
    return {"plans": list_plans()}
