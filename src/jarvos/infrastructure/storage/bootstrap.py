"""Explicit disposable installation composition. No launcher imports this module."""

from contextlib import closing, contextmanager
import ctypes
from datetime import datetime, timedelta, timezone
from enum import StrEnum
import fcntl
from hashlib import file_digest, sha256
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import stat

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from jarvos.governance.kernel.state_machine import default_snapshot
from jarvos.infrastructure.auth.local_tls import LocalTlsTrust
from jarvos.infrastructure.storage.crypto import create_new_key
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.key_custody import KeyPurpose
from jarvos.infrastructure.storage.runtime_root import (
    IDENTITY_FILE, _KEY_FILES, _key_identity, _marker, validate_installation,
)


class InstallationState(StrEnum):
    UNINITIALIZED = "UNINITIALIZED"
    INITIALIZING = "INITIALIZING"
    INITIALIZED = "INITIALIZED"
    INCOMPLETE = "INCOMPLETE"
    CONFLICTED = "CONFLICTED"


_DIRECTORIES = (
    "governance", "jarvos_state_machine", "keys", "data_core", "data_core/items",
    "data_core/blobs", "data_core/index", "data_core/index/by_type", "data_core/index/by_source",
)
_SNAPSHOT = "jarvos_state_machine/state.json"
_LOCK = "jarvos_state_machine/state.json.lock.sqlite3"
_DATABASE = "governance/enforcement.sqlite3"
_SEAL = ".fixture-bootstrap-seal"
_RENAME_NOREPLACE = 1


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish(workspace_fd, stage, target):
    # A competing directory, including an empty one, must never be replaced.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(workspace_fd, os.fsencode(stage), workspace_fd, os.fsencode(target), _RENAME_NOREPLACE) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def _tls(root):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    _write_new(root / _KEY_FILES[2], cert.public_bytes(serialization.Encoding.PEM))
    _write_new(root / _KEY_FILES[3], key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ))


