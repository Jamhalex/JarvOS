"""Bounded, format-specific normalization for disposable historical staging."""

from base64 import b64decode
from dataclasses import dataclass, field
from hashlib import sha256
import hmac
import json
import math
import re
import sqlite3

from jarvos.infrastructure.historical.capture import MigrationError, canonical, digest
from jarvos.infrastructure.storage.crypto import decrypt_bytes
from jarvos.infrastructure.storage.records import _record_id


MAX_ROW_BYTES = 64 * 1024
MAX_ROWS = 20000
MAX_NODES = 100000
MAX_DEPTH = 40
REFERENCE = re.compile(r"[A-Za-z0-9_.:-]{1,128}", re.ASCII)
STATES = frozenset({
    "INIT", "AUTHORITY_CONFIRMED", "LIMITS_DEFINED", "RELATION_MODE_SET",
    "MINIMAL_CORE_ACTIVE", "OPERATIONAL", "PAUSED", "REVOKED", "ERROR_SAFE",
})


@dataclass
class Observation:
    cursor: str
    raw_hash: str
    kind: str
    original: str = ""
    subtype: str = ""
    details: dict = field(default_factory=dict)
    problem: str = ""
    authenticated: bool = False
    semantic_hash: str = ""


def alias(key, value):
    return hmac.new(key, value.encode("utf-8"), sha256).hexdigest()


def ref(key, value):
    if not isinstance(value, str) or not value:
        return ""
    return value if REFERENCE.fullmatch(value) else "alias:" + alias(key, value)


def _strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _reject_constant(value):
    raise ValueError("invalid JSON constant")


def _object(raw):
    value = json.loads(raw, object_pairs_hook=_strict_object, parse_constant=_reject_constant)
    pending = [(value, 0)]
    visited = 0
    while pending:
        item, depth = pending.pop()
        visited += 1
        if visited > MAX_NODES or depth > MAX_DEPTH:
            raise ValueError("JSON structure exceeds limits")
        if isinstance(item, dict):
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("non-finite number")
    if not isinstance(value, dict):
        raise ValueError("record is not an object")
    return value


def _timestamp(value):
    if type(value) in (int, float):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9TtZz:+.\- ]{4,48}", value, re.ASCII):
        return value
    return None


def _boolean(value):
    return value if type(value) is bool else None


def _metadata(key, row):
    return {
        "timestamp": _timestamp(row.get("timestamp") or row.get("created_at") or row.get("created")),
        "expires": _timestamp(row.get("expires_at", row.get("expires"))),
        "user_visible": _boolean(row.get("user_visible")),
        "deletable": _boolean(row.get("deletable")),
        "retention_hold": _boolean(row.get("retention_hold")),
        "legal_hold": _boolean(row.get("legal_hold")),
        "owner_ref": "alias:" + alias(key, row["owner_id"]) if isinstance(row.get("owner_id"), str) else None,
        "subject_ref": "alias:" + alias(key, row["subject_id"]) if isinstance(row.get("subject_id"), str) else None,
        "retention_known": "retention" in row or "retention_seconds" in row,
        "eligibility": "unverified",
    }


def _transition(key, row):
    prior, following = row.get("previous_state"), row.get("next_state")
    valid = isinstance(prior, str) and prior in STATES and isinstance(following, str) and following in STATES
    return {
        "event": ref(key, row.get("event_id")),
        "source_state": prior if valid else None,
        "target_state": following if valid else None,
        "reversible": _boolean(row.get("reversible")),
        "timestamp": _timestamp(row.get("timestamp")),
    }


