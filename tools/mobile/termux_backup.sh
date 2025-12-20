#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

PATH_TO_SCAN="${1:-$HOME}"
# MODE=inventory|copy
MODE="${MODE:-inventory}"
CONFIDENCE="${CONFIDENCE:-0.9}"
PURPOSE="${PURPOSE:-inventory folder}"
SCOPE="${SCOPE:-general}"
RETENTION="${RETENTION:-30d}"
SOURCE="${SOURCE:-mobile}"

EVENT_JSON=$(python3 - <<PY
import json, uuid, datetime
print(json.dumps({
  "event_id": uuid.uuid4().hex,
  "event_type": "INGEST_FOLDER",
  "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
  "source": "${SOURCE}",
  "purpose": "${PURPOSE}",
  "scope": "${SCOPE}",
  "retention": "${RETENTION}",
  "confidence": float("${CONFIDENCE}"),
  "payload": {"path": "${PATH_TO_SCAN}", "mode": "${MODE}"},
}))
PY
)

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
printf "%s" "$EVENT_JSON" > "$TMP"
python3 -m omnisystem.packages.agent_smith.cli submit "$TMP"
