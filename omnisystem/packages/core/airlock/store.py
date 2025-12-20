import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _plans_path() -> str:
    runtime_dir = _runtime_dir()
    return os.path.join(runtime_dir, "airlock", "plans.jsonl")


def _load_plans() -> List[Dict[str, Any]]:
    path = _plans_path()
    if not os.path.exists(path):
        return []
    plans: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                plans.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return plans


def _write_plans(plans: List[Dict[str, Any]]) -> None:
    path = _plans_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for plan in plans:
            f.write(json.dumps(plan, ensure_ascii=True) + "\n")


def create_plan(
    created_by: str,
    action_type: str,
    capability_id: str,
    purpose: str,
    scopes: List[str],
    retention: str,
    confidence: float,
    target: Dict[str, Any],
    payload: Dict[str, Any],
    consent_id: str = "",
) -> Dict[str, Any]:
    plan_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    plan = {
        "plan_id": plan_id,
        "created_at": now,
        "created_by": created_by,
        "action_type": action_type,
        "capability_id": capability_id,
        "status": "DRAFT",
        "purpose": purpose,
        "scopes": scopes,
        "retention": retention,
        "confidence": confidence,
        "target": target,
        "payload": payload,
        "approvals": [],
        "execution": {"executed_at": "", "result": {}, "error": ""},
        "linked": {"consent_id": consent_id, "audit_ids": [], "data_core_item_ids": []},
    }
    plans = _load_plans()
    plans.append(plan)
    _write_plans(plans)
    return plan


def list_plans() -> List[Dict[str, Any]]:
    return _load_plans()


def get_plan(plan_id: str) -> Dict[str, Any]:
    for plan in _load_plans():
        if plan.get("plan_id") == plan_id:
            return plan
    return {}


def _update_plan(plan_id: str, updater) -> Dict[str, Any]:
    plans = _load_plans()
    for idx, plan in enumerate(plans):
        if plan.get("plan_id") == plan_id:
            updated = updater(plan)
            plans[idx] = updated
            _write_plans(plans)
            return updated
    return {}


def set_status(plan_id: str, status: str) -> Dict[str, Any]:
    def _apply(plan: Dict[str, Any]) -> Dict[str, Any]:
        plan["status"] = status
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        return plan

    return _update_plan(plan_id, _apply)


def add_approval(plan_id: str, actor: str) -> Dict[str, Any]:
    def _apply(plan: Dict[str, Any]) -> Dict[str, Any]:
        approval = {
            "approval_id": uuid.uuid4().hex,
            "approved_at": datetime.now(timezone.utc).isoformat(),
            "actor": actor,
        }
        plan.setdefault("approvals", [])
        plan["approvals"].append(approval)
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        return plan

    return _update_plan(plan_id, _apply)


def set_execution(plan_id: str, result: Dict[str, Any], error: str = "") -> Dict[str, Any]:
    def _apply(plan: Dict[str, Any]) -> Dict[str, Any]:
        plan["execution"] = {
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "result": result,
            "error": error,
        }
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        return plan

    return _update_plan(plan_id, _apply)


def add_audit_id(plan_id: str, audit_id: str) -> Dict[str, Any]:
    if not audit_id:
        return get_plan(plan_id)

    def _apply(plan: Dict[str, Any]) -> Dict[str, Any]:
        plan.setdefault("linked", {})
        plan["linked"].setdefault("audit_ids", [])
        if audit_id not in plan["linked"]["audit_ids"]:
            plan["linked"]["audit_ids"].append(audit_id)
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        return plan

    return _update_plan(plan_id, _apply)


def add_data_core_item(plan_id: str, record_id: str) -> Dict[str, Any]:
    if not record_id:
        return get_plan(plan_id)

    def _apply(plan: Dict[str, Any]) -> Dict[str, Any]:
        plan.setdefault("linked", {})
        plan["linked"].setdefault("data_core_item_ids", [])
        if record_id not in plan["linked"]["data_core_item_ids"]:
            plan["linked"]["data_core_item_ids"].append(record_id)
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        return plan

    return _update_plan(plan_id, _apply)


def set_consent_id(plan_id: str, consent_id: str) -> Dict[str, Any]:
    def _apply(plan: Dict[str, Any]) -> Dict[str, Any]:
        plan.setdefault("linked", {})
        plan["linked"]["consent_id"] = consent_id
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        return plan

    return _update_plan(plan_id, _apply)
