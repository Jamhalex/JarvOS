from typing import Any, Dict, List

from omnisystem.packages.core.policy.preferences import PreferenceProfile


def negotiate(clause_summary: Dict[str, Any], prefs: PreferenceProfile) -> Dict[str, Any]:
    reasons: List[str] = []
    decision = prefs.default_decision
    clauses = clause_summary.get("clauses") or []

    has_sale = any(c.get("key") == "sale_of_data" or c.get("category") == "sale" for c in clauses)
    has_third_party = any(c.get("key") == "third_party_sharing" for c in clauses)
    has_sensitive = any("sensitive" == c.get("category") for c in clauses)
    categories = {c.get("category") for c in clauses}

    if has_sale and not prefs.allow_sale_of_data:
        reasons.append("Sale/share of data not allowed")
        return {"decision": "REFUSE", "reasons": reasons, "counter_terms": []}

    if has_third_party and not prefs.allow_sale_of_data:
        reasons.append("Third-party sharing not allowed")
        return {"decision": "REFUSE", "reasons": reasons, "counter_terms": []}

    retention = max([c.get("retention_days", 0) or 0 for c in clauses] or [0])
    if retention and retention > prefs.max_retention_days:
        reasons.append("Retention exceeds preference")
        if prefs.default_decision == "REFUSE":
            return {"decision": "REFUSE", "reasons": reasons, "counter_terms": []}
        decision = "DEGRADE"

    if has_sensitive and not prefs.allow_sensitive_processing:
        reasons.append("Sensitive processing not allowed")
        return {"decision": "REFUSE", "reasons": reasons, "counter_terms": []}

    if categories == {"necessary"}:
        reasons.append("Necessary-only categories")
        decision = "ALLOW"

    if categories.intersection(set(prefs.block_categories)):
        reasons.append("Blocked categories present")
        if prefs.default_decision == "REFUSE":
            return {"decision": "REFUSE", "reasons": reasons, "counter_terms": []}
        decision = "DEGRADE"

    return {"decision": decision, "reasons": reasons, "counter_terms": []}
