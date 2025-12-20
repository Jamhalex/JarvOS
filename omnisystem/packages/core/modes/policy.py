from typing import Dict

from omnisystem.packages.core.modes.mode_types import Modes


def apply_mode_overrides(context: Dict) -> Dict:
    mode = str(context.get("mode") or Modes.READ_ONLY.value)
    overrides = {
        "min_confidence_delta": 0.0,
        "force_automation_read_only": False,
        "session_ttl_override": None,
        "decision_bias": None,
        "require_nanny_approval": False,
    }
    if mode == Modes.NANNY.value:
        overrides["min_confidence_delta"] = 0.1
        overrides["force_automation_read_only"] = True
        overrides["session_ttl_override"] = 15
        overrides["decision_bias"] = "REFUSE"
        overrides["require_nanny_approval"] = True
    if mode == Modes.MEMORY_ANALYSIS.value:
        overrides["force_automation_read_only"] = True
    if mode == Modes.FREE.value:
        overrides["min_confidence_delta"] = -0.05
    return overrides
