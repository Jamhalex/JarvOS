from typing import Dict

from omnisystem.packages.core.identity.profile import IdentityProfile


def _format_identity(profile: IdentityProfile) -> str:
    parts = []
    if profile.names:
        parts.append(f"Name: {profile.names[0]}")
    if profile.emails:
        parts.append(f"Email: {profile.emails[0]}")
    if profile.phones:
        parts.append(f"Phone: {profile.phones[0]}")
    return "\n".join(parts) if parts else "Name/Email/Phone: (provided upon request)"


def _format_owner_claim(case: Dict) -> str:
    summary = case.get("owner_claim_summary") or {}
    evidence = summary.get("evidence_preview") or []
    evidence_lines = []
    for item in evidence:
        evidence_lines.append(f"- {item.get('kind')}: {item.get('value')}")
    evidence_text = "\n".join(evidence_lines) if evidence_lines else "- evidence: (none)"
    return (
        f"Claim type: {summary.get('claim_type')}\n"
        f"Confidence: {summary.get('confidence')}\n"
        f"Evidence preview:\n{evidence_text}"
    )


def generate_dsar_template(case: Dict, profile: IdentityProfile) -> str:
    identity_block = _format_identity(profile)
    owner_claim_block = _format_owner_claim(case)
    request_type = case.get("request_type", "ACCESS")
    controller = case.get("controller", "Controller")
    case_id = case.get("case_id", "")

    header = f"Data Subject Request ({request_type})\nCase ID: {case_id}\n"
    greeting = f"To the {controller} Privacy Team,"
    body = (
        "I am submitting a data subject request. Please provide a response in a "
        "machine-readable format. This request applies to all personal data associated "
        "with my identity, accounts, devices, and identifiers.\n\n"
        "Please confirm receipt and inform me of any additional steps required."
    )
    legal = (
        "This request is made under applicable privacy and data protection laws. "
        "If you require further verification, please respond with the minimum "
        "necessary information needed to validate my identity."
    )
    basis = (
        "Basis of authorization (ownership claim summary):\n"
        f"{owner_claim_block}"
    )
    signature = "Sincerely,\n" + identity_block

    return "\n\n".join([header, greeting, body, legal, basis, signature])
