import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from omnisystem.packages.core.kernel.names import PRODUCT, canonical_component, component_from_payload

def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )

def _consent_path() -> str:
    return os.path.join(_runtime_dir(), "consent.jsonl")


def _ensure_runtime() -> str:
    runtime_dir = _runtime_dir()
    os.makedirs(runtime_dir, exist_ok=True)
    return runtime_dir


def create_consent(purpose: str, scope: str, retention: str, source: str) -> str:
    consent_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    entry = {
        "consent_id": consent_id,
        "purpose": purpose,
        "scope": scope,
        "retention": retention,
        "source": source,
        "status": "active",
        "created_at": now,
    }
    runtime_dir = _ensure_runtime()
    path = _consent_path()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    return consent_id


def revoke_consent(consent_id: str) -> bool:
    _ensure_runtime()
    path = _consent_path()
    if not os.path.exists(path):
        return False
    entry = {
        "consent_id": consent_id,
        "status": "revoked",
        "revoked_at": datetime.now(timezone.utc).isoformat(),
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    return True


def get_consent(consent_id: str) -> Dict[str, Any]:
    _ensure_runtime()
    path = _consent_path()
    if not os.path.exists(path):
        return {}
    latest: Dict[str, Any] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if data.get("consent_id") == consent_id:
                latest = data
    return latest


def is_consent_valid(consent_id: str) -> bool:
    consent = get_consent(consent_id)
    return bool(consent) and consent.get("status") != "revoked"


def is_consent_revoked(consent_id: str) -> bool:
    consent = get_consent(consent_id)
    return bool(consent) and consent.get("status") == "revoked"


def log_audit(
    what: str,
    why: str,
    data_used: Any,
    decision: str,
    confidence: float,
    user_visible: bool = True,
    deletable: bool = True,
    metadata: Optional[Dict[str, Any]] = None,
    entry_id: Optional[str] = None,
) -> str:
    entry_id = entry_id or uuid.uuid4().hex
    entry: Dict[str, Any] = {
        "entry_id": entry_id,
        "what": what,
        "why": why,
        "data_used": data_used,
        "decision": decision,
        "confidence": confidence,
        "user_visible": user_visible,
        "deletable": deletable,
    }
    component = ""
    if metadata is not None:
        component = component_from_payload(metadata)
    if not component:
        component = component_from_payload(data_used)
    if not component:
        component = canonical_component(what)
    entry["system"] = PRODUCT
    if component:
        entry["component"] = component
    if metadata is not None:
        entry["metadata"] = metadata
    runtime_dir = _ensure_runtime()
    path = os.path.join(runtime_dir, "audit.jsonl")
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    return entry_id
