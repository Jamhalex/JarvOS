import argparse
import json
import uuid
from datetime import datetime
import subprocess


def parse_chat(path: str) -> dict:
    message_count = 0
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.strip():
                message_count += 1
    return {"message_count": message_count}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="Path to WhatsApp exported chat txt")
    parser.add_argument("--confidence", type=float, default=0.8)
    parser.add_argument("--purpose", default="import whatsapp")
    parser.add_argument("--scope", default="personal")
    parser.add_argument("--retention", default="90d")
    args = parser.parse_args()

    stats = parse_chat(args.path)
    event = {
        "event_id": uuid.uuid4().hex,
        "event_type": "IMPORT_WHATSAPP_EXPORT",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "source": "cli",
        "purpose": args.purpose,
        "scope": args.scope,
        "retention": args.retention,
        "confidence": args.confidence,
        "payload": {"path": args.path, "stats": stats},
    }
    tmp = f"/tmp/whatsapp_{event['event_id']}.json"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(event, f, ensure_ascii=True)
    subprocess.check_call(["python3", "-m", "omnisystem.packages.agent_smith.cli", "submit", tmp])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
