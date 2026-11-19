from typing import Any, Dict, List


def _rule_from_text(text: str) -> Dict[str, Any]:
    lowered = text.lower()
    clauses: List[Dict[str, Any]] = []
    if "third party" in lowered or "third-party" in lowered or "share" in lowered:
        clauses.append(
            {
                "key": "third_party_sharing",
                "category": "third_party_sharing",
                "claim": "Third-party sharing",
                "risk_level": "high",
                "third_party_sharing": True,
            }
        )
    if "sell" in lowered or "sale" in lowered:
        clauses.append(
            {
                "key": "sale_of_data",
                "category": "sale",
                "claim": "Sale of data",
                "risk_level": "high",
                "third_party_sharing": True,
            }
        )
    if "retention" in lowered or "keep" in lowered:
        clauses.append(
            {
                "key": "retention",
                "category": "retention",
                "claim": "Data retention",
                "risk_level": "medium",
                "retention_days": 365,
            }
        )
    if "ads" in lowered or "personalization" in lowered:
        clauses.append(
            {
                "key": "ads_personalization",
                "category": "marketing",
                "claim": "Ads personalization",
                "risk_level": "medium",
            }
        )
    if "location" in lowered:
        clauses.append(
            {
                "key": "location",
                "category": "sensitive",
                "claim": "Location processing",
                "risk_level": "high",
                "data_categories": ["location"],
            }
        )
    return {"clauses": clauses, "confidence": 0.5}


def extract_clauses(payload: Dict[str, Any]) -> Dict[str, Any]:
    doc_type = str(payload.get("doc_type", "COOKIES"))
    domain = str(payload.get("domain", ""))
    raw_text = str(payload.get("raw_text", "") or "")
    clauses: List[Dict[str, Any]] = []
    confidence = 0.6

    categories = payload.get("categories")
    if isinstance(categories, list):
        for item in categories:
            clauses.append(
                {
                    "key": str(item).lower(),
                    "category": str(item).lower(),
                    "claim": f"Category {item}",
                    "risk_level": "medium" if item not in ("necessary",) else "low",
                    "data_categories": [str(item).lower()],
                }
            )
        confidence = 0.8

    if raw_text:
        rule = _rule_from_text(raw_text)
        clauses.extend(rule["clauses"])
        confidence = max(confidence, rule["confidence"])

    return {
        "doc_type": doc_type,
        "domain": domain,
        "clauses": clauses,
        "confidence": confidence,
    }
