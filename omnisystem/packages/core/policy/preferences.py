import json
import os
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


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _prefs_path() -> str:
    runtime_dir = _runtime_dir()
    return os.path.join(runtime_dir, "prefs", "profile.json")


def load_preferences() -> PreferenceProfile:
    path = _prefs_path()
    if not os.path.exists(path):
        return PreferenceProfile()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return PreferenceProfile(
        allow_categories=list(data.get("allow_categories") or ["necessary"]),
        block_categories=list(
            data.get("block_categories")
            or ["marketing", "tracking", "third_party_sharing"]
        ),
        max_retention_days=int(data.get("max_retention_days") or 30),
        allow_sale_of_data=bool(data.get("allow_sale_of_data", False)),
        allow_sensitive_processing=bool(data.get("allow_sensitive_processing", False)),
        require_opt_in_for=list(
            data.get("require_opt_in_for")
            or ["ads_personalization", "location", "biometrics"]
        ),
        default_decision=str(data.get("default_decision") or "DEGRADE"),
    )


def save_preferences(profile: PreferenceProfile) -> None:
    path = _prefs_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {
        "allow_categories": profile.allow_categories,
        "block_categories": profile.block_categories,
        "max_retention_days": profile.max_retention_days,
        "allow_sale_of_data": profile.allow_sale_of_data,
        "allow_sensitive_processing": profile.allow_sensitive_processing,
        "require_opt_in_for": profile.require_opt_in_for,
        "default_decision": profile.default_decision,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, indent=2)
