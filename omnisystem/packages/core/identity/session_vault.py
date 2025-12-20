import base64
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from omnisystem.packages.core.crypto.crypto import decrypt_bytes, encrypt_bytes, load_or_create_key


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _sessions_dir() -> str:
    return os.path.join(_runtime_dir(), "sessions")


def _key_path() -> str:
    return os.path.join(_sessions_dir(), "session.key")


def _index_path() -> str:
    return os.path.join(_sessions_dir(), "index.json")


def _prefs_path() -> str:
    return os.path.join(_sessions_dir(), "preferences.json")


def _load_index() -> Dict[str, Any]:
    path = _index_path()
    if not os.path.exists(path):
        return {"sessions": {}}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_index(data: Dict[str, Any]) -> None:
    os.makedirs(_sessions_dir(), exist_ok=True)
    with open(_index_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, indent=2)


def _summary_from_session(session: Dict[str, Any]) -> Dict[str, Any]:
    cookies = session.get("cookies") or []
    cookie_names = sorted({c.get("name") for c in cookies if c.get("name")})
    return {"cookie_count": len(cookies), "cookie_names": cookie_names}


def _session_path(domain: str) -> str:
    safe = domain.replace("/", "_")
    return os.path.join(_sessions_dir(), f"{safe}.json.enc")


def store_session(domain: str, session: Dict[str, Any], ttl_minutes: int) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes)
    os.makedirs(_sessions_dir(), exist_ok=True)
    key = load_or_create_key(_key_path())
    payload = json.dumps(session, ensure_ascii=True).encode("utf-8")
    encrypted = encrypt_bytes(key, payload)
    with open(_session_path(domain), "wb") as f:
        f.write(base64.urlsafe_b64encode(encrypted))

    index = _load_index()
    index.setdefault("sessions", {})
    index["sessions"][domain] = {
        "domain": domain,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "ttl_minutes": ttl_minutes,
        "last_used": now.isoformat(),
        "summary": _summary_from_session(session),
    }
    _write_index(index)
    return index["sessions"][domain]


def load_session(domain: str) -> Dict[str, Any]:
    index = _load_index()
    entry = index.get("sessions", {}).get(domain)
    if not entry:
        return {}
    expires_at = datetime.fromisoformat(entry["expires_at"])
    if datetime.now(timezone.utc) > expires_at:
        revoke_session(domain)
        return {}
    key = load_or_create_key(_key_path())
    path = _session_path(domain)
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        encrypted = base64.urlsafe_b64decode(f.read().strip())
    payload = decrypt_bytes(key, encrypted)
    entry["last_used"] = datetime.now(timezone.utc).isoformat()
    index["sessions"][domain] = entry
    _write_index(index)
    return json.loads(payload.decode("utf-8"))


def list_sessions() -> List[Dict[str, Any]]:
    index = _load_index()
    sessions = list(index.get("sessions", {}).values())
    return sorted(sessions, key=lambda s: s.get("domain", ""))


def get_session_metadata(domain: str) -> Dict[str, Any]:
    index = _load_index()
    return index.get("sessions", {}).get(domain, {})


def revoke_session(domain: str) -> None:
    index = _load_index()
    index.get("sessions", {}).pop(domain, None)
    _write_index(index)
    path = _session_path(domain)
    if os.path.exists(path):
        os.remove(path)


def get_preferences() -> Dict[str, Any]:
    path = _prefs_path()
    if not os.path.exists(path):
        return {"allow_reuse_minutes": 0}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def set_preferences(allow_reuse_minutes: int) -> Dict[str, Any]:
    prefs = {"allow_reuse_minutes": int(allow_reuse_minutes)}
    os.makedirs(_sessions_dir(), exist_ok=True)
    with open(_prefs_path(), "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=True, indent=2)
    return prefs
