import argparse
import json
import uuid
from datetime import datetime
import subprocess


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="Path to Takeout folder")
    parser.add_argument("--confidence", type=float, default=0.9)
    parser.add_argument("--purpose", default="import takeout")
    parser.add_argument("--scope", default="personal")
    parser.add_argument("--retention", default="90d")
    args = parser.parse_args()

    event = {
        "event_id": uuid.uuid4().hex,
        "event_type": "IMPORT_TAKEOUT_FOLDER",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "source": "cli",
        "purpose": args.purpose,
        "scope": args.scope,
        "retention": args.retention,
        "confidence": args.confidence,
        "payload": {"path": args.path, "actor_role": "user"},
    }
    tmp = f"/tmp/takeout_{event['event_id']}.json"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(event, f, ensure_ascii=True)
    subprocess.check_call(["python3", "-m", "omnisystem.packages.agent_smith.cli", "submit", tmp])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
