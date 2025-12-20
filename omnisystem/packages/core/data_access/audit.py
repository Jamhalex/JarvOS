import json
import os
from typing import Any, Dict, List

from omnisystem.packages.core.consent_audit import log_audit


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _read_jsonl(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def _write_jsonl(path: str, entries: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry, ensure_ascii=True) + "\n")


def list_audit_entries(caller: str = "core") -> List[Dict[str, Any]]:
    entries = _read_jsonl(os.path.join(_runtime_dir(), "audit.jsonl"))
    log_audit(
        what="AUDIT_READ",
        why="List audit entries",
        data_used={"caller": caller, "count": len(entries)},
        decision="ALLOW",
        confidence=1.0,
    )
    return entries


def delete_audit_entry(entry_id: str, caller: str = "core") -> bool:
    path = os.path.join(_runtime_dir(), "audit.jsonl")
    entries = _read_jsonl(path)
    kept = [entry for entry in entries if entry.get("entry_id") != entry_id]
    if len(kept) == len(entries):
        log_audit(
            what="AUDIT_DELETE",
            why="Entry not found",
            data_used={"caller": caller, "entry_id": entry_id},
            decision="REFUSE",
            confidence=1.0,
        )
        return False
    _write_jsonl(path, kept)
    log_audit(
        what="AUDIT_DELETE",
        why="Audit entry deleted",
        data_used={"caller": caller, "entry_id": entry_id},
        decision="ALLOW",
        confidence=1.0,
    )
    return True


def list_consents(caller: str = "core") -> List[Dict[str, Any]]:
    entries = _read_jsonl(os.path.join(_runtime_dir(), "consent.jsonl"))
    latest = {}
    for entry in entries:
        consent_id = entry.get("consent_id")
        if not consent_id:
            continue
        latest[consent_id] = {**latest.get(consent_id, {}), **entry}
    log_audit(
        what="CONSENT_READ",
        why="List consent entries",
        data_used={"caller": caller, "count": len(latest)},
        decision="ALLOW",
        confidence=1.0,
    )
    return list(latest.values())
