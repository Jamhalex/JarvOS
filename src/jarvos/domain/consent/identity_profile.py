from dataclasses import dataclass, field
from typing import List


@dataclass
class IdentityProfile:
    subject_id: str = "miami"
    names: List[str] = field(default_factory=list)
    emails: List[str] = field(default_factory=list)
    phones: List[str] = field(default_factory=list)
    devices: List[str] = field(default_factory=list)
    domains: List[str] = field(default_factory=list)
