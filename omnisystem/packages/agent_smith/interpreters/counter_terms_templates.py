from typing import Any, Dict, List

from omnisystem.packages.core.policy.preferences import PreferenceProfile


def generate_counter_terms(negotiation: Dict[str, Any], prefs: PreferenceProfile) -> List[str]:
    if negotiation["decision"] == "ALLOW":
        return []

    terms = []
    if not prefs.allow_sale_of_data:
        terms.append("No sale or sharing of personal data.")
    if not prefs.allow_sensitive_processing:
        terms.append("No sensitive data processing.")
    terms.append(f"Retention limited to {prefs.max_retention_days} days.")
    for item in prefs.require_opt_in_for:
        terms.append(f"Explicit opt-in required for {item}.")
    return terms