def _normalize(profile, key, row, cursor, raw_hash, original=None):
    details = _metadata(key, row)
    if profile in ("consent_map", "consent_jsonl"):
        original = original or row.get("consent_id")
        status = row.get("status")
        if status not in ("active", "revoked", "expired", None):
            raise ValueError("unsupported receipt status")
        subtype = "revocation" if status == "revoked" else "grant"
        details.update({
            "historical_status": status if status in ("revoked", "expired") else "recorded",
            "purpose_recorded": isinstance(row.get("purpose"), str),
            "scope_recorded": isinstance(row.get("scope"), (str, list)),
            "revoked_at": _timestamp(row.get("revoked_at")),
        })
        if not original:
            raise ValueError("missing receipt identity")
        return Observation(cursor, raw_hash, "consent", ref(key, original), subtype, details)
    if profile in ("confirmation_map", "airlock_jsonl"):
        original = original if profile == "confirmation_map" else row.get("plan_id")
        if not isinstance(original, str) or not original:
            raise ValueError("missing confirmation or plan identity")
        level = row.get("level")
        details.update({
            "level": level if level in (0, 1, 2, 3) and type(level) is int else None,
            "declaration_recorded": isinstance(row.get("consent"), dict),
            "consumption": "unknown",
        })
        identifier = "alias:" + alias(key, original) if profile == "confirmation_map" else ref(key, original)
        return Observation(cursor, raw_hash, "confirmation" if profile == "confirmation_map" else "approval",
                           identifier, details=details)
    if profile == "audit_jsonl":
        if row.get("what") == "AUDIT_DELETE" and row.get("decision") == "ALLOW":
            data = row.get("data_used")
            target = ref(key, data.get("entry_id")) if isinstance(data, dict) else ""
            if not target:
                raise ValueError("unresolved audit deletion target")
            return Observation(cursor, raw_hash, "deletion", ref(key, row.get("entry_id")),
                               "legacy", {"target": target, "kind": "audit"})
        return Observation(cursor, raw_hash, "audit", ref(key, row.get("entry_id")), details=details)
    if profile == "encrypted_item":
        identifier = row.get("record_id")
        if not identifier or identifier != _record_id(row):
            raise ValueError("record ID verification failed")
        if row.get("event_type") == "STATE_TRANSITION":
            detail = _transition(key, row["payload"])
            if detail["event"] != ref(key, row.get("event_id")):
                raise ValueError("transition event ID conflict")
            return Observation(cursor, raw_hash, "transition", identifier, details=detail, authenticated=True)
        return Observation(cursor, raw_hash, "record", identifier, details=details, authenticated=True)
    if profile == "encrypted_index":
        identifier = ref(key, row.get("record_id"))
        if not identifier:
            raise ValueError("index item missing")
        return Observation(cursor, raw_hash, "index", identifier, authenticated=True)
    if profile == "metadata_jsonl":
        identifier = ref(key, row.get("record_id"))
        if not identifier:
            raise ValueError("metadata identity missing")
        return Observation(cursor, raw_hash, "metadata", identifier, details=details)
    raise ValueError("unsupported normalization profile")


def _snapshot(key, row, raw_hash):
    state = row.get("current_state")
    revision = row.get("_lifecycle_revision")
    history = row.get("state_history", [])
    if (
        not isinstance(state, str) or state not in STATES or not isinstance(history, list)
        or not all(isinstance(item, str) and item in STATES for item in history)
        or not isinstance(row.get("context"), dict)
        or (revision is not None and (type(revision) is not int or revision < 0))
    ):
        raise ValueError("unverified snapshot")
    yield Observation("snapshot", raw_hash, "snapshot", raw_hash, details={
        "state": state, "revision": revision, "history": history,
        "audit_pending": "_transition_audit_intent" in row,
        "context_consistent": _context_consistent(state, row["context"]),
    })
    event_index = row.get("event_dedup_index", {})
    effects = row.get("pending_effects", [])
    if not isinstance(event_index, dict) or not isinstance(effects, list) or len(event_index) + len(effects) > MAX_ROWS:
        raise ValueError("snapshot collections invalid or over limit")
    for position, (event_id, entry) in enumerate(event_index.items()):
        if not isinstance(entry, dict):
            raise ValueError("invalid event index")
        cursor = f"event:{position}"
        event = _transition(key, {**entry, "event_id": event_id})
        cached = entry.get("result_snapshot")
        cached = cached if isinstance(cached, dict) else {}
        event.update({
            "snapshot": raw_hash,
            "cached_state_matches": cached.get("current_state") == event["target_state"],
            "processed": entry.get("status") == "processed",
        })
        yield Observation(cursor, digest(canonical(entry).encode("ascii")), "event", ref(key, event_id), details=event)
    for index, effect in enumerate(effects):
        if not isinstance(effect, dict) or not ref(key, effect.get("effect_id")):
            raise ValueError("invalid effect descriptor")
        yield Observation(f"effect:{index}", digest(canonical(effect).encode("ascii")), "effect",
                          ref(key, effect["effect_id"]), details={
                              "event": ref(key, effect.get("linked_event_id")),
                              "linked_effect": ref(key, effect.get("linked_effect_id")),
                              "reported_status": effect.get("status") if effect.get("status") in (
                                  "pending", "success", "failed",
                              ) else None,
                          })


