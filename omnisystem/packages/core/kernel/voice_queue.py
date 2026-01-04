import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from omnisystem.packages.core.experiments import frankenstein_data_core
from omnisystem.packages.core.kernel.names import CORE


def _now_ts() -> float:
    return time.time()


def _iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _as_ts(value: Optional[object]) -> float:
    if value is None:
        return _now_ts()
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        return value.timestamp()
    raise TypeError("now must be float, int, datetime, or None")


class VoiceQueue:
    def __init__(
        self,
        max_depth: int = 50,
        dedupe_window_s: int = 4,
        data_dir: Optional[str] = None,
    ) -> None:
        self._max_depth = max(1, int(max_depth))
        self._dedupe_window_s = max(1, int(dedupe_window_s))
        self._data_dir = data_dir
        self._lock = threading.Lock()
        self._items: List[Dict[str, object]] = []
        self._dropped_expired = 0
        self._dropped_overflow = 0
        self._enqueued = 0
        self._popped = 0
        self._last_enqueue_ts: Optional[str] = None
        self._last_emit_ts: Optional[str] = None

    def enqueue(
        self,
        line: str,
        tone: str,
        tags: List[str],
        ttl_s: int = 30,
        priority: int = 0,
        dedupe_key: str = "",
    ) -> Dict[str, object]:
        if not isinstance(tags, list):
            raise TypeError("tags must be a list[str]")
        line = str(line or "").strip()
        if not line:
            raise ValueError("line is required")
        now = _now_ts()
        ttl_s = max(1, int(ttl_s))
        priority = int(priority)
        dedupe_key = str(dedupe_key or "").strip()
        with self._lock:
            self._drop_expired(now)
            existing = self._dedupe_match(line, dedupe_key, now)
            if existing:
                return dict(existing, deduped=True, enqueued=False)
            created_ts = now
            expires_ts = now + ttl_s
            item = {
                "id": uuid.uuid4().hex,
                "line": line,
                "tone": str(tone or "neutral"),
                "tags": [str(tag) for tag in tags],
                "created_at": _iso_from_ts(created_ts),
                "expires_at": _iso_from_ts(expires_ts),
                "priority": priority,
                "dedupe_key": dedupe_key,
                "_created_ts": created_ts,
                "_expires_ts": expires_ts,
            }
            self._items.append(item)
            self._enqueued += 1
            self._last_enqueue_ts = _iso_from_ts(created_ts)
            self._append_event("ENQUEUE", item)
            self._audit_event("VOICE_ENQUEUED", item)
            self._drop_overflow()
            return dict(item, deduped=False, enqueued=True)

    def peek(self, now: Optional[object] = None) -> Optional[Dict[str, object]]:
        ts = _as_ts(now)
        with self._lock:
            self._drop_expired(ts)
            if not self._items:
                return None
            item = self._next_item()
            return self._public_item(item)

    def pop(self, now: Optional[object] = None) -> Optional[Dict[str, object]]:
        ts = _as_ts(now)
        with self._lock:
            self._drop_expired(ts)
            if not self._items:
                return None
            item = self._next_item()
            self._items.remove(item)
            self._popped += 1
            self._last_emit_ts = _iso_from_ts(ts)
            public = self._public_item(item)
            self._append_event("POP", item)
            self._audit_event("VOICE_POPPED", public)
            return public

    def stats(self, now: Optional[object] = None) -> Dict[str, object]:
        ts = _as_ts(now)
        with self._lock:
            self._drop_expired(ts)
            return {
                "queue_depth": len(self._items),
                "dropped": self._dropped_expired + self._dropped_overflow,
                "dropped_expired": self._dropped_expired,
                "dropped_overflow": self._dropped_overflow,
                "enqueued": self._enqueued,
                "popped": self._popped,
                "last_enqueue_ts": self._last_enqueue_ts,
                "last_emit_ts": self._last_emit_ts,
            }

    def snapshot(self, now: Optional[object] = None) -> List[Dict[str, object]]:
        ts = _as_ts(now)
        with self._lock:
            self._drop_expired(ts)
            ordered = sorted(
                self._items,
                key=lambda item: (-int(item.get("priority") or 0), float(item.get("_created_ts") or 0.0)),
            )
            return [self._public_item(item) for item in ordered]

    def _data_path(self) -> str:
        base_dir = self._data_dir or frankenstein_data_core._data_core_dir(None)
        os.makedirs(base_dir, exist_ok=True)
        return os.path.join(base_dir, "voice_queue.jsonl")

    def _append_event(self, event: str, item: Dict[str, object]) -> None:
        payload = {
            "ts": _iso_from_ts(_now_ts()),
            "event": event,
            "item": self._public_item(item),
        }
        path = self._data_path()
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=True) + "\n")

    def _audit_event(self, event: str, item: Dict[str, object]) -> None:
        frankenstein_data_core.append_event(
            {
                "event": event,
                "decision": "ALLOW",
                "actor": CORE,
                "reason": "voice queue",
                "payload": item,
            },
            kind="audit_log",
        )

    def _public_item(self, item: Dict[str, object]) -> Dict[str, object]:
        return {
            "id": item.get("id"),
            "line": item.get("line"),
            "tone": item.get("tone"),
            "tags": item.get("tags") or [],
            "created_at": item.get("created_at"),
            "expires_at": item.get("expires_at"),
            "priority": item.get("priority"),
            "dedupe_key": item.get("dedupe_key"),
        }

    def _drop_expired(self, now: float) -> None:
        expired: List[Dict[str, object]] = []
        for item in list(self._items):
            if float(item.get("_expires_ts") or 0.0) <= now:
                expired.append(item)
        if not expired:
            return
        for item in expired:
            self._items.remove(item)
            self._dropped_expired += 1
            public = self._public_item(item)
            self._append_event("DROP", {"reason": "expired", **public})
            self._audit_event("VOICE_DROPPED_EXPIRED", public)

    def _drop_overflow(self) -> None:
        while len(self._items) > self._max_depth:
            oldest = min(self._items, key=lambda item: float(item.get("_created_ts") or 0.0))
            self._items.remove(oldest)
            self._dropped_overflow += 1
            public = self._public_item(oldest)
            self._append_event("DROP", {"reason": "overflow", **public})
            self._audit_event("VOICE_DROPPED_OVERFLOW", public)

    def _dedupe_match(self, line: str, dedupe_key: str, now: float) -> Optional[Dict[str, object]]:
        if dedupe_key:
            for item in self._items:
                if item.get("dedupe_key") == dedupe_key:
                    if float(item.get("_expires_ts") or 0.0) > now:
                        return item
        else:
            for item in self._items:
                if item.get("line") == line:
                    created_ts = float(item.get("_created_ts") or 0.0)
                    if now - created_ts <= self._dedupe_window_s:
                        return item
        return None

    def _next_item(self) -> Dict[str, object]:
        return sorted(
            self._items,
            key=lambda item: (-int(item.get("priority") or 0), float(item.get("_created_ts") or 0.0)),
        )[0]
