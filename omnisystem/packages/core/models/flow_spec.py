from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class FlowStep:
    type: str
    url: Optional[str] = None
    selector: Optional[str] = None
    value_ref: Optional[str] = None
    note: Optional[str] = None


@dataclass
class FlowSpec:
    flow_id: str
    name: str
    domain: str
    start_url: str
    steps: List[FlowStep] = field(default_factory=list)
    mode: str = "READ_ONLY"
    stop_conditions: List[str] = field(default_factory=list)
    redaction_rules: List[str] = field(default_factory=list)
