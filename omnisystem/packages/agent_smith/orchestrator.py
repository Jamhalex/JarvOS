import os
import zipfile
from typing import Any, Dict, List

from omnisystem.packages.agent_smith.shared.event import AgentSmithEvent, event_from_dict
from omnisystem.packages.core.consent_audit import create_consent, get_consent, is_consent_valid, log_audit
from omnisystem.packages.core.identity.ownership import resolve_owner_claim
from omnisystem.packages.core.identity.profile import load_profile
from omnisystem.packages.core.policy.negotiation import negotiate
from omnisystem.packages.core.policy.preferences import load_preferences
from omnisystem.packages.core.policy.packs.loader import load_active_pack
from omnisystem.packages.core.policy.risk_score import score as risk_score
from omnisystem.packages.core.policy.sensitivity import classify_file
from omnisystem.packages.agent_smith.interpreters.clauses import extract_clauses
from omnisystem.packages.agent_smith.interpreters.counter_terms_templates import generate_counter_terms
from omnisystem.packages.agent_smith.interpreters.negotiation_plans import generate_opt_out_plan
from omnisystem.packages.core.reputation.store import add_tos_flags, increment_trackers, upsert_site
from omnisystem.packages.core.modes.state import get_mode
from omnisystem.packages.core.data_access.data_core import append_memory_entry, store_record
from omnisystem.packages.core.data_access.ingestion import ingest_folder
from omnisystem.packages.core.kernel import state_machine as sm
from omnisystem.packages.core.kernel.policy import evaluate_event
from omnisystem.packages.core.kernel.names import INGESTOR, add_system_component

_STATE_MACHINE_EVENTS = {transition["event"] for transition in sm.TRANSITIONS}


def _inventory_zip(path: str) -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    ext_counts: Dict[str, int] = {}
    total_bytes = 0
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            size = int(info.file_size)
            ext = os.path.splitext(name)[1].lstrip(".").lower()
            files.append({"name": name, "size": size, "type": ext})
            total_bytes += size
            ext_counts[ext] = ext_counts.get(ext, 0) + 1
    summary = {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "extension_counts": ext_counts,
    }
    return {"files": files, "summary": summary}


def _inventory_folder(path: str) -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    total_bytes = 0
    for root, _, filenames in os.walk(path):
        for name in filenames:
            file_path = os.path.join(root, name)
            rel_path = os.path.relpath(file_path, path)
            size = os.path.getsize(file_path)
            ext = os.path.splitext(name)[1].lstrip(".").lower()
            files.append({"name": rel_path, "size": size, "type": ext})
            total_bytes += size
    summary = {"file_count": len(files), "total_bytes": total_bytes}
    return {"files": files, "summary": summary}


def _detect_takeout_sources(path: str) -> List[str]:
    known = ["Google Photos", "YouTube", "Chrome", "Gmail"]
    root = path
    takeout_dir = os.path.join(path, "Takeout")
    if os.path.isdir(takeout_dir):
        root = takeout_dir
    detected = []
    for name in known:
        if os.path.isdir(os.path.join(root, name)):
            detected.append(name)
    return detected


def _minimize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    minimized = dict(record)
    payload = record.get("payload") or {}
    minimized_payload = {}
    if "domain" in payload:
        minimized_payload["domain"] = payload.get("domain")
    if "categories" in payload:
        minimized_payload["categories"] = payload.get("categories")
    minimized["payload"] = minimized_payload
    return minimized


def _summarize_claim(claim: Dict[str, Any]) -> Dict[str, Any]:
    evidence = []
    for item in claim.get("evidence") or []:
        value = item.get("value", "")
        if item.get("kind") == "email":
            value = "<redacted>"
        evidence.append({"kind": item.get("kind"), "value": value})
    return {
        "claim_type": claim.get("claim_type"),
        "confidence": claim.get("confidence"),
        "evidence": evidence,
    }