def _context_consistent(state, context):
    ordered = ["AUTHORITY_CONFIRMED", "LIMITS_DEFINED", "RELATION_MODE_SET", "MINIMAL_CORE_ACTIVE", "OPERATIONAL"]
    flags = ["authority_confirmed", "limits_defined", "relation_mode", "minimal_core_active", "operational_active"]
    if state == "REVOKED":
        return context.get("revoked") is True
    if state == "PAUSED":
        return context.get("paused") is True
    if state in ordered:
        return all(context.get(flag) for flag in flags[:ordered.index(state) + 1]) and not context.get("revoked")
    return state == "INIT" and not context.get("operational_active") and not context.get("revoked")


def _line_observations(profile, key, data, encryption_key):
    offset = 0
    for index, raw in enumerate(data.splitlines(keepends=True)):
        cursor = str(offset)
        offset += len(raw)
        raw_hash = digest(raw)
        if index >= MAX_ROWS:
            yield Observation(cursor, raw_hash, "invalid", problem="row_count_limit")
            return
        if len(raw) > MAX_ROW_BYTES:
            yield Observation(cursor, raw_hash, "invalid", problem="row_size_limit")
            continue
        if not raw.strip():
            continue
        try:
            if profile == "audit_text":
                timestamp, _, _ = raw.decode("utf-8").split(" | ", 2)
                yield Observation(cursor, raw_hash, "audit", details={"timestamp": _timestamp(timestamp)})
            else:
                if profile == "encrypted_index":
                    raw = _decrypt(encryption_key, b64decode(raw.strip(), altchars=b"-_", validate=True))
                row = _object(raw)
                item = _normalize(profile, key, row, cursor, raw_hash)
                item.semantic_hash = digest(canonical(row).encode("ascii"))
                yield item
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, MigrationError):
            yield Observation(cursor, raw_hash, "invalid", problem="invalid_or_unverified_record")


def _decrypt(key, payload):
    if key is None:
        raise MigrationError("Authenticated source key unavailable")
    try:
        return decrypt_bytes(key, payload)
    except Exception as exc:
        raise MigrationError("Encrypted source authentication failed") from exc


_BACKUP_QUERIES = {
    "consent": "SELECT id, issued, expires, revoked FROM receipts ORDER BY id LIMIT 20001",
    "deletion": "SELECT resource, version, content, intent_id, completed FROM privacy_deletions ORDER BY resource LIMIT 20001",
    "claim": "SELECT id, receipt, revision, status FROM claims ORDER BY id LIMIT 20001",
    "audit": "SELECT id, kind, reference, created FROM journal ORDER BY rowid LIMIT 20001",
}


