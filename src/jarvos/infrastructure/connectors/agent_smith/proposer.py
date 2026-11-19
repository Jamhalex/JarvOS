import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional


class AgentSmith:
    def __init__(self, actor_id: str = "agent_smith", source: str = "agent_smith") -> None:
        self.actor_id = actor_id
        self.source = source

    def propose_event(
        self,
        event_type: str,
        consent: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
        reason: str = "",
        event_id: Optional[str] = None,
        actor: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        event_id = event_id or f"evt_{uuid.uuid4().hex}"
        timestamp = datetime.now(timezone.utc).isoformat()
        actor_payload = actor or {
            "actor_type": "agent",
            "actor_id": self.actor_id,
            "auth_context": {
                "session": "agent_smith",
                "device": "agent_smith",
                "method": "agent",
                "auth_strength": "system",
            },
        }
        return {
            "event_type": event_type,
            "event_id": event_id,
            "actor": actor_payload,
            "consent": consent,
            "context": context or {},
            "reason": reason,
            "source": self.source,
            "timestamp": timestamp,
        }
