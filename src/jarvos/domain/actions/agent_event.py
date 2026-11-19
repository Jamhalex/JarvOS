from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class AgentSmithEvent:
    event_id: str
    event_type: str
    timestamp: str
    source: str
    purpose: str
    scope: str
    retention: str
    confidence: float
    payload: Dict[str, Any]


def event_from_dict(raw: Dict[str, Any]) -> AgentSmithEvent:
    return AgentSmithEvent(
        event_id=str(raw.get("event_id", "")),
        event_type=str(raw.get("event_type", "")),
        timestamp=str(raw.get("timestamp", "")),
        source=str(raw.get("source", "")),
        purpose=str(raw.get("purpose", "")),
        scope=str(raw.get("scope", "")),
        retention=str(raw.get("retention", "")),
        confidence=float(raw.get("confidence", 0.0)),
        payload=dict(raw.get("payload") or {}),
    )
