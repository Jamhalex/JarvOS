from typing import Any, Dict, List


def generate_recommendations(features: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    recs: List[Dict[str, Any]] = []
    has_tracking_spike = any(f.get("feature_type") == "TRACKING_SPIKE" for f in features)
    has_retention_risk = any(f.get("feature_type") == "RETENTION_RISK" for f in features)

    if has_tracking_spike:
        recs.append(
            {
                "id": "pack_child_safe",
                "type": "POLICY_PACK",
                "message": "Tracking spike detected; consider switching to child_safe pack.",
                "changes": {"pack": "child_safe"},
                "requires_approval": True,
            }
        )
        recs.append(
            {
                "id": "session_ttl_low",
                "type": "SESSION_TTL",
                "message": "High tracking activity; reduce session reuse TTL to 10 minutes.",
                "changes": {"session_ttl_minutes": 10},
                "requires_approval": True,
            }
        )
    if has_retention_risk:
        recs.append(
            {
                "id": "pack_finance",
                "type": "POLICY_PACK",
                "message": "Long retention detected; consider finance pack.",
                "changes": {"pack": "finance"},
                "requires_approval": True,
            }
        )

    return recs
