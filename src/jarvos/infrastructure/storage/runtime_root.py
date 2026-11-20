"""Read-only admission checks for an explicitly initialized native installation."""

import base64
from contextlib import closing
from hashlib import sha256
import json
import os
import re
import sqlite3

from jarvos.infrastructure.storage.enforcement import _SCHEMA
from jarvos.infrastructure.storage.key_custody import KeyIdentity, KeyPurpose
from jarvos.paths import check_runtime_path, installed_runtime, native_account, runtime_directory


IDENTITY_FILE = "installation.json"
_DB_TABLES = frozenset(re.findall(r"^CREATE TABLE IF NOT EXISTS (\w+) ", _SCHEMA, re.M))
_KEY_PATHS = {
    KeyPurpose.CORE_ACCESS: "keys/core_access.token",
    KeyPurpose.DATA_CORE: "keys/data_core.key",
    KeyPurpose.TLS_CERTIFICATE: "keys/omnisystem_tls.crt",
    KeyPurpose.TLS_PRIVATE_KEY: "keys/omnisystem_tls.key",
}
_KEY_FILES = tuple(_KEY_PATHS.values())


def _small_file(path, limit, check=check_runtime_path):
    with check(path, required=True).open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise PermissionError("Invalid runtime resource size")
    return data


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate runtime identity field")
    return result


def _marker(root, check=check_runtime_path):
    return json.loads(_small_file(root / IDENTITY_FILE, 8192, check), object_pairs_hook=_unique_object)


def _key_identity(marker, purpose):
    return KeyIdentity(marker["binding"], purpose, 1, marker["keys"][_KEY_PATHS[purpose]])


def read_runtime_key(path, purpose):
    """Read and verify the same bytes for an explicitly selected resource purpose."""
    if not installed_runtime():
        return None
    root = check_runtime_path(runtime_directory(".runtime"), directory=True, required=True)
    try:
        if check_runtime_path(path, required=True) != root / _KEY_PATHS[purpose]:
            raise PermissionError("Runtime key path has a different purpose")
        marker = _marker(root, check_runtime_path)
        uid, _ = native_account()
        if marker["version"] != 1 or marker["root"] != str(root) or marker["uid"] != uid:
            raise PermissionError("Runtime key belongs to a different installation")
        identity = _key_identity(marker, purpose)
    except (ValueError, TypeError, KeyError):
        raise PermissionError("Runtime key identity is unavailable") from None
    return identity.verify(_small_file(root / _KEY_PATHS[purpose], 65536))


def load_data_core_key(path):
    from jarvos.infrastructure.storage.crypto import load_required_key

    material = read_runtime_key(path, KeyPurpose.DATA_CORE)
    if material is None:
        return load_required_key(path)
    try:
        key = base64.b64decode(material.strip(), altchars=b"-_", validate=True)
    except ValueError:
        raise PermissionError("Invalid Data Core key") from None
    if len(key) != 32:
        raise PermissionError("Invalid Data Core key")
    return key


def _installation_key(root, uid, *, enrolling, check=check_runtime_path):
    database = check(root / "governance/enforcement.sqlite3", required=True)
    with database.open("rb") as stream:
        header = stream.read(20)
    if header[:16] != b"SQLite format 3\0" or header[18:20] != b"\x01\x01":
        raise PermissionError("Canonical runtime database format is unavailable")
    for suffix in ("-journal", "-wal", "-shm"):
        check(str(database) + suffix)
    if os.path.lexists(str(database) + "-wal") or os.path.lexists(str(database) + "-shm"):
        raise PermissionError("Canonical runtime database has unsupported WAL state")
    # These identity rows are stable during ordinary operations. Immutable mode
    # prevents this check from creating sidecars or performing database recovery.
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not _DB_TABLES <= tables:
            raise PermissionError("Canonical runtime database is incomplete")
        keys = db.execute("SELECT id, value FROM installation_key LIMIT 2").fetchall()
        owners = db.execute("SELECT id, principal FROM installation_owner LIMIT 2").fetchall()
        if enrolling and not owners and any(
            db.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone()
            for name in sorted(_DB_TABLES - {"installation_key", "installation_owner"})
        ):
            raise PermissionError("Ownerless runtime has existing canonical evidence")
    if (len(keys) != 1 or keys[0][0] != 1 or type(keys[0][1]) is not bytes or len(keys[0][1]) != 32
            or (owners and owners != [(1, f"uid:{uid}")])):
        raise PermissionError("Canonical runtime installation identity is invalid")
    return keys[0][1], bool(owners)


def preflight_runtime(*, dashboard=False, enrolling=False):
    """Validate native identity and required resources without modifying state."""
    if not installed_runtime():
        return
    uid, _ = native_account()
    root = check_runtime_path(runtime_directory(".runtime"), directory=True, required=True)
    validate_installation(root, uid, dashboard=dashboard, enrolling=enrolling, check=check_runtime_path)


def validate_installation(root, uid, *, dashboard=False, enrolling=False, check=check_runtime_path,
                          identity_root=None, candidate_marker=None):
    """Check the layout using the selected composition's path validator."""
    try:
        marker = _marker(root, check) if candidate_marker is None else candidate_marker
        fingerprints = marker["keys"]
        if (type(marker) is not dict or set(marker) != {"version", "uid", "root", "binding", "keys"}
                or type(marker["version"]) is not int or marker["version"] != 1
                or type(marker["uid"]) is not int or marker["uid"] != uid or marker["root"] != str(identity_root or root)
                or type(fingerprints) is not dict or set(fingerprints) != set(_KEY_FILES)
                or not all(type(value) is str and re.fullmatch("[0-9a-f]{64}", value)
                           for value in fingerprints.values())):
            raise PermissionError("Runtime installation marker is invalid")
        key, enrolled = _installation_key(root, uid, enrolling=enrolling, check=check)
        if marker["binding"] != sha256(key).hexdigest():
            raise PermissionError("Runtime installation marker does not match the canonical database")
        if dashboard or enrolling:
            data = {}
            for purpose, name in _KEY_PATHS.items():
                data[name] = _key_identity(marker, purpose).verify(_small_file(root / name, 65536, check))
            if (not data[_KEY_FILES[0]].decode("ascii").strip()
                    or len(base64.b64decode(data[_KEY_FILES[1]].strip(), altchars=b"-_", validate=True)) != 32):
                raise PermissionError("Runtime key resource is invalid")
        if enrolling and not enrolled:
            snapshot = json.loads(_small_file(root / "jarvos_state_machine/state.json", 65536, check))
            if (type(snapshot) is not dict or snapshot.get("current_state") != "INIT"
                    or type(snapshot.get("_lifecycle_revision")) is not int
                    or snapshot["_lifecycle_revision"] != 0
                    or any(snapshot.get(name) for name in (
                        "pending_effects", "event_dedup_index", "state_history",
                        "_transition_audit_intent", "_canonical_lifecycle_attempt",
                    ))):
                raise PermissionError("Ownerless runtime is not at genesis")
            check(root / "jarvos_state_machine/state.json.lock.sqlite3", required=True)
            for name in ("items", "index/by_type", "index/by_source"):
                check(root / "data_core" / name, directory=True, required=True)
    except (ValueError, TypeError, KeyError, sqlite3.Error):
        raise PermissionError("Runtime installation is incomplete or invalid") from None


def start_runtime(*, dashboard=False, enrolling=False):
    """Gate installed entry points and keep subsequent files owner-private."""
    if installed_runtime():
        preflight_runtime(dashboard=dashboard, enrolling=enrolling)
        os.umask(0o077)
