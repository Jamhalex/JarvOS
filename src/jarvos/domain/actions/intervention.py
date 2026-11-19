from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class InterventionAction:
    type: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Intervention:
    intervention_id: str
    created_at: str
    subject_id: str
    trigger_type: str
    evidence: Dict[str, Any]
    suggested_actions: List[InterventionAction] = field(default_factory=list)
    status: str = "SUGGESTED"
    domain: Optional[str] = None
    expires_at: Optional[str] = None
    deletable: bool = True
