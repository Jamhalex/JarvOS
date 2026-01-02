"""Sandboxed filesystem actions for JarvOS."""

import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.core.kernel.audit import write_audit
from omnisystem.packages.jarvos.registry import ActionRegistry


MAX_READ_BYTES = 64 * 1024
MAX_READ_LINES = 200
MAX_LIST_ENTRIES = 200
MAX_WRITE_BYTES = 4 * 1024
MAX_SEARCH_FILES = 50
MAX_SEARCH_MATCHES = 100
MAX_SEARCH_DIRS = 200
MAX_PREVIEW_CHARS = 200
CHANGE_TTL_SECONDS = 10 * 60
BUNDLE_TTL_SECONDS = 10 * 60


def _repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _sandbox_root() -> str:
    override = os.environ.get("JARVOS_SANDBOX_DIR")
    base = override or os.path.join(_repo_root(), "sandbox")
    return os.path.realpath(base)


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _fs_audit_path() -> str:
    return os.path.join(_runtime_dir(), "heartbeat", "filesystem_audit.log")


def _changes_dir() -> str:
    return os.path.join(_runtime_dir(), "changes")


def _bundles_dir() -> str:
    return os.path.join(_runtime_dir(), "bundles")


def _change_paths(change_id: str) -> Tuple[str, str]:
    base = os.path.join(_changes_dir(), change_id)
    return f"{base}.json", f"{base}.data"


def _bundle_path(bundle_id: str) -> str:
    return os.path.join(_bundles_dir(), f"{bundle_id}.json")


