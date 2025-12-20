from datetime import datetime, timezone
from typing import Any, Dict, List

from omnisystem.packages.data_core.memory_log.store import get_memory_entry, list_memory_entries


def analyze_timeline(window_days: int = 30) -> Dict[str, Any]:
    entries = list_memory_entries(limit=1000)
    counts = {}
    tags = {}
    for entry in entries:
        entry_type = entry.get("type", "unknown")
        counts[entry_type] = counts.get(entry_type, 0) + 1
        for tag in entry.get("tags") or []:
            tags[tag] = tags.get(tag, 0) + 1
    return {
        "window_days": window_days,
        "counts_by_type": counts,
        "top_tags": sorted(tags.items(), key=lambda i: i[1], reverse=True)[:5],
    }


def reconstruct_memory(memory_id: str) -> Dict[str, Any]:
    target = get_memory_entry(memory_id)
    if not target:
        return {
            "reconstructed_summary": "Memory not found.",
            "supporting_memories": [],
            "confidence": 0.0,
            "disclaimers": ["Reconstruction failed: memory entry not found."],
        }
    entries = list_memory_entries(limit=1000)
    supporting = []
    target_ts = target.get("timestamp")
    for entry in entries:
        if entry.get("memory_id") == memory_id:
            continue
        if entry.get("timestamp") and target_ts and entry.get("timestamp")[:10] == target_ts[:10]:
            supporting.append(entry.get("memory_id"))
    summary = f"Reconstruction of {target.get('type')} at {target.get('timestamp')} based on related entries."
    return {
        "reconstructed_summary": summary,
        "supporting_memories": supporting[:5],
        "confidence": 0.4,
        "disclaimers": [
            "This is a reconstruction/inference based on nearby memories and linked references.",
            "Details may be incomplete or approximate.",
        ],
    }
