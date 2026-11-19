from dataclasses import dataclass, field
from typing import List


@dataclass
class PreferenceProfile:
    allow_categories: List[str] = field(default_factory=lambda: ["necessary"])
    block_categories: List[str] = field(
        default_factory=lambda: ["marketing", "tracking", "third_party_sharing"]
    )
    max_retention_days: int = 30
    allow_sale_of_data: bool = False
    allow_sensitive_processing: bool = False
    require_opt_in_for: List[str] = field(
        default_factory=lambda: ["ads_personalization", "location", "biometrics"]
    )
    default_decision: str = "DEGRADE"
