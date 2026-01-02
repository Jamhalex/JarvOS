"""Sandboxed filesystem actions for JarvOS."""

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Tuple

from omnisystem.packages.core.kernel.audit import write_audit
from omnisystem.packages.jarvos.registry import ActionRegistry


MAX_READ_BYTES = 64 * 1024
MAX_READ_LINES = 200
MAX_LIST_ENTRIES = 200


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


def _audit_attempt(action: str, decision: str, reason: str, normalized_path: str, size: Dict[str, int]) -> None:
    payload = {
        "action": action,
        "decision": decision,
        "reason": reason,
        "normalized_path": normalized_path,
        "size": size,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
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


def register_filesystem_actions(registry: ActionRegistry) -> None:
    registry.register("LIST_DIR", list_dir_action)
    registry.register("READ_FILE", read_file_action)