class FixtureBootstrap:
    """Private composition for one explicitly supplied disposable Linux workspace.

    The caller holds the recovery key outside the staged tree and must retain it
    to resume after interruption. No default path or credential source exists.
    """

    def __init__(self, workspace, recovery_key):
        self.workspace = Path(workspace)
        if (not self.workspace.is_absolute() or self.workspace.resolve() != self.workspace
                or not self.workspace.name.startswith("jarvos-bootstrap-fixture-")
                or type(recovery_key) is not bytes or len(recovery_key) != 32):
            raise PermissionError("An explicit disposable bootstrap workspace and recovery key are required")
        self.uid = os.getuid()
        self._check(self.workspace, directory=True, required=True)
        self._key = recovery_key
        self.root = self.workspace / "jarvos"
        self._stage = self.workspace / ".initializing"

    def _check(self, path, *, directory=False, required=False):
        path = Path(path)
        if not path.is_relative_to(self.workspace) or ".." in path.parts:
            raise PermissionError("Path is outside the fixture workspace")
        for current in (*reversed(path.parents), path):
            if not current.is_relative_to(self.workspace):
                continue
            try:
                info = current.lstat()
            except FileNotFoundError:
                if required:
                    raise
                break
            kind = stat.S_ISDIR if current != path or directory else stat.S_ISREG
            if (not kind(info.st_mode) or info.st_uid != self.uid or info.st_mode & 0o077
                    or (current == path and not directory and info.st_nlink != 1)):
                raise PermissionError("Unsafe fixture bootstrap path")
        return path

    @contextmanager
    def _workspace_lock(self):
        fd = os.open(self.workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if info.st_uid != self.uid or info.st_mode & 0o077:
                raise PermissionError("Unsafe fixture workspace")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield fd
        finally:
            os.close(fd)

    def _validate(self, root, *, genesis, marker=None):
        validate_installation(
            root, self.uid, dashboard=True, enrolling=genesis, check=self._check,
            identity_root=self.root, candidate_marker=marker,
        )
        if genesis:
            for name in _DIRECTORIES:
                self._check(root / name, directory=True, required=True)
            expected = dict(default_snapshot(), _lifecycle_revision=0)
            if json.loads((root / _SNAPSHOT).read_bytes()) != expected:
                raise PermissionError("Fixture snapshot differs from canonical genesis")
            db_path = root / _DATABASE
            with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                if db.execute("SELECT 1 FROM installation_owner LIMIT 1").fetchone():
                    raise PermissionError("Fixture already contains an enrolled owner")
            lock = root / _LOCK
            with closing(sqlite3.connect(lock.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise PermissionError("Fixture writer lock is invalid")
            identity = _marker(root, self._check) if marker is None else marker
            trust = LocalTlsTrust("localhost", _key_identity(identity, KeyPurpose.TLS_CERTIFICATE))
            trust.verify_pair(
                (root / _KEY_FILES[2]).read_bytes(), (root / _KEY_FILES[3]).read_bytes(),
                _key_identity(identity, KeyPurpose.TLS_PRIVATE_KEY), installation=identity["binding"],
            )
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(root / _KEY_FILES[2], root / _KEY_FILES[3])

    def _seal(self):
        root = self._check(self._stage, directory=True, required=True)
        files = (*_KEY_FILES, _SNAPSHOT, _LOCK, _DATABASE, IDENTITY_FILE)
        expected = {*_DIRECTORIES, *files}
        actual = {item.relative_to(root).as_posix() for item in root.rglob("*")}
        if actual - {_SEAL} != expected:
            raise PermissionError("Unexpected bootstrap staging contents")
        for name in _DIRECTORIES:
            self._check(root / name, directory=True, required=True)
        digests = {}
        for name in files:
            with self._check(root / name, required=True).open("rb") as stream:
                digests[name] = file_digest(stream, "sha256").hexdigest()
        return hmac.digest(self._key, _json([1, self.uid, str(self.root), digests]), "sha256").hex().encode()

    def _verify_seal(self):
        expected = self._seal()
        with self._check(self._stage / _SEAL, required=True).open("rb") as stream:
            if not hmac.compare_digest(expected, stream.read(65)):
                raise PermissionError("Unrecognized initialization disposition")
        self._validate(self._stage, genesis=True)

    def _state(self):
        if os.path.lexists(self.root):
            if os.path.lexists(self._stage):
                return InstallationState.CONFLICTED
            try:
                self._validate(self.root, genesis=False)
            except FileNotFoundError:
                return InstallationState.INCOMPLETE
            except (OSError, ValueError, sqlite3.Error):
                return InstallationState.CONFLICTED
            return InstallationState.INITIALIZED
        if not os.path.lexists(self._stage):
            return InstallationState.UNINITIALIZED
        try:
            self._check(self._stage, directory=True, required=True)
            if not os.path.lexists(self._stage / _SEAL):
                return InstallationState.INCOMPLETE
            self._verify_seal()
        except FileNotFoundError:
            return InstallationState.INCOMPLETE
        except (OSError, ValueError, sqlite3.Error):
            return InstallationState.CONFLICTED
        return InstallationState.INCOMPLETE

    def state(self):
        try:
            with self._workspace_lock():
                return self._state()
        except BlockingIOError:
            return InstallationState.INITIALIZING

    def _prepare(self, checkpoint):
        stage = self._stage
        stage.mkdir(mode=0o700)
        _sync(self.workspace)
        checkpoint("stage-created")
        for name in _DIRECTORIES:
            (stage / name).mkdir(mode=0o700)
        store = LocalEnforcementStore(stage / "governance")
        with store.transaction() as db:
            binding = store._key(db)
        _write_new(stage / _SNAPSHOT, _json(dict(default_snapshot(), _lifecycle_revision=0)))
        _write_new(stage / _LOCK, b"")
        with closing(sqlite3.connect(stage / _LOCK)) as db:
            db.execute("VACUUM")
        _write_new(stage / _KEY_FILES[0], secrets.token_urlsafe(32).encode())
        _write_new(stage / _KEY_FILES[1], b"")
        create_new_key(str(stage / _KEY_FILES[1]))
        _tls(stage)
        marker = {
            "version": 1, "uid": self.uid, "root": str(self.root), "binding": sha256(binding).hexdigest(),
            "keys": {name: sha256((stage / name).read_bytes()).hexdigest() for name in _KEY_FILES},
        }
        # Verify prerequisites against the exact candidate marker before writing it.
        self._validate(stage, genesis=True, marker=marker)
        checkpoint("resources-verified")
        _write_new(stage / IDENTITY_FILE, _json(marker))
        self._validate(stage, genesis=True)
        seal = self._seal()
        for path in stage.rglob("*"):
            if path.is_file():
                with path.open("rb") as stream:
                    os.fsync(stream.fileno())
        for name in reversed(_DIRECTORIES):
            _sync(stage / name)
        checkpoint("marker-written")
        _write_new(stage / _SEAL, seal)
        _sync(stage)
        checkpoint("sealed")

    def initialize(self, *, resume=False, checkpoint=lambda boundary: None):
        with self._workspace_lock() as fd:
            if os.path.lexists(self.root):
                raise FileExistsError("Fixture installation already exists")
            if resume:
                self._verify_seal()
            else:
                if os.path.lexists(self._stage):
                    raise FileExistsError("Fixture initialization already has a disposition")
                self._prepare(checkpoint)
            _publish(fd, self._stage.name, self.root.name)
            os.fsync(fd)
            checkpoint("published")
            return self.root
