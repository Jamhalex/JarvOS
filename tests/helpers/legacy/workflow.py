import os
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List

from tests.helpers.legacy.compatibility import (
    create_consent,
    evaluate_event,
    is_consent_valid,
)
from tests.helpers.legacy.consent_audit import log_audit
from jarvos.infrastructure.storage.dsar import (
    add_artifact,
    create_case,
    get_case,
    set_owner_claim_summary,
    update_status,
)
from jarvos.domain.consent.identity_profile import IdentityProfile
from jarvos.infrastructure.storage.data_access.data_core import store_record
from jarvos.infrastructure.storage.reputation import update_dsar_history


def _owner_claim_summary(profile: IdentityProfile) -> Dict[str, Any]:
    if profile.emails:
        return {
            "claim_type": "EMAIL_MATCH",
            "confidence": 0.95,
            "evidence_preview": [{"kind": "email", "value": "<redacted>"}],
        }
    if profile.domains:
        return {
            "claim_type": "DOMAIN_MATCH",
            "confidence": 0.8,
            "evidence_preview": [
                {"kind": "domain", "value": profile.domains[0]},
            ],
        }
    return {
        "claim_type": "FILEPATH_HEURISTIC",
        "confidence": 0.6,
        "evidence_preview": [],
    }


def _zip_inventory(path: str) -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    total_bytes = 0
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            files.append({"name": info.filename, "size": int(info.file_size)})
            total_bytes += int(info.file_size)
    return {"files": files, "summary": {"file_count": len(files), "total_bytes": total_bytes}}


def create_dsar_case(
    subject_id: str,
    controller: str,
    request_type: str,
    consent_scope: str,
    consent_purpose: str,
    consent_retention: str,
    confidence: float,
    actor_role: str,
    profile: IdentityProfile,
) -> Dict[str, Any]:
    consent_id = create_consent(consent_purpose, consent_scope, consent_retention, "cli")
    if not is_consent_valid(consent_id):
        audit_id = log_audit(
            what="DSAR_CREATE",
            why="Consent missing or invalid",
            data_used={"consent_id": consent_id},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "audit_id": audit_id, "case_id": None}

    if "data_rights" not in (consent_scope or "").lower():
        audit_id = log_audit(
            what="DSAR_CREATE",
            why="Consent scope missing data_rights",
            data_used={"consent_id": consent_id, "scope": consent_scope},
            decision="REFUSE",
            confidence=confidence,
        )
        return {"decision": "REFUSE", "audit_id": audit_id, "case_id": None}

    policy = evaluate_event(
        {
            "event_id": "dsar_create",
            "event_type": "DSAR_CREATE",
            "confidence": confidence,
            "payload": {"controller": controller},
        },
        consent_id,
        actor_role,
        consent_scope,
    )
    if policy["decision"] != "ALLOW":
        audit_id = log_audit(
            what="DSAR_CREATE",
            why=policy["reason"],
            data_used={"controller": controller, "policy_reason": policy["reason"]},
            decision=policy["decision"],
            confidence=policy["confidence_used"],
        )
        return {"decision": policy["decision"], "audit_id": audit_id, "case_id": None}

    case_id = create_case(subject_id, controller, request_type)
    summary = _owner_claim_summary(profile)
    set_owner_claim_summary(case_id, summary)
    update_dsar_history(controller, "CREATED")
    audit_id = log_audit(
        what="DSAR_CREATE",
        why="Case created",
        data_used={"case_id": case_id, "owner_claim": summary},
        decision="ALLOW",
        confidence=confidence,
    )
    return {"decision": "ALLOW", "audit_id": audit_id, "case_id": case_id, "consent_id": consent_id}


def attach_artifact(case_id: str, kind: str, path_or_ref: str) -> Dict[str, Any]:
    case = add_artifact(case_id, kind, path_or_ref)
    audit_id = log_audit(
        what="DSAR_ATTACH",
        why=f"Artifact {kind} attached",
        data_used={"case_id": case_id, "kind": kind},
        decision="ALLOW",
        confidence=1.0,
    )
    return {"case": case, "audit_id": audit_id}


def set_case_status(case_id: str, status: str) -> Dict[str, Any]:
    case = update_status(case_id, status)
    if case and case.get("controller"):
        update_dsar_history(case.get("controller"), status)
    audit_id = log_audit(
        what="DSAR_STATUS",
        why=f"Status set to {status}",
        data_used={"case_id": case_id, "status": status},
        decision="ALLOW",
        confidence=1.0,
    )
    return {"case": case, "audit_id": audit_id}


def ingest_export(case_id: str, export_path: str, profile: IdentityProfile) -> Dict[str, Any]:
    inventory = _zip_inventory(export_path)
    record = {
        "record_id": "",
        "event_id": f"dsar_export_{case_id}",
        "event_type": "DSAR_EXPORT_INGEST",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "cli",
        "purpose": "dsar export ingest",
        "scope": "data_rights",
        "retention": "365d",
        "confidence": 0.9,
        "payload": {
            "dsar_case_id": case_id,
            "path": export_path,
            "files": inventory["files"],
            "summary": inventory["summary"],
        },
        "owner_claim": _owner_claim_summary(profile),
    }
    stored_id = store_record(record, caller="core_dsar")
    add_artifact(case_id, "EXPORT", export_path)
    case = update_status(case_id, "FULFILLED")
    if case and case.get("controller"):
        update_dsar_history(case.get("controller"), "FULFILLED")
    audit_id = log_audit(
        what="DSAR_EXPORT_INGEST",
        why="Export ingested",
        data_used={"case_id": case_id, "stored_id": stored_id},
        decision="ALLOW",
        confidence=0.9,
    )
    return {"case": case, "stored_id": stored_id, "audit_id": audit_id}


def get_case_record(case_id: str) -> Dict[str, Any]:
    return get_case(case_id)