def handle_event(event: Any) -> Dict[str, Any]:
    if isinstance(event, AgentSmithEvent):
        e = event
    else:
        e = event_from_dict(event)

    if e.event_type in _STATE_MACHINE_EVENTS:
        # This path is intentionally blocked outside the state machine.
        audit_id = log_audit(
            what=f"AGENT_SMITH_EVENT_BLOCKED:{e.event_type}",
            why="State transitions must be handled by the JarvOS state machine",
            data_used={"event_id": e.event_id, "event_type": e.event_type},
            decision="REFUSE",
            confidence=e.confidence,
        )
        return {
            "status": "rejected",
            "decision": "REFUSE",
            "consent_id": None,
            "audit_id": audit_id,
            "stored_id": None,
            "message": "State transition events must be routed to the state machine.",
        }

    mode = get_mode()

    if e.event_type in ("TOS_PRESENTED", "PRIVACY_PRESENTED", "COOKIE_BANNER_PRESENTED"):
        return _handle_negotiation_event(e)
    if e.event_type == "INGEST_FOLDER":
        return _handle_ingest_folder(e)

    consent_id = create_consent(e.purpose, e.scope, e.retention, e.source)
    consent_record = get_consent(consent_id)
    consent_scope = consent_record.get("scope", "")
    actor_role = str(e.payload.get("actor_role", "agent"))
    policy = evaluate_event(
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "confidence": e.confidence,
            "payload": e.payload,
        },
        consent_id,
        actor_role,
        consent_scope,
    )
    decision = policy["decision"]
    if mode == "NANNY":
        if decision == "ALLOW" and e.confidence < 0.8:
            decision = "DEGRADE"
        if decision in ("ALLOW", "DEGRADE") and e.confidence < 0.6:
            decision = "REFUSE"
        if e.event_type == "COOKIE_ACCEPTED":
            categories = [str(c).lower() for c in e.payload.get("categories") or []]
            if any(c in ("marketing", "tracking") for c in categories):
                if "allow_marketing" not in e.scope.lower():
                    decision = "REFUSE"
    if mode == "FREE" and decision == "DEGRADE" and e.confidence >= 0.6:
        decision = "ALLOW"

    record: Dict[str, Any] = {
        "record_id": "",
        "owner_claim": "miami",
        "event_id": e.event_id,
        "event_type": e.event_type,
        "timestamp": e.timestamp,
        "source": e.source,
        "purpose": e.purpose,
        "scope": e.scope,
        "retention": e.retention,
        "confidence": e.confidence,
        "payload": e.payload,
        "consent_id": consent_id,
        "decision": decision,
    }

    profile = load_profile()
    owner_claim = resolve_owner_claim(
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "source": e.source,
            "payload": e.payload,
        },
        record,
        profile,
    )
    owner_claim_dict = {
        "subject_id": owner_claim.subject_id,
        "claim_type": owner_claim.claim_type,
        "evidence": [
            {"kind": item.kind, "value": item.value, "weight": item.weight}
            for item in owner_claim.evidence
        ],
        "confidence": owner_claim.confidence,
        "created_at": owner_claim.created_at,
        "notes": owner_claim.notes,
    }
    record["owner_claim"] = owner_claim_dict

    what = f"{e.event_type}:{e.event_id}"
    why = e.purpose
    data_used = {"event_type": e.event_type, "payload_keys": list(e.payload.keys())}
    if e.event_type == "INGEST_ZIP":
        zip_path = str(e.payload.get("path", ""))
        inventory = _inventory_zip(zip_path)
        record["zip_path"] = zip_path
        record["files"] = inventory["files"]
        record["summary"] = inventory["summary"]
        data_used = {
            "event_type": e.event_type,
            "zip_path": zip_path,
            "file_count": inventory["summary"]["file_count"],
        }
    elif e.event_type == "IMPORT_TAKEOUT_FOLDER":
        folder_path = str(e.payload.get("path", ""))
        inventory = _inventory_folder(folder_path)
        detected = _detect_takeout_sources(folder_path)
        record["folder_path"] = folder_path
        record["detected_sources"] = detected
        record["files"] = inventory["files"]
        record["summary"] = inventory["summary"]
        data_used = {
            "event_type": e.event_type,
            "folder_path": folder_path,
            "file_count": inventory["summary"]["file_count"],
        }
    elif e.event_type == "COOKIE_ACCEPTED":
        domain = str(e.payload.get("domain", ""))
        categories = list(e.payload.get("categories") or [])
        record["domain"] = domain
        record["categories"] = categories
        record["timestamp"] = e.timestamp
        data_used = {
            "event_type": e.event_type,
            "domain": domain,
            "categories": categories,
        }
        what = f"Cookie consent accepted for {domain}"
        why = f"Consent captured for {domain}"

    policy_reason = policy["reason"]
    data_used["policy_reason"] = policy_reason
    data_used["owner_claim"] = _summarize_claim(owner_claim_dict)

    if not is_consent_valid(consent_id):
        decision = "REFUSE"
        policy_reason = "Consent missing or invalid"
        data_used = {"event_type": e.event_type, "consent_id": consent_id}

    audit_id = log_audit(
        what=what,
        why=policy_reason if decision != "ALLOW" else why,
        data_used=data_used,
        decision=decision,
        confidence=policy["confidence_used"],
    )

    record["audit_id"] = audit_id

    stored_id = None
    if decision == "ALLOW":
        stored_id = store_record(record, caller="agent_smith")
    elif decision == "DEGRADE":
        stored_id = store_record(_minimize_record(record), caller="agent_smith")

    append_memory_entry(
        {
            "source": "agent_smith",
            "type": e.event_type,
            "summary": f"{e.event_type} decision={decision}",
            "references": [item for item in [stored_id, audit_id, consent_id] if item],
            "confidence": e.confidence,
            "tags": [e.event_type.lower()],
            "raw_ref": {"event_id": e.event_id},
        },
        caller="agent_smith",
    )

    message = f"Event {e.event_type} recorded with decision {decision}."
    if mode == "NANNY":
        message += " NANNY mode active: protective constraints applied."
    return {
        "status": "ok",
        "decision": decision,
        "consent_id": consent_id,
        "audit_id": audit_id,
        "stored_id": stored_id,
        "message": message,
    }


