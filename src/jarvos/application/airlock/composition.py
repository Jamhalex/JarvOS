"""Production Airlock composition keeps external execution disabled."""

from jarvos.infrastructure.storage.audit_journal import log_audit


def execute_action_plan(plan_id: str, actor_role: str = "user") -> dict:
    audit_id = log_audit(
        what="AIRLOCK_EXECUTE",
        why="External execution is disabled",
        data_used={},
        decision="REFUSE",
        confidence=1.0,
    )
    return {"decision": "REFUSE", "audit_id": audit_id, "plan": {}}
