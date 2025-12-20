import argparse
import json
import os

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

    args = parser.parse_args()

    if args.cmd == "query":
        result = respond(QueryRequest(query=args.text))
        print(json.dumps(result.__dict__, ensure_ascii=True))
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