def _handle_negotiation_event(e: AgentSmithEvent) -> Dict[str, Any]:
    clause_summary = extract_clauses(
        {
            "doc_type": "COOKIES" if e.event_type == "COOKIE_BANNER_PRESENTED" else "PRIVACY",
            "domain": e.payload.get("domain", ""),
            "categories": e.payload.get("categories"),
            "raw_text": e.payload.get("raw_text", ""),
        }
    )
    prefs = load_preferences()
    pack = load_active_pack()
    if pack.get("negotiation_default_decision"):
        prefs.default_decision = pack.get("negotiation_default_decision")
    mode = get_mode()
    if mode == "NANNY":
        prefs.default_decision = "REFUSE"
    if mode == "FREE":
        prefs.default_decision = "DEGRADE"
    negotiation = negotiate(clause_summary, prefs)
    decision = negotiation["decision"]
    reasons = negotiation["reasons"]
    counter_terms = generate_counter_terms(negotiation, prefs)

    domain = str(e.payload.get("domain", ""))
    if domain:
        upsert_site(domain, {})
        if e.event_type == "COOKIE_BANNER_PRESENTED":
            increment_trackers(
                domain,
                count=int(e.payload.get("trackers_detected_count") or 1),
                third_parties=e.payload.get("third_party_domains") or [],
            )
        flags = []
        for clause in clause_summary.get("clauses") or []:
            key = clause.get("key")
            if key == "sale_of_data":
                flags.append("sell_data")
            if key == "third_party_sharing":
                flags.append("share_third_parties")
            if (clause.get("retention_days") or 0) > 180:
                flags.append("long_retention")
        if flags:
            add_tos_flags(domain, flags)

    site_profile = upsert_site(domain, {}) if domain else {}
    risk = risk_score(
        {"event_type": e.event_type, "payload": e.payload, "retention_days": 0},
        site_profile,
        pack,
    )
    if risk["recommended"] == "REFUSE":
        decision = "REFUSE"
    elif risk["recommended"] == "DEGRADE" and decision == "ALLOW":
        decision = "DEGRADE"

    consent_id = None
    if decision != "REFUSE":
        consent_id = create_consent(e.purpose, e.scope, e.retention, e.source)

    plan_info = None
    if decision in ("DEGRADE", "REFUSE"):
        clauses = clause_summary.get("clauses") or []
        categories = {str(c.get("category")) for c in clauses}
        plan_type = None
        if any(c.get("key") == "sale_of_data" or c.get("category") == "sale" for c in clauses):
            plan_type = "do_not_sell"
        elif "marketing" in categories or "tracking" in categories:
            plan_type = "opt_out_ads"
        elif any((c.get("retention_days") or 0) > prefs.max_retention_days for c in clauses):
            plan_type = "limit_retention"
        if plan_type:
            plan_info = generate_opt_out_plan(
                domain=str(e.payload.get("domain", "")),
                plan_type=plan_type,
                confidence=e.confidence,
                consent_id=consent_id,
            )

    profile = load_profile()
    owner_claim = resolve_owner_claim(
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "source": e.source,
            "payload": e.payload,
        },
        {},
        profile,
    )
    owner_claim_dict = {
        "subject_id": owner_claim.subject_id,
        "claim_type": owner_claim.claim_type,
        "evidence": [
            {"kind": item.kind, "value": item.value, "weight": item.weight}
            for item in owner_claim.evidence
        ],
        "confidence": owner_claim.confidence,
        "created_at": owner_claim.created_at,
        "notes": owner_claim.notes,
    }

    record = add_system_component(
        {
        "record_id": "",
        "event_id": e.event_id,
        "event_type": e.event_type,
        "timestamp": e.timestamp,
        "source": e.source,
        "purpose": e.purpose,
        "scope": e.scope,
        "retention": e.retention,
        "confidence": e.confidence,
        "payload": e.payload,
        "clause_summary": clause_summary,
        "decision": decision,
        "reasons": reasons,
        "counter_terms": counter_terms,
        "negotiation_plan": plan_info,
        "risk": risk,
        "consent_id": consent_id,
        "owner_claim": owner_claim_dict,
        },
        INGESTOR,
    )

    audit_id = log_audit(
        what=f"{e.event_type}:{e.event_id}",
        why="; ".join(reasons) if reasons else "Negotiation decision",
        data_used={
            "domain": e.payload.get("domain", ""),
            "doc_type": clause_summary.get("doc_type"),
            "decision": decision,
            "reasons": reasons,
            "negotiation_plan": plan_info,
            "risk": {"score": risk["score"], "level": risk["level"], "top_factors": risk["breakdown"][:3]},
        },
        decision=decision,
        confidence=e.confidence,
    )
    record["audit_id"] = audit_id

    stored_id = store_record(record, caller="agent_smith")
    append_memory_entry(
        add_system_component(
            {
            "source": "agent_smith",
            "type": e.event_type,
            "summary": f"{e.event_type} decision={decision}",
            "references": [item for item in [stored_id, audit_id, consent_id] if item],
            "confidence": e.confidence,
            "tags": [e.event_type.lower()],
            "raw_ref": {"event_id": e.event_id},
            },
            INGESTOR,
        ),
        caller="agent_smith",
    )
    message = f"Event {e.event_type} recorded with decision {decision}."
    if mode == "NANNY":
        message += " NANNY mode active: protective constraints applied."
    return {
        "status": "ok",
        "decision": decision,
        "consent_id": consent_id,
        "audit_id": audit_id,
        "stored_id": stored_id,
        "message": message,
        "counter_terms": counter_terms,
    }


