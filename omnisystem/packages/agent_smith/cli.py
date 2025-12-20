import argparse
import json
import sys

from omnisystem.packages.agent_smith.orchestrator import handle_event


def _load_event(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent Smith CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    submit = sub.add_parser("submit", help="Submit an event JSON file")
    submit.add_argument("path", help="Path to event JSON")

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

    return 1


if __name__ == "__main__":
    sys.exit(main())
