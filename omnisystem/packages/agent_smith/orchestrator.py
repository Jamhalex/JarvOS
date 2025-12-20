from typing import Any, Dict

from omnisystem.packages.agent_smith.shared.event import AgentSmithEvent, event_from_dict
from omnisystem.packages.core.consent_audit import create_consent, log_audit
from omnisystem.packages.data_core.store import store_record


def handle_event(event: Any) -> Dict[str, Any]:
    if isinstance(event, AgentSmithEvent):
        e = event
    else:
        e = event_from_dict(event)

    consent_id = create_consent(e.purpose, e.scope, e.retention, e.source)
    decision = "ALLOW" if e.confidence >= 0.5 else "DEGRADE"
    data_used = {"event_type": e.event_type, "payload_keys": list(e.payload.keys())}
    audit_id = log_audit(
        what=f"{e.event_type}:{e.event_id}",
        why=e.purpose,
        data_used=data_used,
        decision=decision,
        confidence=e.confidence,
    )
    stored_id = store_record(
        {
            "record_id": "",
            "owner_claim": "miami",
            "event_id": e.event_id,
            "event_type": e.event_type,
            "timestamp": e.timestamp,
            "source": e.source,
            "purpose": e.purpose,
            "scope": e.scope,
            "retention": e.retention,
            "confidence": e.confidence,
            "payload": e.payload,
            "consent_id": consent_id,
            "audit_id": audit_id,
            "decision": decision,
        }
    )

    return {
        "status": "ok",
        "decision": decision,
        "consent_id": consent_id,
        "audit_id": audit_id,
        "stored_id": stored_id,
        "message": f"Event {e.event_type} recorded with decision {decision}.",
    }
