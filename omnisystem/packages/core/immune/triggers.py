from datetime import datetime, timezone
from typing import Any, Dict, List


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def evaluate_triggers(
    twin_features: List[Dict[str, Any]],
    site_profiles: List[Dict[str, Any]],
    context_pack: Dict[str, Any],
    subject_id: str = "miami",
) -> List[Dict[str, Any]]:
    interventions: List[Dict[str, Any]] = []

    for feature in twin_features:
        if feature.get("feature_type") == "TRACKING_SPIKE":
            interventions.append(
                {
                    "intervention_id": "",
                    "created_at": _now(),
                    "subject_id": subject_id,
                    "trigger_type": "TRACKING_SPIKE",
                    "evidence": {
                        "feature_ids": [feature.get("feature_id")],
                        "item_ids": feature.get("sources") or [],
                        "metrics": feature.get("value") or {},
                    },
                    "suggested_actions": [
                        {"type": "REQUIRE_CONFIRM", "params": {"reason": "tracking_spike"}},
                        {"type": "LIMIT_SESSION", "params": {"minutes": 10}},
                    ],
                    "status": "SUGGESTED",
                    "deletable": True,
                }
            )
        if feature.get("feature_type") == "CONSENT_PATTERN":
            decisions = (feature.get("value") or {}).get("decisions") or {}
            total = sum(int(v) for v in decisions.values())
            if total >= 10:
                interventions.append(
                    {
                        "intervention_id": "",
                        "created_at": _now(),
                        "subject_id": subject_id,
                        "trigger_type": "CONSENT_FATIGUE",
                        "evidence": {
                            "feature_ids": [feature.get("feature_id")],
                            "item_ids": feature.get("sources") or [],
                            "metrics": {"decision_total": total},
                        },
                        "suggested_actions": [
                            {"type": "REQUIRE_CONFIRM", "params": {"reason": "consent_fatigue"}},
                        ],
                        "status": "SUGGESTED",
                        "deletable": True,
                    }
                )

    for site in site_profiles:
        if site.get("trust_tier") == "LOW":
            interventions.append(
                {
                    "intervention_id": "",
                    "created_at": _now(),
                    "subject_id": subject_id,
                    "trigger_type": "HIGH_RISK_DOMAIN",
                    "domain": site.get("domain"),
                    "evidence": {
                        "feature_ids": [],
                        "item_ids": [],
                        "metrics": site.get("signals") or {},
                    },
                    "suggested_actions": [
                        {"type": "COOLDOWN", "params": {"hours": 24}},
                        {"type": "DISABLE_AUTOMATION", "params": {"mode": "SUBMIT_ENABLED"}},
                    ],
                    "status": "SUGGESTED",
                    "deletable": True,
                }
            )

    return interventions
