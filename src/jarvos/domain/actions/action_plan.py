from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class ActionApproval:
    approval_id: str
    approved_at: str
    actor: str


@dataclass
class ActionExecution:
    executed_at: str = ""
    result: Dict[str, Any] = field(default_factory=dict)
    error: str = ""


@dataclass
class ActionPlan:
    plan_id: str
    created_at: str
    created_by: str
    action_type: str
    capability_id: str
    status: str
    purpose: str
    scopes: List[str] = field(default_factory=list)
    retention: str = ""
    confidence: float = 0.0
    target: Dict[str, Any] = field(default_factory=dict)
    payload: Dict[str, Any] = field(default_factory=dict)
    approvals: List[ActionApproval] = field(default_factory=list)
    execution: ActionExecution = field(default_factory=ActionExecution)
    linked: Dict[str, Any] = field(default_factory=dict)
