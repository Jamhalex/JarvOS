from typing import Any, Dict

from tests.helpers.legacy.consent_audit import log_audit
from jarvos.infrastructure.storage.data_access.data_core import get_memory_entry, list_memory_entries
from jarvos.infrastructure.storage.mode_state import get_mode


def analyze_timeline(window_days: int = 30) -> Dict[str, Any]:
    entries = list_memory_entries(limit=1000, caller="jarvos")
    counts = {}
    tags = {}
    for entry in entries:
        entry_type = entry.get("type", "unknown")
        counts[entry_type] = counts.get(entry_type, 0) + 1
        for tag in entry.get("tags") or []:
            tags[tag] = tags.get(tag, 0) + 1
    result = {
        "window_days": window_days,
        "counts_by_type": counts,
        "top_tags": sorted(tags.items(), key=lambda i: i[1], reverse=True)[:5],
    }
    log_audit(
        what="MEMORY_ANALYSIS",
        why="Analyze memory timeline",
        data_used={"window_days": window_days, "entry_count": len(entries)},
        decision="ALLOW",
        confidence=1.0,
    )
    return result


def reconstruct_memory(memory_id: str) -> Dict[str, Any]:
    target = get_memory_entry(memory_id, caller="jarvos")
    if not target:
        log_audit(
            what="MEMORY_RECONSTRUCT",
            why="Memory entry not found",
            data_used={"memory_id": memory_id},
            decision="REFUSE",
            confidence=0.0,
        )
        return {
            "reconstructed_summary": "Memory not found.",
            "supporting_memories": [],
            "confidence": 0.0,
            "disclaimers": ["Reconstruction failed: memory entry not found."],
        }
    entries = list_memory_entries(limit=1000, caller="jarvos")
    supporting = []
    target_ts = target.get("timestamp")
    for entry in entries:
        if entry.get("memory_id") == memory_id:
            continue
        if entry.get("timestamp") and target_ts and entry.get("timestamp")[:10] == target_ts[:10]:
            supporting.append(entry.get("memory_id"))
    mode = get_mode()
    summary = f"Reconstruction of {target.get('type')} at {target.get('timestamp')} based on related entries."
    confidence = 0.4
    disclaimers = [
        "This is a reconstruction/inference based on nearby memories and linked references.",
        "Details may be incomplete or approximate.",
    ]
    if str(mode) == "NANNY":
        confidence = 0.2
        disclaimers.append("NANNY mode: conservative reconstruction.")
    log_audit(
        what="MEMORY_RECONSTRUCT",
        why="Reconstructed memory",
        data_used={"memory_id": memory_id, "supporting": supporting[:5], "mode": str(mode)},
        decision="ALLOW",
        confidence=confidence,
    )
    return {
        "reconstructed_summary": summary,
        "supporting_memories": supporting[:5],
        "confidence": confidence,
        "disclaimers": disclaimers,
    }
