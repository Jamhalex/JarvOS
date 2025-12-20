from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class SiteSignals:
    trackers_detected_count: int = 0
    third_party_domains: List[str] = field(default_factory=list)
    tos_flags: List[str] = field(default_factory=list)
    dsar_history: Dict[str, int] = field(default_factory=lambda: {"cases": 0, "fulfilled": 0, "rejected": 0})


@dataclass
class SiteProfile:
    domain: str
    trust_tier: str = "UNKNOWN"
    notes: str = ""
    first_seen: str = ""
    last_seen: str = ""
    signals: SiteSignals = field(default_factory=SiteSignals)
