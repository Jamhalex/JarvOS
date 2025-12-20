import argparse
import json
import os
import urllib.request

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

    def _api_base() -> str:
        return os.environ.get("OMNISYSTEM_API_URL", "http://127.0.0.1:7788")

    def _request(method: str, path: str, payload: dict = None) -> dict:
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(f"{_api_base()}{path}", data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=2) as resp:
            return json.loads(resp.read().decode("utf-8"))

    if args.cmd == "query":
        result = respond(QueryRequest(query=args.text))
        print(json.dumps(result.__dict__, ensure_ascii=True))
        return 0

    if args.cmd == "mode":
        if args.mode_cmd == "show":
            result = _request("GET", "/mode")
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0
        if args.mode_cmd == "set":
            result = _request(
                "POST",
                "/mode",
                {"mode": args.mode, "consent_id": args.consent_id, "confidence": 1.0},
            )
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0

    if args.cmd == "memory":
        if args.memory_cmd == "log":
            result = _request(
                "GET",
                f"/memory/log?limit={args.limit}&consent_id={args.consent_id}",
            )
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0
        if args.memory_cmd == "analyze":
            result = _request(
                "POST",
                "/memory/analyze",
                {"window_days": args.days, "consent_id": args.consent_id},
            )
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0
        if args.memory_cmd == "reconstruct":
            result = _request(
                "POST",
                "/memory/reconstruct",
                {"memory_id": args.memory_id, "consent_id": args.consent_id},
            )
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