def _contains_traversal(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return ".." in Path(normalized).parts


def _normalize_sandbox_path(path: str) -> Tuple[bool, str, str]:
    if not path:
        return False, "", "Missing path"
    path = path.strip()
    if not path:
        return False, "", "Missing path"
    if "\x00" in path:
        return False, "", "Null bytes not allowed"
    if "~" in path:
        return False, "", "Tilde expansion not allowed"
    if _contains_traversal(path):
        return False, "", "Path traversal not allowed"

    sandbox_root = _sandbox_root()
    if os.path.isabs(path):
        return False, "", "Absolute paths not allowed"
    normalized = path.replace("\\", "/")
    if not (normalized == "sandbox" or normalized.startswith("sandbox/")):
        return False, "", "Path must start with sandbox"
    remainder = normalized[len("sandbox") :].lstrip("/")
    candidate = os.path.abspath(os.path.join(sandbox_root, remainder))

    resolved = os.path.realpath(candidate)
    if os.path.commonpath([resolved, sandbox_root]) != sandbox_root:
        return False, resolved, "Path escapes sandbox"
    return True, resolved, ""


def validate_sandbox_path(path: str) -> Tuple[bool, str, str]:
    return _normalize_sandbox_path(path)


def _audit_attempt(
    action: str,
    decision: str,
    reason: str,
    normalized_path: str,
    size: Dict[str, int],
    extra: Dict[str, object] = None,
) -> None:
    payload = {
        "action": action,
        "decision": decision,
        "reason": reason,
        "normalized_path": normalized_path,
        "size": size,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if extra:
        payload.update(extra)
    os.makedirs(os.path.dirname(_fs_audit_path()), exist_ok=True)
    write_audit(_fs_audit_path(), "FILESYSTEM", payload)


def _extract_path(intent: dict, context: dict, verb: str) -> str:
    params = context.get("params") or {}
    if isinstance(params, dict) and params.get("path"):
        return str(params.get("path", ""))
    raw = str(context.get("input", "")).strip()
    lowered = raw.lower()
    if lowered.startswith(f"{verb} "):
        return raw.split(" ", 1)[1].strip()
    return ""


def _extract_search_params(context: dict) -> Tuple[str, object]:
    params = context.get("params") or {}
    if isinstance(params, dict) and params.get("path") and params.get("query"):
        return str(params.get("path", "")), params.get("query")
    raw = str(context.get("input", "")).strip()
    lowered = raw.lower()
    if lowered.startswith("search "):
        remainder = raw.split(" ", 1)[1].strip()
        parts = remainder.split(" ", 1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1]
        return parts[0].strip(), ""
    return "", ""


def _extract_write_params(context: dict) -> Tuple[str, object, str]:
    params = context.get("params") or {}
    if isinstance(params, dict) and params.get("path") and "content" in params:
        return str(params.get("path", "")), params.get("content"), str(params.get("mode", ""))
    raw = str(context.get("input", "")).strip()
    lowered = raw.lower()
    if lowered.startswith("write ") or lowered.startswith("append "):
        verb = lowered.split(" ", 1)[0]
        remainder = raw.split(" ", 1)[1].strip()
        parts = remainder.split(" ", 1)
        path = parts[0].strip() if parts else ""
        content = parts[1] if len(parts) > 1 else ""
        return path, content, "append" if verb == "append" else "write"
    return "", "", ""


def _is_text_file(path: str) -> bool:
    try:
        with open(path, "rb") as handle:
            chunk = handle.read(1024)
        if b"\x00" in chunk:
            return False
        chunk.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return True


def _format_sandbox_path(path: str) -> str:
    sandbox_root = _sandbox_root()
    try:
        relative = os.path.relpath(path, sandbox_root)
    except ValueError:
        return path
    if relative == ".":
        return "sandbox"
    return f"sandbox/{relative.replace(os.sep, '/')}"


def _preview_content(content: str) -> str:
    if len(content) <= MAX_PREVIEW_CHARS:
        return content
    return f"{content[:MAX_PREVIEW_CHARS]}\n... [truncated]"


def _safe_preview(content: str) -> str:
    if not content:
        return ""
    limit = MAX_PREVIEW_CHARS
    if len(content) <= limit:
        limit = max(0, len(content) - 1)
    preview = content[:limit]
    if len(content) > limit:
        preview = f"{preview}\n... [truncated]"
    return preview


def _normalize_self_review(value: object) -> Optional[Dict[str, object]]:
    if not isinstance(value, dict):
        return None
    summary = value.get("summary")
    rationale = value.get("rationale")
    risks_value = value.get("risks")
    confidence = value.get("confidence")
    normalized: Dict[str, object] = {}
    if isinstance(summary, str) and summary.strip():
        normalized["summary"] = summary.strip()
    if isinstance(rationale, str) and rationale.strip():
        normalized["rationale"] = rationale.strip()
    risks: List[str] = []
    if isinstance(risks_value, list):
        for item in risks_value:
            if isinstance(item, str) and item.strip():
                risks.append(item.strip())
    if risks:
        normalized["risks"] = risks
    if isinstance(confidence, (int, float)):
        normalized["confidence"] = max(0.0, min(1.0, float(confidence)))
    return normalized or None


def _read_file_head(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_PREVIEW_CHARS * 2)
    except OSError:
        return ""


def _read_file_tail(path: str) -> str:
    max_bytes = MAX_PREVIEW_CHARS * 4
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            chunk = handle.read(max_bytes)
        text = chunk.decode("utf-8", "replace")
        if len(text) > MAX_PREVIEW_CHARS * 2:
            text = text[-(MAX_PREVIEW_CHARS * 2) :]
        return text
    except OSError:
        return ""


def _cleanup_expired_changes() -> None:
    if not os.path.isdir(_changes_dir()):
        return
    for name in os.listdir(_changes_dir()):
        if not name.endswith(".json"):
            continue
        meta_path = os.path.join(_changes_dir(), name)
        try:
            with open(meta_path, "r", encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, json.JSONDecodeError):
            continue
        if _is_change_expired(meta):
            change_id = meta.get("change_id", "")
            _delete_change(change_id)


def _cleanup_expired_bundles() -> None:
    if not os.path.isdir(_bundles_dir()):
        return
    for name in os.listdir(_bundles_dir()):
        if not name.endswith(".json"):
            continue
        path = os.path.join(_bundles_dir(), name)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, json.JSONDecodeError):
            continue
        if _is_change_expired(meta):
            try:
                os.remove(path)
            except OSError:
                continue


def _is_change_expired(meta: Dict[str, object]) -> bool:
    expires_at = str(meta.get("expires_at", "")).strip()
    if not expires_at:
        return True
    try:
        expires = datetime.fromisoformat(expires_at)
    except ValueError:
        return True
    try:
        return datetime.now(timezone.utc) >= expires
    except TypeError:
        return True


def _load_change_meta(change_id: str) -> Optional[Dict[str, object]]:
    meta_path, _ = _change_paths(change_id)
    try:
        with open(meta_path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None


def _load_bundle_meta(bundle_id: str) -> Optional[Dict[str, object]]:
    path = _bundle_path(bundle_id)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None


def _load_change_content(change_id: str) -> Optional[str]:
    _, data_path = _change_paths(change_id)
    try:
        with open(data_path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def _write_change(change_id: str, meta: Dict[str, object], content: str) -> None:
    os.makedirs(_changes_dir(), exist_ok=True)
    meta_path, data_path = _change_paths(change_id)
    with open(data_path, "w", encoding="utf-8") as handle:
        handle.write(content)
    with open(meta_path, "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=True)


def _write_bundle(bundle_id: str, meta: Dict[str, object]) -> None:
    os.makedirs(_bundles_dir(), exist_ok=True)
    path = _bundle_path(bundle_id)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=True)


def _delete_change(change_id: str) -> None:
    meta_path, data_path = _change_paths(change_id)
    for path in (meta_path, data_path):
        try:
            os.remove(path)
        except OSError:
            continue


def _delete_bundle(bundle_id: str) -> None:
    path = _bundle_path(bundle_id)
    try:
        os.remove(path)
    except OSError:
        return


def list_dir_action(intent: dict, context: dict) -> dict:
    path = _extract_path(intent, context, "list")
    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        _audit_attempt("LIST_DIR", "DENY", reason, resolved, {"entries": 0})
        return {"ok": False, "reason": reason}
    if not os.path.exists(resolved):
        reason = "Path does not exist"
        _audit_attempt("LIST_DIR", "DENY", reason, resolved, {"entries": 0})
        return {"ok": False, "reason": reason}
    if not os.path.isdir(resolved):
        reason = "Path is not a directory"
        _audit_attempt("LIST_DIR", "DENY", reason, resolved, {"entries": 0})
        return {"ok": False, "reason": reason}
    entries = sorted(os.listdir(resolved))
    total_entries = len(entries)
    truncated = False
    if total_entries > MAX_LIST_ENTRIES:
        entries = entries[:MAX_LIST_ENTRIES]
        truncated = True
    output = "\n".join(entries)
    if truncated:
        output = f"{output}\n... [truncated]"
    reason = "Listed directory" if not truncated else "Listed directory (truncated)"
    _audit_attempt("LIST_DIR", "ALLOW", reason, resolved, {"entries": len(entries)})
    return {
        "ok": True,
        "output": output,
        "output_json": entries,
        "metadata": {"truncated": truncated, "total_entries": total_entries},
    }


def read_file_action(intent: dict, context: dict) -> dict:
    path = _extract_path(intent, context, "read")
    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        _audit_attempt("READ_FILE", "DENY", reason, resolved, {"bytes": 0, "lines": 0})
        return {"ok": False, "reason": reason}
    if not os.path.exists(resolved):
        reason = "Path does not exist"
        _audit_attempt("READ_FILE", "DENY", reason, resolved, {"bytes": 0, "lines": 0})
        return {"ok": False, "reason": reason}
    if not os.path.isfile(resolved):
        reason = "Path is not a file"
        _audit_attempt("READ_FILE", "DENY", reason, resolved, {"bytes": 0, "lines": 0})
        return {"ok": False, "reason": reason}

    lines = []
    bytes_read = 0
    truncated = False
    with open(resolved, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line_bytes = len(line.encode("utf-8", "replace"))
            if bytes_read + line_bytes > MAX_READ_BYTES or len(lines) >= MAX_READ_LINES:
                truncated = True
                break
            lines.append(line)
            bytes_read += line_bytes

    output = "".join(lines)
    if truncated:
        output = f"{output}\n... [truncated]"
    _audit_attempt(
        "READ_FILE",
        "ALLOW",
        "Read file" if not truncated else "Read file (truncated)",
        resolved,
        {"bytes": bytes_read, "lines": len(lines)},
    )
    return {
        "ok": True,
        "output": output,
        "metadata": {"truncated": truncated, "bytes": bytes_read, "lines": len(lines)},
    }


def write_file_action(intent: dict, context: dict) -> dict:
    path, content, mode = _extract_write_params(context)
    mode = (mode or "write").strip().lower()
    self_review = _normalize_self_review((context.get("params") or {}).get("self_review"))
    if not path:
        _audit_attempt("WRITE_FILE", "DENY", "Missing path", "", {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": "Missing path"}
    if mode not in {"write", "append"}:
        _audit_attempt("WRITE_FILE", "DENY", "Invalid mode", "", {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": "Invalid mode"}
    if not isinstance(content, str):
        _audit_attempt("WRITE_FILE", "DENY", "Content must be text", "", {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": "Content must be text"}
    if not content:
        _audit_attempt("WRITE_FILE", "DENY", "Missing content", "", {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": "Missing content"}
    if "\x00" in content:
        _audit_attempt("WRITE_FILE", "DENY", "Binary content not allowed", "", {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": "Binary content not allowed"}

    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        _audit_attempt("WRITE_FILE", "DENY", reason, resolved, {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": reason}

    parent_dir = os.path.dirname(resolved)
    if not os.path.exists(parent_dir):
        reason = "Parent directory does not exist"
        _audit_attempt("WRITE_FILE", "DENY", reason, resolved, {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": reason}
    if not os.path.isdir(parent_dir):
        reason = "Parent path is not a directory"
        _audit_attempt("WRITE_FILE", "DENY", reason, resolved, {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": reason}
    if os.path.exists(resolved) and os.path.isdir(resolved):
        reason = "Path is a directory"
        _audit_attempt("WRITE_FILE", "DENY", reason, resolved, {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": reason}

    content_bytes = content.encode("utf-8", "strict")
    if len(content_bytes) > MAX_WRITE_BYTES:
        reason = "Content exceeds max bytes"
        _audit_attempt("WRITE_FILE", "DENY", reason, resolved, {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": reason}

    _cleanup_expired_changes()
    change_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=CHANGE_TTL_SECONDS)
    preview = _preview_content(content)
    sandbox_path = _format_sandbox_path(resolved)
    meta = {
        "change_id": change_id,
        "path": sandbox_path,
        "mode": mode,
        "bytes": len(content_bytes),
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "caller": str(intent.get("channel", "")),
        "session_id": str((context.get("params") or {}).get("session_id", "")),
    }
    if self_review:
        meta["self_review"] = self_review
    _write_change(change_id, meta, content)
    _audit_attempt(
        "WRITE_FILE",
        "ALLOW",
        "Staged change",
        resolved,
        {"bytes": len(content_bytes)},
        extra={"mode": mode, "change_id": change_id},
    )
    return {
        "ok": True,
        "output": str(
            {
                "change_id": change_id,
                "path": sandbox_path,
                "mode": mode,
                "bytes": len(content_bytes),
                "preview": preview,
                "expires_at": expires_at.isoformat(),
            }
        ),
        "output_json": {
            "change_id": change_id,
            "path": sandbox_path,
            "mode": mode,
            "bytes": len(content_bytes),
            "preview": preview,
            "expires_at": expires_at.isoformat(),
        },
        "metadata": {"bytes_staged": len(content_bytes), "mode": mode, "expires_at": expires_at.isoformat()},
    }


def search_text_action(intent: dict, context: dict) -> dict:
    path, query = _extract_search_params(context)
    if not path:
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            "Missing path",
            "",
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": "Missing path"}
    if not isinstance(query, str):
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            "Query must be text",
            "",
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": "Query must be text"}
    if not query:
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            "Missing query",
            "",
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": "Missing query"}
    if "\x00" in query:
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            "Binary query not allowed",
            "",
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": "Binary query not allowed"}

    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            reason,
            resolved,
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": reason}
    if not os.path.exists(resolved):
        reason = "Path does not exist"
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            reason,
            resolved,
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": reason}

    matches: List[str] = []
    files_scanned = 0
    dirs_scanned = 0

    def scan_file(file_path: str) -> None:
        nonlocal files_scanned
        if files_scanned >= MAX_SEARCH_FILES or len(matches) >= MAX_SEARCH_MATCHES:
            return
        files_scanned += 1
        if not _is_text_file(file_path):
            return
        try:
            with open(file_path, "r", encoding="utf-8", errors="strict") as handle:
                for line_no, line in enumerate(handle, start=1):
                    if query in line:
                        entry = f"{_format_sandbox_path(file_path)}:{line_no}:{line.rstrip()}"
                        matches.append(entry)
                        if len(matches) >= MAX_SEARCH_MATCHES:
                            return
        except (OSError, UnicodeDecodeError):
            return

    if os.path.isfile(resolved):
        if not _is_text_file(resolved):
            reason = "File is not text"
            _audit_attempt(
                "SEARCH_TEXT",
                "DENY",
                reason,
                resolved,
                {"matches": 0},
                extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
            )
            return {"ok": False, "reason": reason}
        scan_file(resolved)
    elif os.path.isdir(resolved):
        for root, dirnames, filenames in os.walk(resolved):
            dirs_scanned += 1
            if dirs_scanned > MAX_SEARCH_DIRS:
                reason = "Directory traversal limit exceeded"
                _audit_attempt(
                    "SEARCH_TEXT",
                    "DENY",
                    reason,
                    resolved,
                    {"matches": len(matches)},
                    extra={
                        "query": query,
                        "files_scanned": files_scanned,
                        "matches_returned": len(matches),
                        "dirs_scanned": dirs_scanned,
                    },
                )
                return {"ok": False, "reason": reason}
            dirnames.sort()
            filenames.sort()
            for filename in filenames:
                if files_scanned >= MAX_SEARCH_FILES or len(matches) >= MAX_SEARCH_MATCHES:
                    break
                scan_file(os.path.join(root, filename))
            if files_scanned >= MAX_SEARCH_FILES or len(matches) >= MAX_SEARCH_MATCHES:
                break
    else:
        reason = "Path is not a file or directory"
        _audit_attempt(
            "SEARCH_TEXT",
            "DENY",
            reason,
            resolved,
            {"matches": 0},
            extra={"query": query, "files_scanned": 0, "matches_returned": 0, "dirs_scanned": 0},
        )
        return {"ok": False, "reason": reason}

    _audit_attempt(
        "SEARCH_TEXT",
        "ALLOW",
        "Search complete",
        resolved,
        {"matches": len(matches)},
        extra={
            "query": query,
            "files_scanned": files_scanned,
            "matches_returned": len(matches),
            "dirs_scanned": dirs_scanned,
        },
    )
    return {
        "ok": True,
        "output": "\n".join(matches),
        "output_json": matches,
        "metadata": {
            "files_scanned": files_scanned,
            "matches_returned": len(matches),
            "dirs_scanned": dirs_scanned,
            "max_files": MAX_SEARCH_FILES,
            "max_matches": MAX_SEARCH_MATCHES,
            "max_dirs": MAX_SEARCH_DIRS,
        },
    }


def stat_file_action(intent: dict, context: dict) -> dict:
    path = _extract_path(intent, context, "stat")
    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        _audit_attempt("STAT_FILE", "DENY", reason, resolved, {"bytes": 0})
        return {"ok": False, "reason": reason}
    if not os.path.exists(resolved):
        reason = "Path does not exist"
        _audit_attempt("STAT_FILE", "DENY", reason, resolved, {"bytes": 0})
        return {"ok": False, "reason": reason}
    if os.path.isfile(resolved):
        file_type = "file"
    elif os.path.isdir(resolved):
        file_type = "dir"
    else:
        reason = "Path is not a file or directory"
        _audit_attempt("STAT_FILE", "DENY", reason, resolved, {"bytes": 0})
        return {"ok": False, "reason": reason}
    stat = os.stat(resolved)
    payload = {
        "size": stat.st_size,
        "modified_time": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "type": file_type,
    }
    _audit_attempt("STAT_FILE", "ALLOW", "Stat complete", resolved, {"bytes": stat.st_size})
    return {"ok": True, "output": str(payload), "output_json": payload}


def commit_write_action(intent: dict, context: dict) -> dict:
    change_id = str((context.get("params") or {}).get("change_id", "")).strip()
    if not change_id:
        _audit_attempt("COMMIT_WRITE", "DENY", "Missing change_id", "", {"bytes": 0})
        return {"ok": False, "reason": "Missing change_id"}
    meta = _load_change_meta(change_id)
    if meta is not None and _is_change_expired(meta):
        _audit_attempt("COMMIT_WRITE", "DENY", "Change expired", "", {"bytes": 0}, extra={"change_id": change_id})
        _delete_change(change_id)
        return {"ok": False, "reason": "Change expired"}
    _cleanup_expired_changes()
    if meta is None:
        _audit_attempt("COMMIT_WRITE", "DENY", "Change not found", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Change not found"}
    caller = str(intent.get("channel", ""))
    session_id = str((context.get("params") or {}).get("session_id", "")).strip()
    meta_session = str(meta.get("session_id", "")).strip()
    if not meta_session:
        _audit_attempt(
            "COMMIT_WRITE",
            "DENY",
            "Missing session binding",
            "",
            {"bytes": 0},
            extra={"change_id": change_id},
        )
        return {"ok": False, "reason": "Missing session binding"}
    if not session_id or session_id != meta_session:
        _audit_attempt("COMMIT_WRITE", "DENY", "Session mismatch", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Session mismatch"}
    if caller != str(meta.get("caller", "")):
        _audit_attempt("COMMIT_WRITE", "DENY", "Caller mismatch", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Caller mismatch"}
    path = str(meta.get("path", ""))
    mode = str(meta.get("mode", "write")).lower()
    content = _load_change_content(change_id)
    if content is None:
        _audit_attempt("COMMIT_WRITE", "DENY", "Staged content missing", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Staged content missing"}
    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        _audit_attempt("COMMIT_WRITE", "DENY", reason, resolved, {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": reason}
    parent_dir = os.path.dirname(resolved)
    if not os.path.exists(parent_dir):
        reason = "Parent directory does not exist"
        _audit_attempt("COMMIT_WRITE", "DENY", reason, resolved, {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": reason}
    if not os.path.isdir(parent_dir):
        reason = "Parent path is not a directory"
        _audit_attempt("COMMIT_WRITE", "DENY", reason, resolved, {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": reason}
    if os.path.exists(resolved) and os.path.isdir(resolved):
        reason = "Path is a directory"
        _audit_attempt("COMMIT_WRITE", "DENY", reason, resolved, {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": reason}
    content_bytes = content.encode("utf-8", "strict")
    if len(content_bytes) > MAX_WRITE_BYTES:
        reason = "Content exceeds max bytes"
        _audit_attempt("COMMIT_WRITE", "DENY", reason, resolved, {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": reason}
    try:
        if mode == "append":
            with open(resolved, "a", encoding="utf-8") as handle:
                handle.write(content)
        else:
            fd, tmp_path = tempfile.mkstemp(prefix=".jarvos_tmp_", dir=parent_dir)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(content)
                os.replace(tmp_path, resolved)
            finally:
                try:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                except OSError:
                    pass
    except OSError as exc:
        reason = f"Write failed: {exc}"
        _audit_attempt("COMMIT_WRITE", "DENY", reason, resolved, {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": reason}
    _delete_change(change_id)
    _audit_attempt(
        "COMMIT_WRITE",
        "ALLOW",
        "Committed change",
        resolved,
        {"bytes": len(content_bytes)},
        extra={"mode": mode, "change_id": change_id},
    )
    return {
        "ok": True,
        "output": f"Committed {len(content_bytes)} bytes to {_format_sandbox_path(resolved)}",
        "metadata": {"bytes_written": len(content_bytes), "mode": mode, "change_id": change_id},
    }


def rollback_write_action(intent: dict, context: dict) -> dict:
    change_id = str((context.get("params") or {}).get("change_id", "")).strip()
    if not change_id:
        _audit_attempt("ROLLBACK_WRITE", "DENY", "Missing change_id", "", {"bytes": 0})
        return {"ok": False, "reason": "Missing change_id"}
    meta = _load_change_meta(change_id)
    if meta is not None and _is_change_expired(meta):
        _audit_attempt("ROLLBACK_WRITE", "DENY", "Change expired", "", {"bytes": 0}, extra={"change_id": change_id})
        _delete_change(change_id)
        return {"ok": False, "reason": "Change expired"}
    _cleanup_expired_changes()
    if meta is None:
        _audit_attempt("ROLLBACK_WRITE", "DENY", "Change not found", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Change not found"}
    caller = str(intent.get("channel", ""))
    session_id = str((context.get("params") or {}).get("session_id", "")).strip()
    meta_session = str(meta.get("session_id", "")).strip()
    if not meta_session:
        _audit_attempt(
            "ROLLBACK_WRITE",
            "DENY",
            "Missing session binding",
            "",
            {"bytes": 0},
            extra={"change_id": change_id},
        )
        return {"ok": False, "reason": "Missing session binding"}
    if not session_id or session_id != meta_session:
        _audit_attempt("ROLLBACK_WRITE", "DENY", "Session mismatch", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Session mismatch"}
    if caller != str(meta.get("caller", "")):
        _audit_attempt("ROLLBACK_WRITE", "DENY", "Caller mismatch", "", {"bytes": 0}, extra={"change_id": change_id})
        return {"ok": False, "reason": "Caller mismatch"}
    _delete_change(change_id)
    _audit_attempt("ROLLBACK_WRITE", "ALLOW", "Rolled back change", "", {"bytes": 0}, extra={"change_id": change_id})
    return {"ok": True, "output": f"Rolled back change {change_id}"}


def _build_review_payload(
    change_id: str,
    meta: Dict[str, object],
    path: str,
    mode: str,
    bytes_count: int,
    before_raw: str,
    after_raw: str,
) -> Dict[str, object]:
    payload: Dict[str, object] = {
        "change_id": change_id,
        "path": path,
        "mode": mode,
        "bytes": bytes_count,
        "expires_at": str(meta.get("expires_at", "")),
        "session_id": str(meta.get("session_id", "")),
        "caller": str(meta.get("caller", "")),
        "diff": {
            "before": _safe_preview(before_raw),
            "after": _safe_preview(after_raw),
        },
    }
    if isinstance(meta.get("self_review"), dict):
        payload["self_review"] = meta.get("self_review")
    return payload


def review_write_action(intent: dict, context: dict) -> dict:
    change_id = str((context.get("params") or {}).get("change_id", "")).strip()
    if not change_id:
        log_audit(
            what="REVIEW_WRITE",
            why="Missing change_id",
            data_used={"change_id": "", "path": "", "bytes": 0},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Missing change_id"}
    meta = _load_change_meta(change_id)
    if meta is not None and _is_change_expired(meta):
        log_audit(
            what="REVIEW_WRITE",
            why="Change expired",
            data_used={"change_id": change_id, "path": "", "bytes": 0},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Change expired"}
    if meta is None:
        log_audit(
            what="REVIEW_WRITE",
            why="Change not found",
            data_used={"change_id": change_id, "path": "", "bytes": 0},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Change not found"}
    caller = str(intent.get("channel", ""))
    session_id = str((context.get("params") or {}).get("session_id", "")).strip()
    meta_session = str(meta.get("session_id", "")).strip()
    if not meta_session:
        log_audit(
            what="REVIEW_WRITE",
            why="Missing session binding",
            data_used={"change_id": change_id, "path": str(meta.get("path", "")), "bytes": int(meta.get("bytes", 0))},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Missing session binding"}
    if not session_id or session_id != meta_session:
        log_audit(
            what="REVIEW_WRITE",
            why="Session mismatch",
            data_used={"change_id": change_id, "path": str(meta.get("path", "")), "bytes": int(meta.get("bytes", 0))},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Session mismatch"}
    if caller != str(meta.get("caller", "")):
        log_audit(
            what="REVIEW_WRITE",
            why="Caller mismatch",
            data_used={"change_id": change_id, "path": str(meta.get("path", "")), "bytes": int(meta.get("bytes", 0))},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Caller mismatch"}

    path = str(meta.get("path", ""))
    mode = str(meta.get("mode", "write")).lower()
    bytes_count = int(meta.get("bytes", 0)) if str(meta.get("bytes", "")).strip() else 0
    ok, resolved, reason = _normalize_sandbox_path(path)
    if not ok:
        log_audit(
            what="REVIEW_WRITE",
            why=reason,
            data_used={"change_id": change_id, "path": path, "bytes": bytes_count},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": reason}
    if os.path.exists(resolved) and os.path.isdir(resolved):
        reason = "Path is a directory"
        log_audit(
            what="REVIEW_WRITE",
            why=reason,
            data_used={"change_id": change_id, "path": path, "bytes": bytes_count},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": reason}
    if mode not in {"write", "append"}:
        reason = "Invalid mode"
        log_audit(
            what="REVIEW_WRITE",
            why=reason,
            data_used={"change_id": change_id, "path": path, "bytes": bytes_count},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": reason}
    content = _load_change_content(change_id)
    if content is None:
        log_audit(
            what="REVIEW_WRITE",
            why="Staged content missing",
            data_used={"change_id": change_id, "path": path, "bytes": bytes_count},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Staged content missing"}

    before_raw = ""
    if os.path.isfile(resolved):
        before_raw = _read_file_tail(resolved) if mode == "append" else _read_file_head(resolved)
    if mode == "append":
        after_raw = f"{before_raw}{content}"
    else:
        after_raw = content
    payload = _build_review_payload(change_id, meta, path, mode, bytes_count, before_raw, after_raw)
    log_audit(
        what="REVIEW_WRITE",
        why="Review staged change",
        data_used={"change_id": change_id, "path": path, "bytes": bytes_count},
        decision="ALLOW",
        confidence=1.0,
    )
    return {"ok": True, "output": str(payload), "output_json": payload}


def _extract_bundle_ids(context: dict, verb: str) -> List[str]:
    params = context.get("params") or {}
    if isinstance(params, dict):
        change_ids = params.get("change_ids")
        if isinstance(change_ids, list):
            return [str(item).strip() for item in change_ids if str(item).strip()]
    raw = str(context.get("input", "")).strip()
    lowered = raw.lower()
    if lowered.startswith(f"{verb} "):
        remainder = raw.split(" ", 1)[1].strip()
        return [item for item in remainder.split(" ") if item.strip()]
    return []


def review_bundle_action(intent: dict, context: dict) -> dict:
    change_ids = _extract_bundle_ids(context, "review-bundle")
    if not change_ids:
        log_audit(
            what="REVIEW_BUNDLE",
            why="Missing change_ids",
            data_used={"bundle_id": "", "change_ids": [], "expires_at": ""},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Missing change_ids"}
    _cleanup_expired_changes()
    _cleanup_expired_bundles()
    metas: List[Dict[str, object]] = []
    earliest_expiry: Optional[datetime] = None
    session_id = str((context.get("params") or {}).get("session_id", "")).strip()
    caller = str(intent.get("channel", ""))
    for change_id in change_ids:
        meta = _load_change_meta(change_id)
        if meta is not None and _is_change_expired(meta):
            log_audit(
                what="REVIEW_BUNDLE",
                why="Change expired",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Change expired"}
        if meta is None:
            log_audit(
                what="REVIEW_BUNDLE",
                why="Change not found",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Change not found"}
        meta_session = str(meta.get("session_id", "")).strip()
        if not meta_session:
            log_audit(
                what="REVIEW_BUNDLE",
                why="Missing session binding",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Missing session binding"}
        if not session_id or session_id != meta_session:
            log_audit(
                what="REVIEW_BUNDLE",
                why="Session mismatch",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Session mismatch"}
        if caller != str(meta.get("caller", "")):
            log_audit(
                what="REVIEW_BUNDLE",
                why="Caller mismatch",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Caller mismatch"}
        meta_expiry = str(meta.get("expires_at", "")).strip()
        try:
            expiry = datetime.fromisoformat(meta_expiry)
        except ValueError:
            log_audit(
                what="REVIEW_BUNDLE",
                why="Change expired",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Change expired"}
        if earliest_expiry is None or expiry < earliest_expiry:
            earliest_expiry = expiry
        data_path = _change_paths(change_id)[1]
        if not os.path.exists(data_path):
            log_audit(
                what="REVIEW_BUNDLE",
                why="Staged content missing",
                data_used={"bundle_id": "", "change_ids": change_ids, "expires_at": ""},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Staged content missing"}
        metas.append(meta)

    bundle_id = uuid.uuid4().hex
    expires_at = earliest_expiry.isoformat() if earliest_expiry else ""
    bundle_meta = {
        "bundle_id": bundle_id,
        "change_ids": change_ids,
        "expires_at": expires_at,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "caller": caller,
    }
    _write_bundle(bundle_id, bundle_meta)

    changes: List[Dict[str, object]] = []
    for change_id, meta in zip(change_ids, metas):
        path = str(meta.get("path", ""))
        mode = str(meta.get("mode", "write")).lower()
        bytes_count = int(meta.get("bytes", 0)) if str(meta.get("bytes", "")).strip() else 0
        ok, resolved, reason = _normalize_sandbox_path(path)
        if not ok:
            log_audit(
                what="REVIEW_BUNDLE",
                why=reason,
                data_used={"bundle_id": bundle_id, "change_ids": change_ids, "expires_at": expires_at},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": reason}
        if os.path.exists(resolved) and os.path.isdir(resolved):
            log_audit(
                what="REVIEW_BUNDLE",
                why="Path is a directory",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids, "expires_at": expires_at},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Path is a directory"}
        if mode not in {"write", "append"}:
            log_audit(
                what="REVIEW_BUNDLE",
                why="Invalid mode",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids, "expires_at": expires_at},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Invalid mode"}
        content = _load_change_content(change_id)
        if content is None:
            log_audit(
                what="REVIEW_BUNDLE",
                why="Staged content missing",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids, "expires_at": expires_at},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Staged content missing"}
        before_raw = ""
        if os.path.isfile(resolved):
            before_raw = _read_file_tail(resolved) if mode == "append" else _read_file_head(resolved)
        after_raw = f"{before_raw}{content}" if mode == "append" else content
        changes.append(_build_review_payload(change_id, meta, path, mode, bytes_count, before_raw, after_raw))

    payload = {"bundle_id": bundle_id, "changes": changes, "expires_at": expires_at}
    log_audit(
        what="REVIEW_BUNDLE",
        why="Review bundle",
        data_used={"bundle_id": bundle_id, "change_ids": change_ids, "expires_at": expires_at},
        decision="ALLOW",
        confidence=1.0,
    )
    return {"ok": True, "output": str(payload), "output_json": payload}


def commit_bundle_action(intent: dict, context: dict) -> dict:
    bundle_id = str((context.get("params") or {}).get("bundle_id", "")).strip()
    if not bundle_id:
        log_audit(
            what="COMMIT_BUNDLE",
            why="Missing bundle_id",
            data_used={"bundle_id": "", "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Missing bundle_id"}
    bundle = _load_bundle_meta(bundle_id)
    if bundle is None:
        log_audit(
            what="COMMIT_BUNDLE",
            why="Bundle not found",
            data_used={"bundle_id": bundle_id, "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Bundle not found"}
    if _is_change_expired(bundle):
        log_audit(
            what="COMMIT_BUNDLE",
            why="Bundle expired",
            data_used={"bundle_id": bundle_id, "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        _delete_bundle(bundle_id)
        return {"ok": False, "reason": "Bundle expired"}
    _cleanup_expired_bundles()
    change_ids = bundle.get("change_ids", [])
    if not isinstance(change_ids, list) or not change_ids:
        log_audit(
            what="COMMIT_BUNDLE",
            why="Bundle missing changes",
            data_used={"bundle_id": bundle_id, "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Bundle missing changes"}
    session_id = str((context.get("params") or {}).get("session_id", "")).strip()
    caller = str(intent.get("channel", ""))
    bundle_session = str(bundle.get("session_id", "")).strip()
    if not bundle_session:
        log_audit(
            what="COMMIT_BUNDLE",
            why="Missing session binding",
            data_used={"bundle_id": bundle_id, "change_ids": change_ids},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Missing session binding"}
    if not session_id or session_id != bundle_session:
        log_audit(
            what="COMMIT_BUNDLE",
            why="Session mismatch",
            data_used={"bundle_id": bundle_id, "change_ids": change_ids},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Session mismatch"}
    if caller != str(bundle.get("caller", "")):
        log_audit(
            what="COMMIT_BUNDLE",
            why="Caller mismatch",
            data_used={"bundle_id": bundle_id, "change_ids": change_ids},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Caller mismatch"}

    staged: List[Dict[str, object]] = []
    for change_id in change_ids:
        meta = _load_change_meta(str(change_id))
        if meta is not None and _is_change_expired(meta):
            log_audit(
                what="COMMIT_BUNDLE",
                why="Change expired",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Change expired"}
        if meta is None:
            log_audit(
                what="COMMIT_BUNDLE",
                why="Change not found",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Change not found"}
        if caller != str(meta.get("caller", "")):
            log_audit(
                what="COMMIT_BUNDLE",
                why="Caller mismatch",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Caller mismatch"}
        meta_session = str(meta.get("session_id", "")).strip()
        if not meta_session or meta_session != session_id:
            log_audit(
                what="COMMIT_BUNDLE",
                why="Session mismatch",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Session mismatch"}
        data_path = _change_paths(str(change_id))[1]
        if not os.path.exists(data_path):
            log_audit(
                what="COMMIT_BUNDLE",
                why="Staged content missing",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Staged content missing"}
        path = str(meta.get("path", ""))
        mode = str(meta.get("mode", "write")).lower()
        ok, resolved, reason = _normalize_sandbox_path(path)
        if not ok:
            log_audit(
                what="COMMIT_BUNDLE",
                why=reason,
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": reason}
        parent_dir = os.path.dirname(resolved)
        if not os.path.exists(parent_dir):
            log_audit(
                what="COMMIT_BUNDLE",
                why="Parent directory does not exist",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Parent directory does not exist"}
        if not os.path.isdir(parent_dir):
            log_audit(
                what="COMMIT_BUNDLE",
                why="Parent path is not a directory",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Parent path is not a directory"}
        if os.path.exists(resolved) and os.path.isdir(resolved):
            log_audit(
                what="COMMIT_BUNDLE",
                why="Path is a directory",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Path is a directory"}
        if mode not in {"write", "append"}:
            log_audit(
                what="COMMIT_BUNDLE",
                why="Invalid mode",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Invalid mode"}
        content = _load_change_content(str(change_id))
        if content is None:
            log_audit(
                what="COMMIT_BUNDLE",
                why="Staged content missing",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Staged content missing"}
        content_bytes = content.encode("utf-8", "strict")
        if len(content_bytes) > MAX_WRITE_BYTES:
            log_audit(
                what="COMMIT_BUNDLE",
                why="Content exceeds max bytes",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": "Content exceeds max bytes"}
        original_exists = os.path.exists(resolved)
        original_content = ""
        if original_exists and os.path.isfile(resolved):
            with open(resolved, "r", encoding="utf-8", errors="replace") as handle:
                original_content = handle.read()
        staged.append(
            {
                "change_id": str(change_id),
                "path": path,
                "resolved": resolved,
                "mode": mode,
                "content": content,
                "content_bytes": content_bytes,
                "original_exists": original_exists,
                "original_content": original_content,
            }
        )

    committed: List[Dict[str, object]] = []
    for entry in staged:
        resolved = str(entry["resolved"])
        mode = str(entry["mode"])
        content = str(entry["content"])
        try:
            if mode == "append":
                with open(resolved, "a", encoding="utf-8") as handle:
                    handle.write(content)
            else:
                parent_dir = os.path.dirname(resolved)
                fd, tmp_path = tempfile.mkstemp(prefix=".jarvos_tmp_", dir=parent_dir)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        handle.write(content)
                    os.replace(tmp_path, resolved)
                finally:
                    try:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)
                    except OSError:
                        pass
        except OSError as exc:
            for rollback_entry in committed:
                rollback_path = str(rollback_entry["resolved"])
                if rollback_entry["original_exists"]:
                    try:
                        parent_dir = os.path.dirname(rollback_path)
                        fd, tmp_path = tempfile.mkstemp(prefix=".jarvos_tmp_", dir=parent_dir)
                        try:
                            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                                handle.write(str(rollback_entry["original_content"]))
                            os.replace(tmp_path, rollback_path)
                        finally:
                            try:
                                if os.path.exists(tmp_path):
                                    os.remove(tmp_path)
                            except OSError:
                                pass
                    except OSError:
                        continue
                else:
                    try:
                        if os.path.exists(rollback_path):
                            os.remove(rollback_path)
                    except OSError:
                        continue
            log_audit(
                what="COMMIT_BUNDLE",
                why=f"Write failed: {exc}",
                data_used={"bundle_id": bundle_id, "change_ids": change_ids},
                decision="DENY",
                confidence=0.0,
            )
            return {"ok": False, "reason": f"Write failed: {exc}"}
        committed.append(entry)

    for entry in committed:
        _delete_change(str(entry["change_id"]))
        _audit_attempt(
            "COMMIT_WRITE",
            "ALLOW",
            "Committed change",
            str(entry["resolved"]),
            {"bytes": len(entry["content_bytes"])},
            extra={"mode": str(entry["mode"]), "change_id": str(entry["change_id"])},
        )
    _delete_bundle(bundle_id)
    log_audit(
        what="COMMIT_BUNDLE",
        why="Committed bundle",
        data_used={"bundle_id": bundle_id, "change_ids": change_ids},
        decision="ALLOW",
        confidence=1.0,
    )
    return {"ok": True, "output": f"Committed bundle {bundle_id}", "metadata": {"bundle_id": bundle_id}}


def rollback_bundle_action(intent: dict, context: dict) -> dict:
    bundle_id = str((context.get("params") or {}).get("bundle_id", "")).strip()
    if not bundle_id:
        log_audit(
            what="ROLLBACK_BUNDLE",
            why="Missing bundle_id",
            data_used={"bundle_id": "", "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Missing bundle_id"}
    bundle = _load_bundle_meta(bundle_id)
    if bundle is None:
        log_audit(
            what="ROLLBACK_BUNDLE",
            why="Bundle not found",
            data_used={"bundle_id": bundle_id, "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Bundle not found"}
    if _is_change_expired(bundle):
        log_audit(
            what="ROLLBACK_BUNDLE",
            why="Bundle expired",
            data_used={"bundle_id": bundle_id, "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        _delete_bundle(bundle_id)
        return {"ok": False, "reason": "Bundle expired"}
    _cleanup_expired_bundles()
    change_ids = bundle.get("change_ids", [])
    if not isinstance(change_ids, list) or not change_ids:
        log_audit(
            what="ROLLBACK_BUNDLE",
            why="Bundle missing changes",
            data_used={"bundle_id": bundle_id, "change_ids": []},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Bundle missing changes"}
    session_id = str((context.get("params") or {}).get("session_id", "")).strip()
    caller = str(intent.get("channel", ""))
    if not session_id or session_id != str(bundle.get("session_id", "")):
        log_audit(
            what="ROLLBACK_BUNDLE",
            why="Session mismatch",
            data_used={"bundle_id": bundle_id, "change_ids": change_ids},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Session mismatch"}
    if caller != str(bundle.get("caller", "")):
        log_audit(
            what="ROLLBACK_BUNDLE",
            why="Caller mismatch",
            data_used={"bundle_id": bundle_id, "change_ids": change_ids},
            decision="DENY",
            confidence=0.0,
        )
        return {"ok": False, "reason": "Caller mismatch"}
    for change_id in change_ids:
        _delete_change(str(change_id))
    _delete_bundle(bundle_id)
    log_audit(
        what="ROLLBACK_BUNDLE",
        why="Rolled back bundle",
        data_used={"bundle_id": bundle_id, "change_ids": change_ids},
        decision="ALLOW",
        confidence=1.0,
    )
    return {"ok": True, "output": f"Rolled back bundle {bundle_id}", "metadata": {"bundle_id": bundle_id}}


def register_filesystem_actions(registry: ActionRegistry) -> None:
    registry.register("LIST_DIR", list_dir_action, "List a sandbox directory (list <path>)")
    registry.register("READ_FILE", read_file_action, "Read a sandbox text file (read <path>)")
    registry.register(
        "WRITE_FILE",
        write_file_action,
        "Stage a sandbox write (write <path> <text> | append <path> <text>)",
    )
    registry.register(
        "COMMIT_WRITE",
        commit_write_action,
        "Commit a staged write (commit <change_id>)",
    )
    registry.register(
        "ROLLBACK_WRITE",
        rollback_write_action,
        "Rollback a staged write (rollback <change_id>)",
    )
    registry.register(
        "REVIEW_WRITE",
        review_write_action,
        "Review a staged write (review <change_id>)",
    )
    registry.register(
        "REVIEW_BUNDLE",
        review_bundle_action,
        "Review a bundle of staged writes (review-bundle <change_id> ...)",
    )
    registry.register(
        "COMMIT_BUNDLE",
        commit_bundle_action,
        "Commit a bundle of staged writes (commit-bundle <bundle_id>)",
    )
    registry.register(
        "ROLLBACK_BUNDLE",
        rollback_bundle_action,
        "Rollback a bundle of staged writes (rollback-bundle <bundle_id>)",
    )
    registry.register(
        "SEARCH_TEXT",
        search_text_action,
        "Search for text in sandbox files (search <path> <query>)",
    )
    registry.register("STAT_FILE", stat_file_action, "Show metadata for a sandbox path (stat <path>)")