def _backup(key, data):
    if sqlite3.sqlite_version_info < (3, 31):
        raise MigrationError("SQLite version cannot safely inspect detached backups")
    db = sqlite3.connect(":memory:")
    try:
        if not hasattr(db, "deserialize"):
            raise MigrationError("SQLite backup parser unavailable")
        db.deserialize(data)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        objects = dict(db.execute("SELECT name, type FROM sqlite_schema WHERE type IN ('table', 'view')"))
        for table in ("receipts", "privacy_deletions", "claims", "journal"):
            row = db.execute("SELECT sql FROM sqlite_schema WHERE name = ?", (table,)).fetchone()
            if objects.get(table) != "table" or not row or not row[0].lstrip().upper().startswith("CREATE TABLE"):
                raise MigrationError("Detached backup schema unavailable")
        for kind, query in _BACKUP_QUERIES.items():
            for index, row in enumerate(db.execute(query)):
                cursor = f"{kind}:{index}"
                raw_hash = digest(canonical(row).encode("ascii"))
                if index >= MAX_ROWS:
                    yield Observation(cursor, raw_hash, "invalid", problem="row_count_limit")
                    break
                identifier = ref(key, row[0])
                if not identifier:
                    yield Observation(cursor, raw_hash, "invalid", problem="invalid_or_unverified_record")
                elif kind == "consent":
                    yield Observation(cursor, raw_hash, kind, identifier, "revocation" if row[3] == 1 else "grant",
                                      {"issued": _timestamp(row[1]), "expires": _timestamp(row[2])})
                elif kind == "deletion":
                    yield Observation(cursor, raw_hash, kind, identifier, "opaque", {
                        "version": ref(key, row[1]), "content": ref(key, row[2]),
                        "intent": ref(key, row[3]), "completed": row[4] == 1,
                    })
                elif kind == "claim":
                    yield Observation(cursor, raw_hash, kind, identifier, details={
                        "receipt": ref(key, row[1]), "revision": row[2] if type(row[2]) is int else None,
                        "reported_status": row[3] if row[3] in (
                            "reserved", "started", "succeeded", "failed", "uncertain", "invalidated",
                        ) else None,
                    })
                else:
                    details = {"timestamp": _timestamp(row[3])}
                    if row[1] in {"execution.start", "execution.succeeded", "execution.failed", "execution.uncertain"}:
                        claim = ref(key, row[2])
                        if claim:
                            details.update({"claim_marker": row[1], "claim": claim})
                    yield Observation(cursor, raw_hash, kind, identifier, details=details)
    finally:
        db.close()


def observations(source, data, key, encryption_key=None):
    profile = source["profile"]
    if profile in ("consent_jsonl", "airlock_jsonl", "audit_jsonl", "audit_text", "encrypted_index", "metadata_jsonl"):
        yield from _line_observations(profile, key, data, encryption_key)
        return
    raw_hash = digest(data)
    try:
        if profile == "enforcement_backup":
            rows = list(_backup(key, data))
        elif profile == "snapshot":
            rows = list(_snapshot(key, _object(data), raw_hash))
        elif profile in ("consent_map", "confirmation_map"):
            source_map = _object(data)
            if len(source_map) > MAX_ROWS:
                raise ValueError("invalid source map")
            rows = []
            for position, (original, row) in enumerate(source_map.items()):
                try:
                    if not isinstance(row, dict):
                        raise ValueError("invalid source map row")
                    item = _normalize(profile, key, row, str(position), digest(canonical(row).encode("ascii")), original)
                except (ValueError, TypeError, KeyError):
                    item = Observation(str(position), raw_hash, "invalid", problem="invalid_or_unverified_record")
                rows.append(item)
        else:
            decoded = _decrypt(encryption_key, data)
            row = _object(decoded)
            item = _normalize(profile, key, row, "0", raw_hash)
            item.semantic_hash = digest(canonical(row).encode("ascii"))
            rows = [item]
    except (sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, UnicodeError, RecursionError):
        problem = "authentication_unavailable" if profile == "encrypted_item" else "invalid_or_unverified_source"
        yield Observation("0", raw_hash, "invalid", problem=problem)
        return
    yield from rows
