from dataclasses import dataclass, field
from typing import List


@dataclass
class OwnerClaimEvidence:
    kind: str
    value: str
    weight: float


@dataclass
class OwnerClaim:
    subject_id: str
    claim_type: str
    evidence: List[OwnerClaimEvidence] = field(default_factory=list)
    confidence: float = 0.0
    created_at: str = ""
    notes: str = ""
