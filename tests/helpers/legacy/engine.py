from jarvos.paths import repository_path

import os
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from jarvos.governance.airlock.capabilities import (
    find_capability_for_action,
    get_capability,
)
from jarvos.infrastructure.storage.airlock import (
    add_audit_id,
    add_approval,
    add_data_core_item,
    create_plan,
    get_plan,
    list_plans,
    set_consent_id,
    set_execution,
    set_status,
)
from tests.helpers.legacy.consent_audit import log_audit
from tests.helpers.legacy.action_authorization import evaluate_airlock_action, evaluate_automation
from jarvos.infrastructure.storage.policy_packs import set_active_pack
from jarvos.infrastructure.storage.session_vault import (
    get_preferences,
    get_session_metadata,
    set_preferences as set_session_preferences,
)
from jarvos.infrastructure.storage.immune_state import apply_countermeasure
from jarvos.infrastructure.storage.interventions import update_intervention
from jarvos.infrastructure.storage.data_access.data_core import store_record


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
    capability = get_capability(capability_id) if capability_id else None
    if capability is None:
        capability = find_capability_for_action(action_type) or {}
    plan = create_plan(
        created_by=created_by,
        action_type=action_type,
        capability_id=capability.get("capability_id", capability_id or ""),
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
    capability = get_capability(plan.get("capability_id", "")) or {}
    gate = evaluate_airlock_action(
        plan=plan,
        capability=capability,
        consent_id=plan.get("linked", {}).get("consent_id", ""),
        actor_role=actor_role,
        approval_token=approval_token,
        phase="approve",
    )
    add_audit_id(plan_id, gate["audit_id"])
    if gate["decision"] != "ALLOW":
        return {"decision": gate["decision"], "audit_id": gate["audit_id"], "plan": plan}
    updated = set_status(plan_id, "APPROVED")
    updated = add_approval(plan_id, actor_role)
    return {"decision": "ALLOW", "audit_id": gate["audit_id"], "plan": updated}


@dataclass(frozen=True)
class AirlockConnectors:
    send_email: Callable[..., dict]
    send_http: Callable[..., dict]
    run_flow: Callable[[dict], dict]
    redact_headers: Callable[[dict], dict]
    redact_body: Callable[[Any], Any]


def execute_action_plan(
    plan_id: str,
    actor_role: str = "user",
    *,
    connectors: AirlockConnectors,
) -> Dict[str, Any]:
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
    if not plan.get("approvals"):
        audit_id = log_audit(
            what="AIRLOCK_EXECUTE",
            why="Missing approval",
            data_used={"plan_id": plan_id},
            decision="REFUSE",
            confidence=1.0,
        )
        add_audit_id(plan_id, audit_id)
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": plan}

    capability = get_capability(plan.get("capability_id", "")) or {}
    gate = evaluate_airlock_action(
        plan=plan,
        capability=capability,
        consent_id=plan.get("linked", {}).get("consent_id", ""),
        actor_role=actor_role,
        approval_token="",
        phase="execute",
    )
    add_audit_id(plan_id, gate["audit_id"])
    if gate["decision"] != "ALLOW":
        return {"decision": gate["decision"], "audit_id": gate["audit_id"], "plan": plan}

    if capability.get("action_type") == "SEND_EMAIL":
        target = plan.get("target") or {}
        payload = plan.get("payload") or {}
        result = connectors.send_email(
            to=str(target.get("to", "")),
            subject=str(target.get("subject", "")),
            body_text=str(payload.get("body_text", "")),
            attachments=payload.get("attachments") or [],
        )
        artifact_payload = {
            "kind": "email",
            "target": target,
            "payload": {"body_text": payload.get("body_text", ""), "attachments": payload.get("attachments") or []},
            "result": result,
        }
    elif capability.get("action_type") == "SEND_HTTP":
        target = plan.get("target") or {}
        payload = plan.get("payload") or {}
        method = str(target.get("method", "POST") or "POST")
        url = str(target.get("url", ""))
        headers = payload.get("headers") or {}
        body = payload.get("body")
        result = connectors.send_http(method=method, url=url, headers=headers, body=body, timeout=10)
        artifact_payload = {
            "kind": "http",
            "request": {
                "method": method,
                "url": url,
                "headers": connectors.redact_headers(headers),
                "body": connectors.redact_body(body),
            },
            "response": {
                "status": result.get("status"),
                "headers": connectors.redact_headers(result.get("headers") or {}),
                "body": connectors.redact_body(result.get("body")),
            },
        }
    elif capability.get("action_type") == "RUN_AUTOMATION_FLOW":
        preflight = evaluate_automation(plan, get_preferences)
        if preflight["decision"] != "ALLOW":
            audit_id = log_audit(
                what="AIRLOCK_EXECUTE",
                why=preflight["reason"],
                data_used=preflight.get("data_used", {}),
                decision="REFUSE",
                confidence=float(plan.get("confidence") or 0.0),
            )
            add_audit_id(plan_id, audit_id)
            updated = set_status(plan_id, "FAILED")
            return {"decision": "REFUSE", "audit_id": audit_id, "plan": updated}
        flow_spec = preflight["flow_spec"]
        result = connectors.run_flow(flow_spec)
        runtime_dir = os.environ.get(
            "OMNISYSTEM_RUNTIME_DIR",
            repository_path('omnisystem/.runtime'),
        )
        run_audit_id = log_audit(
            what="AUTOMATION_RUN",
            why="Automation flow executed",
            data_used={
                "flow_id": flow_spec.get("flow_id"),
                "run_id": result.get("run_id"),
                "status": result.get("status"),
                "stop_reason": result.get("stop_reason"),
            },
            decision="ALLOW" if result.get("status") == "COMPLETED" else "DEGRADE",
            confidence=float(plan.get("confidence") or 0.0),
        )
        add_audit_id(plan_id, run_audit_id)
        artifact_payload = {
            "kind": "automation",
            "flow_id": flow_spec.get("flow_id"),
            "run_id": result.get("run_id"),
            "status": result.get("status"),
            "stop_reason": result.get("stop_reason"),
            "manual_login_required": result.get("manual_login_required", False),
            "session_saved": result.get("session_saved", False),
            "session_used": result.get("session_used", False),
            "session_summary": get_session_metadata(flow_spec.get("domain", "")) if result.get("session_saved") else {},
            "actions_log_path": os.path.join(
                runtime_dir, "automation", "runs", result.get("run_id", ""), "actions.jsonl"
            ),
            "snapshots": result.get("snapshots"),
            "screenshots": result.get("screenshots"),
        }
    elif capability.get("action_type") == "APPLY_RECOMMENDATION":
        payload = plan.get("payload") or {}
        changes = payload.get("changes") or {}
        applied = {}
        if "pack" in changes:
            pack = set_active_pack(str(changes.get("pack")))
            applied["pack"] = pack.get("name")
        if "session_ttl_minutes" in changes:
            prefs = set_session_preferences(int(changes.get("session_ttl_minutes")))
            applied["session_ttl_minutes"] = prefs.get("allow_reuse_minutes", 0)
        artifact_payload = {"kind": "recommendation_apply", "changes": applied}
    elif capability.get("action_type") == "APPLY_COUNTERMEASURE":
        payload = plan.get("payload") or {}
        action = payload.get("action") or {}
        domain = str(payload.get("domain") or "")
        state = apply_countermeasure(action, domain)
        result = {"status": "COMPLETED", "state": state}
        update_intervention(payload.get("intervention_id", ""), {"status": "APPLIED"})
        log_audit(
            what="immune_countermeasure_applied",
            why="Countermeasure applied",
            data_used={"action": action, "domain": domain},
            decision="ALLOW",
            confidence=float(plan.get("confidence") or 0.0),
        )
        artifact_payload = {"kind": "countermeasure_apply", "action": action, "domain": domain, "state": state}
    else:
        audit_id = log_audit(
            what="AIRLOCK_EXECUTE",
            why="Missing connector for action",
            data_used={"plan_id": plan_id, "action_type": plan.get("action_type")},
            decision="REFUSE",
            confidence=float(plan.get("confidence") or 0.0),
        )
        add_audit_id(plan_id, audit_id)
        updated = set_status(plan_id, "FAILED")
        return {"decision": "REFUSE", "audit_id": audit_id, "plan": updated}

    updated = set_execution(plan_id, result=result)
    updated = set_status(plan_id, "EXECUTED")
    record = {
        "record_id": "",
        "event_id": f"airlock_{plan_id}",
        "event_type": f"AIRLOCK_{plan.get('action_type', '')}",
        "timestamp": updated.get("execution", {}).get("executed_at", ""),
        "source": plan.get("created_by", ""),
        "purpose": plan.get("purpose", ""),
        "scope": ",".join(plan.get("scopes") or []),
        "retention": plan.get("retention", ""),
        "confidence": float(plan.get("confidence") or 0.0),
        "payload": {
            "plan_id": plan_id,
            "capability_id": plan.get("capability_id"),
            "artifact": artifact_payload,
        },
        "consent_id": plan.get("linked", {}).get("consent_id", ""),
        "audit_id": gate["audit_id"],
    }
    record_id = store_record(record, caller="core_airlock")
    add_data_core_item(plan_id, record_id)
    return {"decision": "ALLOW", "audit_id": gate["audit_id"], "plan": updated, "record_id": record_id}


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
