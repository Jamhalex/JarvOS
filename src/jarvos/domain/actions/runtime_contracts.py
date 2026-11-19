from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class QueryRequest:
    query: str
    context: Dict[str, Any] = field(default_factory=dict)


@dataclass
class InsightResponse:
    answer: str
    item_ids: List[str]
    audit_id: str
    confidence: float
    uncertainty: str


@dataclass
class ActionRequest:
    action_type: str
    params: Dict[str, Any]
    purpose: str
    scope: str
    retention: str
    confidence: float
    consent_id: str


@dataclass
class ActionResult:
    decision: str
    explanation: str
    audit_id: str
