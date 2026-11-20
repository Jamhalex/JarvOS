from jarvos.paths import runtime_directory

import os
import secrets
from typing import Any, Dict, Optional

from jarvos.infrastructure.storage.audit_journal import log_audit
from jarvos.infrastructure.storage.key_custody import KeyPurpose
from jarvos.infrastructure.storage.runtime_root import read_runtime_key

ALLOWED_CALLERS = {
    "core",
    "core_api",
    "core_airlock",
    "core_dsar",
    "agent_smith",
    "jarvos",
    "jarvos_cli",
    "jarvos_twin",
    "test",
}


def _runtime_dir() -> str:
    return runtime_directory('omnisystem/.runtime')


def _token_path() -> str:
    return os.path.join(_runtime_dir(), "keys", "core_access.token")


def load_core_access_token() -> str:
    path = _token_path()
    if not os.path.exists(path):
        raise RuntimeError("Core access token missing (runtime/keys/core_access.token)")
    material = read_runtime_key(path, KeyPurpose.CORE_ACCESS)
    if material is not None:
        return material.decode("ascii").strip()
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def require_access(
    token: str,
    operation: str,
    resource: str,
    caller: str,
    data_used: Optional[Dict[str, Any]] = None,
) -> None:
    if caller not in ALLOWED_CALLERS:
        audit_id = log_audit(
            what=f"DATA_ACCESS:{operation}:{resource}",
            why="Denied: unknown caller",
            data_used={"caller": caller, "resource": resource},
            decision="REFUSE",
            confidence=1.0,
        )
        raise PermissionError(f"Access denied (audit_id={audit_id})")
    expected = load_core_access_token()
    if token != expected:
        audit_id = log_audit(
            what=f"DATA_ACCESS:{operation}:{resource}",
            why="Denied: invalid access token",
            data_used={"caller": caller, "resource": resource},
            decision="REFUSE",
            confidence=1.0,
        )
        raise PermissionError(f"Access denied (audit_id={audit_id})")
    log_audit(
        what=f"DATA_ACCESS:{operation}:{resource}",
        why="Access granted",
        data_used={"caller": caller, "resource": resource, **(data_used or {})},
        decision="ALLOW",
        confidence=1.0,
    )


def init_core_access_token(path: str = "") -> str:
    target = path or _token_path()
    if os.path.exists(target):
        with open(target, "r", encoding="utf-8") as f:
            return f.read().strip()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    token = secrets.token_hex(32)
    with open(target, "w", encoding="utf-8") as f:
        f.write(token)
    return token
