from typing import Any, Dict, Optional

from omnisystem.packages.core.airlock.engine import create_action_plan


KNOWN_ENDPOINTS = {
    "do_not_sell": {
        "method": "POST",
        "path": "/privacy/opt-out",
        "body": {"request": "do_not_sell"},
    },
    "opt_out_ads": {
        "method": "POST",
        "path": "/privacy/ads/opt-out",
        "body": {"request": "opt_out_ads"},
    },
    "limit_retention": {
        "method": "POST",
        "path": "/privacy/retention/limit",
        "body": {"request": "limit_retention"},
    },
}


def generate_opt_out_plan(
    domain: str,
    plan_type: str,
    confidence: float,
    consent_id: Optional[str],
) -> Dict[str, Any]:
    endpoint = KNOWN_ENDPOINTS.get(plan_type)
    if not endpoint or not domain:
        return {"plan_id": None, "template": _template_for(plan_type, domain)}
    url = f"https://{domain}{endpoint['path']}"
    result = create_action_plan(
        created_by="agent_smith",
        action_type="SEND_HTTP",
        purpose="negotiation reply",
        scopes=["external.send.http"],
        retention="30d",
        confidence=confidence,
        target={"kind": "http", "url": url, "method": endpoint["method"]},
        payload={"headers": {"Content-Type": "application/json"}, "body": endpoint["body"]},
        consent_id=consent_id or "",
        capability_id="http.allowlist",
    )
    return {"plan_id": result["plan"]["plan_id"], "template": None}


def _template_for(plan_type: str, domain: str) -> str:
    target = domain or "<domain>"
    if plan_type == "do_not_sell":
        return f"Request: do not sell or share my data for {target}."
    if plan_type == "opt_out_ads":
        return f"Request: opt out of personalized ads for {target}."
    if plan_type == "limit_retention":
        return f"Request: limit retention to 30 days for {target}."
    return f"Request: opt out of tracking for {target}."
