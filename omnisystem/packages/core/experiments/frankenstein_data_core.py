"""Lightweight data core for the Frankenstein experiment (sandbox JSONL)."""

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from omnisystem.packages.core.kernel.names import (
    CORE,
    INGESTOR,
    STORAGE,
    add_system_component,
    canonical_component,
)

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))


def _data_core_dir(base_dir: Optional[str] = None) -> str:
    if base_dir:
        return base_dir
    override = os.environ.get("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", "").strip()
    if override:
        return override
    return os.path.join(_repo_root(), "sandbox", "data_core")


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _audit_path(base_dir: Optional[str] = None) -> str:
    return os.path.join(_data_core_dir(base_dir), "audit_log.jsonl")


def _agent_events_path(base_dir: Optional[str] = None) -> str:
    return os.path.join(_data_core_dir(base_dir), "agent_events.jsonl")


def _snapshot_path(base_dir: Optional[str] = None) -> str:
    return os.path.join(_data_core_dir(base_dir), "state_snapshots.jsonl")


def _modes_path(base_dir: Optional[str] = None) -> str:
    return os.path.join(_data_core_dir(base_dir), "modes.json")


def _streaks_path(base_dir: Optional[str] = None) -> str:
    return os.path.join(_data_core_dir(base_dir), "streaks.json")


def _read_jsonl(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    items: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            payload = line.strip()
            if not payload:
                continue
            try:
                items.append(json.loads(payload))
            except json.JSONDecodeError:
                continue
    return items


def _write_jsonl(path: str, payload: Dict[str, Any]) -> None:
    _ensure_dir(os.path.dirname(path))
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=True) + "\n")


