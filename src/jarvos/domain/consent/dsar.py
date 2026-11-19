from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class DSARArtifact:
    kind: str
    path_or_ref: str
    created_at: str


@dataclass
class DSARCase:
    case_id: str
    subject_id: str
    controller: str
    request_type: str
    status: str
    created_at: str
    updated_at: str
    deadlines: Dict[str, str] = field(default_factory=dict)
    owner_claim_summary: Dict[str, str] = field(default_factory=dict)
    artifacts: List[DSARArtifact] = field(default_factory=list)
    notes: str = ""
