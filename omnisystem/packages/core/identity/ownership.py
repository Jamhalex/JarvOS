import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from omnisystem.packages.core.identity.profile import IdentityProfile
from omnisystem.packages.core.models.owner_claim import OwnerClaim, OwnerClaimEvidence


KNOWN_FOLDERS = ("downloads", "dcim", "documents", "desktop")


def _contains_any(haystack: str, needles: List[str]) -> Tuple[bool, str]:
    for item in needles:
        if item and item.lower() in haystack.lower():
            return True, item
    return False, ""


def _filepath_heuristic(payload: Dict[str, Any]) -> bool:
    path = str(payload.get("path", ""))
    if not path:
        return False
    lowered = path.lower()
    return any(folder in lowered for folder in KNOWN_FOLDERS)


def resolve_owner_claim(event: Dict[str, Any], stored_record: Dict[str, Any], profile: IdentityProfile) -> OwnerClaim:
    payload = event.get("payload") or {}
    created_at = datetime.now(timezone.utc).isoformat()
    evidence: List[OwnerClaimEvidence] = []

    domain = str(payload.get("domain", ""))
    if domain and domain in profile.domains:
        evidence.append(OwnerClaimEvidence(kind="domain", value=domain, weight=0.8))
        return OwnerClaim(
            subject_id=profile.subject_id,
            claim_type="DOMAIN_MATCH",
            evidence=evidence,
            confidence=0.8,
            created_at=created_at,
            notes="Domain present in profile.",
        )

    email = str(payload.get("email", ""))
    if email and email in profile.emails:
        evidence.append(OwnerClaimEvidence(kind="email", value=email, weight=0.95))
        return OwnerClaim(
            subject_id=profile.subject_id,
            claim_type="EMAIL_MATCH",
            evidence=evidence,
            confidence=0.95,
            created_at=created_at,
            notes="Email present in profile.",
        )

    source = str(event.get("source", ""))
    if source in ("phone_backup", "pc_backup"):
        evidence.append(OwnerClaimEvidence(kind="source", value=source, weight=0.9))
        return OwnerClaim(
            subject_id=profile.subject_id,
            claim_type="DEVICE_BACKUP",
            evidence=evidence,
            confidence=0.9,
            created_at=created_at,
            notes="Backup source implies ownership.",
        )

    if _filepath_heuristic(payload):
        path = str(payload.get("path", ""))
        evidence.append(OwnerClaimEvidence(kind="path", value=path, weight=0.6))
        return OwnerClaim(
            subject_id=profile.subject_id,
            claim_type="FILEPATH_HEURISTIC",
            evidence=evidence,
            confidence=0.6,
            created_at=created_at,
            notes="Known personal folder heuristic.",
        )

    return OwnerClaim(
        subject_id=profile.subject_id,
        claim_type="FILEPATH_HEURISTIC",
        evidence=[],
        confidence=0.0,
        created_at=created_at,
        notes="No ownership evidence found.",
    )
