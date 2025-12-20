import argparse
import json

from omnisystem.packages.core.consent_audit import get_consent, log_audit
from omnisystem.packages.core.data_access.data_core import list_memory_entries
from omnisystem.packages.core.kernel.action_gate import evaluate_action
from omnisystem.packages.core.modes.state import get_mode, set_mode
from omnisystem.packages.jarvos.memory.analysis import analyze_timeline, reconstruct_memory
from omnisystem.packages.jarvos.actions import (
    export_audit_log,
    export_data_core_manifest,
)
from omnisystem.packages.jarvos.config import jarvos_mode
from omnisystem.packages.jarvos.contracts import ActionRequest, QueryRequest
from omnisystem.packages.jarvos.engine import respond


def main() -> int:
    parser = argparse.ArgumentParser(description="JarvOS CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    query = sub.add_parser("query")
    query.add_argument("text")

    export_audit = sub.add_parser("export-audit")
    export_audit.add_argument("--out", required=True)
    export_audit.add_argument("--consent-id", required=True)
    export_audit.add_argument("--confidence", type=float, default=0.9)

    export_manifest = sub.add_parser("export-manifest")
    export_manifest.add_argument("--out", required=True)
    export_manifest.add_argument("--consent-id", required=True)
    export_manifest.add_argument("--confidence", type=float, default=0.9)

    mode = sub.add_parser("mode")
    mode_sub = mode.add_subparsers(dest="mode_cmd", required=True)
    mode_sub.add_parser("show")
    mode_set = mode_sub.add_parser("set")
    mode_set.add_argument("mode")
    mode_set.add_argument("--consent-id", required=True)

    memory = sub.add_parser("memory")
    memory_sub = memory.add_subparsers(dest="memory_cmd", required=True)
    memory_log = memory_sub.add_parser("log")
    memory_log.add_argument("--limit", type=int, default=50)
    memory_log.add_argument("--consent-id", required=True)
    memory_analyze = memory_sub.add_parser("analyze")
    memory_analyze.add_argument("--days", type=int, default=30)
    memory_analyze.add_argument("--consent-id", required=True)
    memory_reconstruct = memory_sub.add_parser("reconstruct")
    memory_reconstruct.add_argument("--id", dest="memory_id", required=True)
    memory_reconstruct.add_argument("--consent-id", required=True)

    args = parser.parse_args()

    if args.cmd == "query":
        result = respond(QueryRequest(query=args.text, context={"source": "agent_smith"}))
        print(json.dumps(result.__dict__, ensure_ascii=True))
        return 0

    if args.cmd == "mode":
        if args.mode_cmd == "show":
            print(json.dumps({"mode": get_mode()}, ensure_ascii=True, indent=2))
            return 0
        if args.mode_cmd == "set":
            decision = evaluate_action(
                {
                    "action_type": "SET_MODE",
                    "params": {"mode": args.mode},
                    "purpose": "set mode",
                    "scope": "system.mode.set",
                    "retention": "1d",
                    "confidence": 1.0,
                    "consent_id": args.consent_id,
                },
                actor_role="user",
            )
            if decision["decision"] != "ALLOW":
                print(json.dumps(decision, ensure_ascii=True, indent=2))
                return 1
            set_mode(args.mode, actor="user")
            print(json.dumps({"ok": True, "mode": args.mode}, ensure_ascii=True, indent=2))
            return 0

    if args.cmd == "memory":
        consent = get_consent(args.consent_id)
        if "memory" not in str(consent.get("scope", "")).lower():
            print(json.dumps({"error": "Missing memory scope"}, ensure_ascii=True, indent=2))
            return 1
        if args.memory_cmd == "log":
            entries = list_memory_entries(limit=args.limit, caller="jarvos_cli")
            log_audit(
                what="memory_view",
                why="CLI memory log",
                data_used={"limit": args.limit},
                decision="ALLOW",
                confidence=1.0,
            )
            print(json.dumps({"entries": entries}, ensure_ascii=True, indent=2))
            return 0
        if args.memory_cmd == "analyze":
            decision = evaluate_action(
                {
                    "action_type": "MEMORY_ANALYZE_TIMELINE",
                    "params": {"window_days": args.days},
                    "purpose": "memory analysis",
                    "scope": "memory.analyze",
                    "retention": "1d",
                    "confidence": 0.9,
                    "consent_id": args.consent_id,
                },
                actor_role="jarvos",
            )
            if decision["decision"] == "REFUSE":
                print(json.dumps(decision, ensure_ascii=True, indent=2))
                return 1
            result = analyze_timeline(window_days=args.days)
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0
        if args.memory_cmd == "reconstruct":
            decision = evaluate_action(
                {
                    "action_type": "MEMORY_RECONSTRUCT",
                    "params": {"memory_id": args.memory_id},
                    "purpose": "memory reconstruction",
                    "scope": "memory.reconstruct",
                    "retention": "1d",
                    "confidence": 0.9,
                    "consent_id": args.consent_id,
                },
                actor_role="jarvos",
            )
            if decision["decision"] == "REFUSE":
                print(json.dumps(decision, ensure_ascii=True, indent=2))
                return 1
            result = reconstruct_memory(args.memory_id)
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0

    if jarvos_mode() != "ACTIONS_ENABLED":
        print("JarvOS actions disabled (JARVOS_MODE=READ_ONLY).")
        return 1

    if args.cmd == "export-audit":
        action = ActionRequest(
            action_type="EXPORT_AUDIT_LOG",
            params={"out": args.out},
            purpose="export audit log",
            scope="audit_export",
            retention="1d",
            confidence=args.confidence,
            consent_id=args.consent_id,
        )
        result = export_audit_log(action, args.out)
        print(json.dumps(result.__dict__, ensure_ascii=True))
        return 0

    if args.cmd == "export-manifest":
        action = ActionRequest(
            action_type="EXPORT_DATA_CORE_MANIFEST",
            params={"out": args.out},
            purpose="export data core manifest",
            scope="manifest_export",
            retention="1d",
            confidence=args.confidence,
            consent_id=args.consent_id,
        )
        result = export_data_core_manifest(action, args.out)
        print(json.dumps(result.__dict__, ensure_ascii=True))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