def _summarize_folder(files: list) -> Dict[str, Any]:
    counts = {}
    for item in files:
        ftype = item.get("file_type", "unknown")
        counts[ftype] = counts.get(ftype, 0) + 1
    return {"file_type_counts": counts, "file_count": len(files)}


def _handle_ingest_folder(e: AgentSmithEvent) -> Dict[str, Any]:
    folder_path = str(e.payload.get("path", ""))
    mode = str(e.payload.get("mode", "inventory"))
    include_hashes = bool(e.payload.get("include_hashes", False)) or mode == "copy"
    try:
        inventory = ingest_folder(
            folder_path, mode=mode, include_hashes=include_hashes, caller="agent_smith"
        )
    except RuntimeError as exc:
        audit_id = log_audit(
            what=f"{e.event_type}:{e.event_id}",
            why=str(exc),
            data_used={"path": folder_path, "mode": mode},
            decision="REFUSE",
            confidence=e.confidence,
        )
        return {
            "status": "ok",
            "decision": "REFUSE",
            "consent_id": None,
            "audit_id": audit_id,
            "stored_id": None,
            "message": f"Event {e.event_type} recorded with decision REFUSE.",
        }
    tags = set()
    for entry in inventory["files"]:
        classification = classify_file(entry["relative_path"], entry)
        entry["sensitivity_tags"] = classification["tags"]
        tags.update(classification["tags"])

    consent_id = create_consent(e.purpose, e.scope, e.retention, e.source)
    consent_record = get_consent(consent_id)
    consent_scope = consent_record.get("scope", "")
    actor_role = str(e.payload.get("actor_role", "agent"))
    policy = evaluate_event(
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "confidence": e.confidence,
            "payload": {
                "path": folder_path,
                "sensitivity_tags": sorted(tags),
            },
        },
        consent_id,
        actor_role,
        consent_scope,
    )
    mode = get_mode()
    decision = policy["decision"]
    if mode == "NANNY":
        if decision == "ALLOW" and e.confidence < 0.8:
            decision = "DEGRADE"
        if decision in ("ALLOW", "DEGRADE") and e.confidence < 0.6:
            decision = "REFUSE"
    if mode == "FREE" and decision == "DEGRADE" and e.confidence >= 0.6:
        decision = "ALLOW"
    if mode == "copy":
        if "vault_copy" not in consent_scope.lower():
            decision = "REFUSE"
            policy["reason"] = "Copy mode requires vault_copy consent scope"
        if e.confidence < 0.8:
            decision = "REFUSE"
            policy["reason"] = "Insufficient confidence for copy mode"
        if tags:
            for tag in tags:
                if tag not in consent_scope.lower():
                    decision = "REFUSE"
                    policy["reason"] = "Sanctuary tag requires explicit consent scope"
                    break

    record = add_system_component(
        {
        "record_id": "",
        "owner_claim": "miami",
        "event_id": e.event_id,
        "event_type": e.event_type,
        "timestamp": e.timestamp,
        "source": e.source,
        "purpose": e.purpose,
        "scope": e.scope,
        "retention": e.retention,
        "confidence": e.confidence,
        "payload": {"path": folder_path, "mode": mode},
        "inventory": inventory,
        "sensitivity_tags": sorted(tags),
        "consent_id": consent_id,
        "decision": decision,
        },
        INGESTOR,
    )

    data_used = {
        "path": folder_path,
        "file_count": inventory["summary"]["file_count"],
        "policy_reason": policy["reason"],
    }

    audit_id = log_audit(
        what=f"{e.event_type}:{e.event_id}",
        why=policy["reason"],
        data_used=data_used,
        decision=decision,
        confidence=policy["confidence_used"],
    )
    record["audit_id"] = audit_id

    stored_id = None
    if decision == "ALLOW":
        stored_id = store_record(record, caller="agent_smith")
    elif decision == "DEGRADE":
        record["inventory"] = {
            "summary": inventory["summary"],
            "aggregate": _summarize_folder(inventory["files"]),
        }
        record["payload"]["path"] = "<redacted>"
        stored_id = store_record(record, caller="agent_smith")

    append_memory_entry(
        add_system_component(
            {
            "source": "agent_smith",
            "type": e.event_type,
            "summary": f"{e.event_type} decision={decision}",
            "references": [item for item in [stored_id, audit_id, consent_id] if item],
            "confidence": e.confidence,
            "tags": [e.event_type.lower()],
            "raw_ref": {"event_id": e.event_id},
            },
            INGESTOR,
        ),
        caller="agent_smith",
    )

    message = f"Event {e.event_type} recorded with decision {decision}."
    if mode == "NANNY":
        message += " NANNY mode active: protective constraints applied."
    return {
        "status": "ok",
        "decision": decision,
        "consent_id": consent_id,
        "audit_id": audit_id,
        "stored_id": stored_id,
        "message": message,
    }