def _parse_ts(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def normalize_agent_event(payload: Dict[str, Any]) -> Dict[str, Any]:
    normalized = {
        "event_id": payload.get("event_id") or uuid.uuid4().hex,
        "kind": "agent_event",
        "ts": payload.get("ts") or _now_iso(),
        "source": payload.get("source") or "agent_smith",
        "type": payload.get("type") or "unknown",
        "confidence": float(payload.get("confidence") or 0.0),
        "payload_min": payload.get("payload_min") or {},
    }
    add_system_component(normalized, INGESTOR)
    if "labels" in payload:
        normalized["labels"] = payload.get("labels") or []
    if "metadata" in payload:
        normalized["metadata"] = payload.get("metadata") or {}
    return normalized


def append_event(
    payload: Dict[str, Any],
    kind: str,
    base_dir: Optional[str] = None,
) -> Dict[str, Any]:
    if kind == "agent_event":
        event = normalize_agent_event(payload)
        _write_jsonl(_agent_events_path(base_dir), event)
        return event
    event = dict(payload)
    event.setdefault("event_id", uuid.uuid4().hex)
    event.setdefault("kind", kind)
    event.setdefault("ts", _now_iso())
    if kind == "audit_log":
        event.setdefault("event", "UNKNOWN")
        event.setdefault("decision", "ALLOW")
        event.setdefault("actor", CORE)
        event.setdefault("reason", "unspecified")
        component = canonical_component(str(event.get("actor", ""))) or CORE
        add_system_component(event, component)
    else:
        add_system_component(event, STORAGE if kind != "agent_event" else INGESTOR)
    _write_jsonl(_audit_path(base_dir), event)
    return event


def write_snapshot(snapshot: Dict[str, Any], base_dir: Optional[str] = None) -> Dict[str, Any]:
    payload = dict(snapshot)
    payload.setdefault("snapshot_id", uuid.uuid4().hex)
    payload.setdefault("kind", "state_snapshot")
    payload.setdefault("ts", _now_iso())
    add_system_component(payload, STORAGE)
    _write_jsonl(_snapshot_path(base_dir), payload)
    return payload


def query_timeline(
    from_ts: str = "",
    to_ts: str = "",
    limit: int = 200,
    base_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    start = _parse_ts(from_ts)
    end = _parse_ts(to_ts)
    entries = []
    for path in (
        _audit_path(base_dir),
        _agent_events_path(base_dir),
        _snapshot_path(base_dir),
    ):
        entries.extend(_read_jsonl(path))
    filtered: List[Dict[str, Any]] = []
    for entry in entries:
        ts = _parse_ts(str(entry.get("ts", "")))
        if ts is None:
            continue
        if start and ts < start:
            continue
        if end and ts > end:
            continue
        entry = dict(entry)
        entry["_ts"] = ts
        filtered.append(entry)
    filtered.sort(key=lambda item: item["_ts"], reverse=True)
    for entry in filtered:
        entry.pop("_ts", None)
    return filtered[: max(0, int(limit))]


def get_moment(
    ts: str,
    limit: int = 120,
    base_dir: Optional[str] = None,
) -> Dict[str, Any]:
    target = _parse_ts(ts or "")
    if target is None:
        return {}
    snapshots = _read_jsonl(_snapshot_path(base_dir))
    chosen: Optional[Dict[str, Any]] = None
    chosen_ts: Optional[datetime] = None
    for snapshot in snapshots:
        snap_ts = _parse_ts(str(snapshot.get("ts", "")))
        if snap_ts is None or snap_ts > target:
            continue
        if chosen_ts is None or snap_ts > chosen_ts:
            chosen = snapshot
            chosen_ts = snap_ts
    events = query_timeline(to_ts=ts, limit=limit, base_dir=base_dir)
    return {"ts": ts, "snapshot": chosen, "events": events}


def search_timeline(
    query: str,
    limit: int = 50,
    base_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    needle = (query or "").strip().lower()
    if not needle:
        return []
    entries = query_timeline(limit=500, base_dir=base_dir)
    matches = []
    for entry in entries:
        haystack = json.dumps(entry, ensure_ascii=True).lower()
        if needle in haystack:
            matches.append(entry)
        if len(matches) >= limit:
            break
    return matches


def load_modes(base_dir: Optional[str] = None) -> Dict[str, Any]:
    path = _modes_path(base_dir)
    if not os.path.exists(path):
        return {"nani_mode": False, "streak_mode": False, "updated_at": _now_iso()}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        data = {}
    return {
        "nani_mode": bool(data.get("nani_mode")),
        "streak_mode": bool(data.get("streak_mode")),
        "updated_at": data.get("updated_at") or _now_iso(),
    }


def save_modes(modes: Dict[str, Any], base_dir: Optional[str] = None) -> Dict[str, Any]:
    payload = {
        "nani_mode": bool(modes.get("nani_mode")),
        "streak_mode": bool(modes.get("streak_mode")),
        "updated_at": modes.get("updated_at") or _now_iso(),
    }
    path = _modes_path(base_dir)
    _ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=2)
    return payload


def update_modes(updates: Dict[str, Any], base_dir: Optional[str] = None) -> Dict[str, Any]:
    modes = load_modes(base_dir)
    if "nani_mode" in updates:
        modes["nani_mode"] = bool(updates.get("nani_mode"))
    if "streak_mode" in updates:
        modes["streak_mode"] = bool(updates.get("streak_mode"))
    modes["updated_at"] = _now_iso()
    return save_modes(modes, base_dir)


def _default_streaks() -> Dict[str, Any]:
    return {
        "current_streak": 0,
        "best_streak": 0,
        "last_active_date": "",
        "days": {},
        "updated_at": _now_iso(),
    }


def load_streaks(base_dir: Optional[str] = None) -> Dict[str, Any]:
    path = _streaks_path(base_dir)
    if not os.path.exists(path):
        return _default_streaks()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return _default_streaks()
    default = _default_streaks()
    default.update(data or {})
    default["days"] = data.get("days") or {}
    return default


def save_streaks(streaks: Dict[str, Any], base_dir: Optional[str] = None) -> Dict[str, Any]:
    path = _streaks_path(base_dir)
    _ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(streaks, f, ensure_ascii=True, indent=2)
    return streaks


def record_streak_activity(
    date_value: str = "",
    base_dir: Optional[str] = None,
) -> Dict[str, Any]:
    streaks = load_streaks(base_dir)
    today = date_value or datetime.now(timezone.utc).date().isoformat()
    last_date = streaks.get("last_active_date") or ""
    if last_date != today:
        if last_date:
            try:
                last_dt = datetime.fromisoformat(last_date)
            except ValueError:
                last_dt = None
        else:
            last_dt = None
        if last_dt and (last_dt.date() + timedelta(days=1)).isoformat() == today:
            streaks["current_streak"] = int(streaks.get("current_streak") or 0) + 1
        else:
            streaks["current_streak"] = 1
        streaks["last_active_date"] = today
    streaks["days"][today] = int(streaks["days"].get(today, 0)) + 1
    streaks["best_streak"] = max(
        int(streaks.get("best_streak") or 0), int(streaks.get("current_streak") or 0)
    )
    streaks["updated_at"] = _now_iso()
    return save_streaks(streaks, base_dir)
