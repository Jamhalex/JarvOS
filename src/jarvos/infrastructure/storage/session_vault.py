from jarvos.paths import check_runtime_path, runtime_directory

import base64
import json
import os
import re
import stat
import tempfile
from hashlib import sha256
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from jarvos.infrastructure.storage.crypto import decrypt_bytes, encrypt_bytes, load_or_create_key, load_required_key


def _runtime_dir() -> str:
    return runtime_directory('omnisystem/.runtime')


def _sessions_dir() -> str:
    return str(check_runtime_path(os.path.join(_runtime_dir(), "sessions"), directory=True))


def _key_path() -> str:
    return str(check_runtime_path(os.path.join(_sessions_dir(), "session.key")))


def _index_path() -> str:
    return str(check_runtime_path(os.path.join(_sessions_dir(), "index.json")))


def _prefs_path() -> str:
    return str(check_runtime_path(os.path.join(_sessions_dir(), "preferences.json")))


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
    return str(check_runtime_path(os.path.join(_sessions_dir(), f"{safe}.json.enc")))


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


def _privacy_paths(domain):
    """Resolve only ordinary domain IDs in an installation-owned vault."""
    domain_pattern = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(domain) > 253 or not all(re.fullmatch(domain_pattern, label) for label in domain.split(".")):
        raise PermissionError("Invalid session domain")
    directory = Path(_sessions_dir())
    if not directory.exists():
        return None
    if os.name != "posix":
        raise PermissionError("Local vault ownership cannot be verified")
    for path, expected in ((directory.parent, stat.S_ISDIR), (directory, stat.S_ISDIR)):
        metadata = path.lstat()
        if not expected(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o022:
            raise PermissionError("Vault is not exclusively owner-controlled")
    index = directory / "index.json"
    blob = directory / f"{domain}.json.enc"
    key = directory / "session.key"
    for path in (index, blob, key):
        check_runtime_path(path)
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid()
                or metadata.st_mode & 0o022 or metadata.st_nlink != 1):
            raise PermissionError("Vault record ownership cannot be verified")
    return index, blob, key


def prepare_privacy_deletion(domain):
    """Validate a vault entry and return an immutable version plus a narrow remover."""
    paths = _privacy_paths(domain)
    if paths is None:
        return None, None, None
    index_path, blob, key = paths
    index = _load_index()
    entry = index.get("sessions", {}).get(domain)
    if entry is None:
        if blob.exists():
            raise PermissionError("Unindexed session data is ineligible")
        return None, None, None
    if (
        not isinstance(entry, dict) or entry.get("domain") != domain
        or entry.get("deletable", True) is not True
        or entry.get("retention_hold") or entry.get("legal_hold")
    ):
        raise PermissionError("Session data is ineligible")
    version = sha256(json.dumps(entry, sort_keys=True).encode("utf-8")).hexdigest()
    blob_bytes = blob.read_bytes() if blob.exists() else None
    content = sha256(blob_bytes).hexdigest() if blob_bytes is not None else None
    if blob_bytes is not None:
        if not key.is_file():
            raise PermissionError("Vault key is unavailable")
        # Membership in the current vault is proved before committing an intent.
        try:
            decrypted = decrypt_bytes(load_required_key(str(key)), base64.urlsafe_b64decode(blob_bytes.strip()))
            if not isinstance(json.loads(decrypted), dict):
                raise ValueError("Invalid session payload")
        except Exception as exc:
            raise PermissionError("Vault record cannot be authenticated") from exc

    def remove():
        current_paths = _privacy_paths(domain)
        if current_paths != paths or _load_index() != index:
            raise PermissionError("Vault index changed since authorization")
        current_blob = blob.read_bytes() if blob.exists() else None
        current_content = sha256(current_blob).hexdigest() if current_blob is not None else None
        if current_content != content:
            raise PermissionError("Vault item changed since authorization")
        index["sessions"].pop(domain)
        fd, temporary = tempfile.mkstemp(prefix=".privacy-index-", dir=index_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(index, stream, ensure_ascii=True, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            if blob.exists():
                blob.unlink()
            os.replace(temporary, index_path)
            directory = os.open(index_path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    return version, content, remove
