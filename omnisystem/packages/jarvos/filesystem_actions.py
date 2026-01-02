"""Sandboxed filesystem actions for JarvOS."""

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

from omnisystem.packages.core.kernel.audit import write_audit
from omnisystem.packages.jarvos.registry import ActionRegistry


MAX_READ_BYTES = 64 * 1024
MAX_READ_LINES = 200
MAX_LIST_ENTRIES = 200
MAX_WRITE_BYTES = 4 * 1024
MAX_SEARCH_FILES = 50
MAX_SEARCH_MATCHES = 100
MAX_SEARCH_DIRS = 200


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

    open_mode = "a" if mode == "append" else "w"
    try:
        with open(resolved, open_mode, encoding="utf-8") as handle:
            handle.write(content)
    except OSError as exc:
        reason = f"Write failed: {exc}"
        _audit_attempt("WRITE_FILE", "DENY", reason, resolved, {"bytes": 0}, extra={"mode": mode, "truncated": False})
        return {"ok": False, "reason": reason}

    _audit_attempt(
        "WRITE_FILE",
        "ALLOW",
        "Wrote file",
        resolved,
        {"bytes": len(content_bytes)},
        extra={"mode": mode, "truncated": False},
    )
    return {
        "ok": True,
        "output": f"Wrote {len(content_bytes)} bytes to {_format_sandbox_path(resolved)}",
        "metadata": {"bytes_written": len(content_bytes), "mode": mode, "truncated": False},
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


def register_filesystem_actions(registry: ActionRegistry) -> None:
    registry.register("LIST_DIR", list_dir_action, "List a sandbox directory (list <path>)")
    registry.register("READ_FILE", read_file_action, "Read a sandbox text file (read <path>)")
    registry.register(
        "WRITE_FILE",
        write_file_action,
        "Write or append text to a sandbox file (write <path> <text> | append <path> <text>)",
    )
    registry.register(
        "SEARCH_TEXT",
        search_text_action,
        "Search for text in sandbox files (search <path> <query>)",
    )
    registry.register("STAT_FILE", stat_file_action, "Show metadata for a sandbox path (stat <path>)")
