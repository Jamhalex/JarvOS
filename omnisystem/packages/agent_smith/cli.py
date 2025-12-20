import argparse
import json
import sys
import uuid
from datetime import datetime, timezone

from omnisystem.packages.agent_smith.orchestrator import handle_event


def _load_event(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent Smith CLI")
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

    return 1


if __name__ == "__main__":
    sys.exit(main())
