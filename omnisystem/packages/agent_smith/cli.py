import argparse
import json
import sys
import uuid
from datetime import datetime, timezone

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.agent_smith.interpreters.dsar_templates import generate_dsar_template
from omnisystem.packages.core.airlock.engine import create_action_plan
from omnisystem.packages.core.dsar.store import get_case
from omnisystem.packages.core.dsar.workflow import (
    attach_artifact,
    create_dsar_case,
    ingest_export,
    set_case_status,
)
from omnisystem.packages.core.identity.profile import IdentityProfile, load_profile, save_profile
from omnisystem.packages.core.policy.preferences import (
    PreferenceProfile,
    load_preferences,
    save_preferences,
)
from omnisystem.packages.core.policy.packs.loader import (
    diff_from_default,
    load_active_pack,
    set_active_pack,
)
from omnisystem.packages.core.kernel.names import INGESTOR


def _load_event(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{INGESTOR} CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    submit = sub.add_parser("submit", help="Submit an event JSON file")
    submit.add_argument("path", help="Path to event JSON")

    submit_zip = sub.add_parser("submit-zip", help="Submit a zip ingest event")
    submit_zip.add_argument("path", help="Path to zip file")
    submit_zip.add_argument("--purpose", required=True)
    submit_zip.add_argument("--scope", required=True)
    submit_zip.add_argument("--retention", required=True)
    submit_zip.add_argument("--confidence", type=float, required=True)
    submit_zip.add_argument("--source", default="cli")

    submit_cookie = sub.add_parser("submit-cookie", help="Submit a cookie consent event")
    submit_cookie.add_argument("--domain", required=True)
    submit_cookie.add_argument("--categories", required=True)
    submit_cookie.add_argument("--purpose", required=True)
    submit_cookie.add_argument("--scope", required=True)
    submit_cookie.add_argument("--retention", required=True)
    submit_cookie.add_argument("--confidence", type=float, required=True)
    submit_cookie.add_argument("--source", default="browser")

    submit_folder = sub.add_parser("submit-folder", help="Submit a folder ingest event")
    submit_folder.add_argument("--path", required=True)
    submit_folder.add_argument("--mode", choices=["inventory", "copy"], default="inventory")
    submit_folder.add_argument("--purpose", required=True)
    submit_folder.add_argument("--scope", required=True)
    submit_folder.add_argument("--retention", required=True)
    submit_folder.add_argument("--confidence", type=float, required=True)
    submit_folder.add_argument("--source", default="cli")

    set_profile = sub.add_parser("set-profile", help="Set identity profile fields")
    set_profile.add_argument("--email", action="append", default=[])
    set_profile.add_argument("--domain", action="append", default=[])
    set_profile.add_argument("--phone", action="append", default=[])
    set_profile.add_argument("--name", action="append", default=[])
    set_profile.add_argument("--device", action="append", default=[])

    sub.add_parser("show-profile", help="Show identity profile")

    dsar = sub.add_parser("dsar", help="DSAR workflow commands")
    dsar_sub = dsar.add_subparsers(dest="dsar_cmd", required=True)
    dsar_create = dsar_sub.add_parser("create", help="Create DSAR case")
    dsar_create.add_argument("--controller", required=True)
    dsar_create.add_argument("--type", dest="request_type", required=True)
    dsar_create.add_argument("--consent-scope", required=True)
    dsar_create.add_argument("--consent-purpose", required=True)
    dsar_create.add_argument("--consent-retention", required=True)
    dsar_create.add_argument("--confidence", type=float, required=True)
    dsar_create.add_argument("--actor-role", default="user")

    dsar_template = dsar_sub.add_parser("template", help="Generate DSAR template")
    dsar_template.add_argument("case_id")

    dsar_status = dsar_sub.add_parser("status", help="Update DSAR case status")
    dsar_status.add_argument("case_id")
    dsar_status.add_argument("--set", dest="status", required=True)

    dsar_attach = dsar_sub.add_parser("attach", help="Attach DSAR artifact")
    dsar_attach.add_argument("case_id")
    dsar_attach.add_argument("--kind", required=True)
    dsar_attach.add_argument("--path", required=True)

    dsar_ingest = dsar_sub.add_parser("ingest-export", help="Ingest DSAR export zip")
    dsar_ingest.add_argument("case_id")
    dsar_ingest.add_argument("--path", required=True)

    dsar_plan = dsar_sub.add_parser("plan-email", help="Create DSAR email action plan")
    dsar_plan.add_argument("case_id")
    dsar_plan.add_argument("--to", default="")
    dsar_plan.add_argument("--subject", default="")
    dsar_plan.add_argument("--confidence", type=float, default=0.9)
    dsar_plan.add_argument("--consent-id", default="")
    dsar_plan.add_argument("--scopes", default="data_rights,external.send.email")
    dsar_plan.add_argument("--retention", default="30d")

    prefs = sub.add_parser("prefs", help="Preference profile commands")
    prefs_sub = prefs.add_subparsers(dest="prefs_cmd", required=True)
    prefs_set = prefs_sub.add_parser("set", help="Set preference profile")
    prefs_set.add_argument("--allow", action="append", default=[])
    prefs_set.add_argument("--block", action="append", default=[])
    prefs_set.add_argument("--max-retention", type=int)
    prefs_set.add_argument("--allow-sale", action="store_true")
    prefs_set.add_argument("--allow-sensitive", action="store_true")
    prefs_set.add_argument("--require-opt-in", action="append", default=[])
    prefs_set.add_argument("--default-decision")
    prefs_sub.add_parser("show", help="Show preference profile")

    policy = sub.add_parser("policy", help="Policy pack commands")
    policy_sub = policy.add_subparsers(dest="policy_cmd", required=True)
    policy_select = policy_sub.add_parser("select", help="Select policy pack")
    policy_select.add_argument("name")
    policy_sub.add_parser("show", help="Show active policy pack")
    policy_sub.add_parser("diff", help="Show diff from default")

    args = parser.parse_args()

    if args.cmd == "submit":
        event = _load_event(args.path)
        result = handle_event(event)
        print(f"decision={result['decision']}")
        print(f"consent_id={result['consent_id']}")
        print(f"audit_id={result['audit_id']}")
        print(f"stored_id={result['stored_id']}")
        print(f"message={result['message']}")
        return 0

    if args.cmd == "submit-zip":
        event = {
            "event_id": uuid.uuid4().hex,
            "event_type": "INGEST_ZIP",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": args.source,
            "purpose": args.purpose,
            "scope": args.scope,
            "retention": args.retention,
            "confidence": args.confidence,
            "payload": {"path": args.path},
        }
        result = handle_event(event)
        print(f"decision={result['decision']}")
        print(f"consent_id={result['consent_id']}")
        print(f"audit_id={result['audit_id']}")
        print(f"stored_id={result['stored_id']}")
        print(f"message={result['message']}")
        return 0

    if args.cmd == "submit-cookie":
        categories = [c.strip() for c in args.categories.split(",") if c.strip()]
        event = {
            "event_id": uuid.uuid4().hex,
            "event_type": "COOKIE_ACCEPTED",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": args.source,
            "purpose": args.purpose,
            "scope": args.scope,
            "retention": args.retention,
            "confidence": args.confidence,
            "payload": {"domain": args.domain, "categories": categories},
        }
        result = handle_event(event)
        print(f"decision={result['decision']}")
        print(f"consent_id={result['consent_id']}")
        print(f"audit_id={result['audit_id']}")
        print(f"stored_id={result['stored_id']}")
        print(f"message={result['message']}")
        return 0

    if args.cmd == "submit-folder":
        event = {
            "event_id": uuid.uuid4().hex,
            "event_type": "INGEST_FOLDER",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": args.source,
            "purpose": args.purpose,
            "scope": args.scope,
            "retention": args.retention,
            "confidence": args.confidence,
            "payload": {"path": args.path, "mode": args.mode},
        }
        result = handle_event(event)
        print(f"decision={result['decision']}")
        print(f"consent_id={result['consent_id']}")
        print(f"audit_id={result['audit_id']}")
        print(f"stored_id={result['stored_id']}")
        print(f"message={result['message']}")
        return 0

    if args.cmd == "set-profile":
        profile = load_profile()
        profile.emails.extend(args.email)
        profile.domains.extend(args.domain)
        profile.phones.extend(args.phone)
        profile.names.extend(args.name)
        profile.devices.extend(args.device)
        save_profile(profile)
        print("ok=profile_updated")
        return 0

    if args.cmd == "show-profile":
        profile = load_profile()
        print(json.dumps(profile.__dict__, ensure_ascii=True, indent=2))
        return 0

    if args.cmd == "dsar":
        profile = load_profile()
        if args.dsar_cmd == "create":
            result = create_dsar_case(
                subject_id=profile.subject_id,
                controller=args.controller,
                request_type=args.request_type,
                consent_scope=args.consent_scope,
                consent_purpose=args.consent_purpose,
                consent_retention=args.consent_retention,
                confidence=args.confidence,
                actor_role=args.actor_role,
                profile=profile,
            )
            print(json.dumps(result, ensure_ascii=True))
            return 0
        if args.dsar_cmd == "template":
            case = get_case(args.case_id)
            print(generate_dsar_template(case, profile))
            return 0
        if args.dsar_cmd == "status":
            result = set_case_status(args.case_id, args.status)
            print(json.dumps(result, ensure_ascii=True))
            return 0
        if args.dsar_cmd == "attach":
            result = attach_artifact(args.case_id, args.kind, args.path)
            print(json.dumps(result, ensure_ascii=True))
            return 0
        if args.dsar_cmd == "ingest-export":
            result = ingest_export(args.case_id, args.path, profile)
            print(json.dumps(result, ensure_ascii=True))
            return 0
        if args.dsar_cmd == "plan-email":
            case = get_case(args.case_id)
            if not case:
                print(json.dumps({"error": "case_not_found"}, ensure_ascii=True))
                return 1
            controller = case.get("controller", "")
            to_addr = args.to or f"privacy@{str(controller).lower()}.com"
            subject = args.subject or f"DSAR {case.get('request_type', 'ACCESS')} request"
            body_text = generate_dsar_template(case, profile)
            scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]
            result = create_action_plan(
                created_by="agent_smith",
                action_type="SEND_EMAIL",
                purpose="dsar request",
                scopes=scopes,
                retention=args.retention,
                confidence=args.confidence,
                target={"kind": "email", "to": to_addr, "subject": subject},
                payload={"body_text": body_text, "dsar_case_id": args.case_id},
                consent_id=args.consent_id,
                capability_id="email.filesystem_outbox",
            )
            print(json.dumps(result, ensure_ascii=True))
            return 0

    if args.cmd == "prefs":
        if args.prefs_cmd == "set":
            profile = load_preferences()
            if args.allow:
                profile.allow_categories = args.allow
            if args.block:
                profile.block_categories = args.block
            if args.max_retention is not None:
                profile.max_retention_days = args.max_retention
            if args.allow_sale:
                profile.allow_sale_of_data = True
            if args.allow_sensitive:
                profile.allow_sensitive_processing = True
            if args.require_opt_in:
                profile.require_opt_in_for = args.require_opt_in
            if args.default_decision:
                profile.default_decision = args.default_decision
            save_preferences(profile)
            print("ok=prefs_updated")
            return 0
        if args.prefs_cmd == "show":
            profile = load_preferences()
            print(json.dumps(profile.__dict__, ensure_ascii=True, indent=2))
            return 0

    if args.cmd == "policy":
        if args.policy_cmd == "select":
            pack = set_active_pack(args.name)
            print(json.dumps(pack, ensure_ascii=True, indent=2))
            return 0
        if args.policy_cmd == "show":
            pack = load_active_pack()
            print(json.dumps(pack, ensure_ascii=True, indent=2))
            return 0
        if args.policy_cmd == "diff":
            pack = load_active_pack()
            diff = diff_from_default(pack)
            print(json.dumps(diff, ensure_ascii=True, indent=2))
            return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
