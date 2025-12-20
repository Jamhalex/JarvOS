from typing import Any, Dict, List


def _get_categories(event_or_action: Dict[str, Any]) -> List[str]:
    categories = []
    payload = event_or_action.get("payload") or {}
    for item in payload.get("categories") or []:
        categories.append(str(item).lower())
    for item in payload.get("sensitivity_tags") or []:
        categories.append(str(item).lower())
    return categories


def _is_high_stakes(event_or_action: Dict[str, Any]) -> bool:
    event_type = str(event_or_action.get("event_type", ""))
    action_type = str(event_or_action.get("action_type", ""))
    return event_type in ("DSAR_CREATE", "DSAR_EXPORT_INGEST", "INGEST_FOLDER") or action_type in (
        "SEND_HTTP",
        "SEND_EMAIL",
        "RUN_AUTOMATION_FLOW",
    )


def score(event_or_action: Dict[str, Any], site_profile: Dict[str, Any], context_pack: Dict[str, Any]) -> Dict[str, Any]:
    breakdown: List[Dict[str, Any]] = []
    total = 0

    trust = str(site_profile.get("trust_tier", "UNKNOWN")).upper()
    if trust == "UNKNOWN":
        breakdown.append({"factor": "trust_tier", "points": 10, "reason": "Unknown site"})
        total += 10
    elif trust == "LOW":
        breakdown.append({"factor": "trust_tier", "points": 25, "reason": "Low trust tier"})
        total += 25
    elif trust == "MEDIUM":
        breakdown.append({"factor": "trust_tier", "points": 10, "reason": "Medium trust tier"})
        total += 10

    signals = site_profile.get("signals") or {}
    tos_flags = set(signals.get("tos_flags") or [])
    if "sell_data" in tos_flags:
        breakdown.append({"factor": "tos_flag", "points": 30, "reason": "TOS indicates sell_data"})
        total += 30
    if "share_third_parties" in tos_flags:
        breakdown.append({"factor": "tos_flag", "points": 20, "reason": "TOS indicates third-party sharing"})
        total += 20
    if "long_retention" in tos_flags:
        breakdown.append({"factor": "tos_flag", "points": 15, "reason": "Long retention flagged"})
        total += 15

    retention = int(event_or_action.get("retention_days") or 0)
    if retention > 180:
        breakdown.append({"factor": "retention", "points": 15, "reason": "Retention > 180 days"})
        total += 15

    if _is_high_stakes(event_or_action):
        breakdown.append({"factor": "high_stakes", "points": 30, "reason": "High-stakes action"})
        total += 30
        if trust == "UNKNOWN":
            breakdown.append(
                {
                    "factor": "unknown_high_stakes",
                    "points": 40,
                    "reason": "Unknown site with high-stakes action",
                }
            )
            total += 40

    categories = _get_categories(event_or_action)
    sanctuary = {"health", "finance", "biometric", "child"}
    if any(cat in sanctuary for cat in categories):
        breakdown.append({"factor": "sanctuary", "points": 40, "reason": "Sanctuary category present"})
        total += 40

    total = max(0, min(100, total))
    level = "LOW"
    if total >= 70:
        level = "HIGH"
    elif total >= 40:
        level = "MEDIUM"

    thresholds = context_pack.get("risk_thresholds") or {"degrade": 40, "refuse": 70}
    recommended = "ALLOW"
    if total >= thresholds.get("refuse", 70):
        recommended = "REFUSE"
    elif total >= thresholds.get("degrade", 40):
        recommended = "DEGRADE"

    return {
        "score": total,
        "level": level,
        "breakdown": breakdown,
        "recommended": recommended,
    }
