"""Read-only capture of explicitly declared, quiescent historical sources."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import tempfile


FORMAT_VERSION = 1
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_CAPTURE_BYTES = 32 * 1024 * 1024
MAX_SOURCES = 256
PROFILES = frozenset({
    "consent_map", "consent_jsonl", "confirmation_map", "airlock_jsonl", "audit_jsonl", "audit_text",
    "snapshot", "encrypted_item", "encrypted_index", "enforcement_backup", "metadata_jsonl",
})
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", re.ASCII)


class MigrationError(ValueError):
    """A safe error whose message contains no source content or paths."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(data):
    return sha256(data).hexdigest()


@dataclass(frozen=True)
class Source:
    root: Path
    relative: str
    stream: str
    profile: str
    generation: int = 0
    backup: bool = False


def private_directory(path):
    path = Path(path).absolute()
    path.mkdir(mode=0o700, parents=False, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or path.resolve() != path):
        raise MigrationError("Historical workspace must be private and unlinked")
    return path


@contextmanager
def source_fd(source):
    relative = Path(source.relative)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise MigrationError("Invalid relative source path")
    root = Path(source.root).absolute()
    if root.resolve() != root:
        raise MigrationError("Source root crosses a link")
    with ExitStack() as stack:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        directory = os.open(root, flags)
        stack.callback(os.close, directory)
        for part in relative.parts[:-1]:
            directory = os.open(part, flags, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        stack.callback(os.close, fd)
        yield fd


def fingerprint(fd):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
        raise MigrationError("Source type or size outside capture limits")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read_source(source):
    try:
        with source_fd(source) as fd:
            initial = fingerprint(fd)
            with os.fdopen(os.dup(fd), "rb") as stream:
                data = stream.read(MAX_FILE_BYTES + 1)
            if fingerprint(fd) != initial or len(data) != initial[2]:
                raise MigrationError("Source changed during capture")
        return data, initial
    except OSError as exc:
        raise MigrationError("Declared source unavailable or linked") from exc


def _check_backup_sidecars(source):
    if source.profile == "enforcement_backup":
        file = Path(source.root) / source.relative
        if any(Path(str(file) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
            raise MigrationError("SQLite source requires a consistent detached backup")


def capture_sources(workspace, installation, sources, *, quiescent):
    """Capture approved inputs; the caller must hold the installation freeze."""
    if quiescent is not True or not _LABEL.fullmatch(installation):
        raise MigrationError("Explicit quiescent capture and installation identity required")
    sources = tuple(sources)
    if not 1 <= len(sources) <= MAX_SOURCES:
        raise MigrationError("Source count outside capture limits")
    destination = Path(workspace).absolute().resolve()
    for source in sources:
        root = Path(source.root).absolute().resolve()
        if destination == root or root in destination.parents or destination in root.parents:
            raise MigrationError("Historical workspace and source roots must be disjoint")
        if (
            source.profile not in PROFILES or not _LABEL.fullmatch(source.stream)
            or type(source.generation) is not int or source.generation < 0
            or type(source.backup) is not bool
        ):
            raise MigrationError("Invalid source declaration")

    workspace = private_directory(workspace)
    entries, data_by_digest, source_checks = [], {}, []
    total = 0
    for source in sources:
        _check_backup_sidecars(source)
        data, observed = _read_source(source)
        total += len(data)
        if total > MAX_CAPTURE_BYTES:
            raise MigrationError("Capture exceeds total byte limit")
        blob = digest(data)
        entries.append({
            "stream": source.stream, "profile": source.profile, "generation": source.generation,
            "backup": source.backup, "relative": source.relative,
            "source_root": str(Path(source.root).absolute()),
            "size": len(data), "sha256": blob,
        })
        data_by_digest[blob] = data
        source_checks.append((source, observed))
    for source, observed in source_checks:
        _check_backup_sidecars(source)
        try:
            with source_fd(source) as fd:
                if fingerprint(fd) != observed:
                    raise MigrationError("Source changed during capture")
        except OSError as exc:
            raise MigrationError("Source changed during capture") from exc

    entries = sorted(entries, key=canonical)
    if len({canonical(entry) for entry in entries}) != len(entries):
        raise MigrationError("Duplicate source declaration")
    manifest = {"version": FORMAT_VERSION, "installation": installation, "sources": entries}
    encoded = canonical(manifest).encode("ascii")
    path = workspace / ("capture-" + digest(encoded))
    if not path.exists():
        with tempfile.TemporaryDirectory(prefix=".capture-", dir=workspace) as temporary:
            staging = Path(temporary) / "bundle"
            staging.mkdir(mode=0o700)
            for key, data in data_by_digest.items():
                _write(staging / key, data)
            _write(staging / "manifest.json", encoded)
            _sync_directory(staging)
            try:
                staging.rename(path)
            except FileExistsError:
                pass
            _sync_directory(workspace)
    load_capture(path)
    return path


def _write(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400), "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _captured_bytes(path, name):
    with source_fd(Source(path, name, "capture", "metadata_jsonl")) as fd:
        info = os.fstat(fd)
        initial = fingerprint(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
            raise MigrationError("Restricted capture file is not private")
        with os.fdopen(os.dup(fd), "rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
        if fingerprint(fd) != initial or len(data) != initial[2]:
            raise MigrationError("Capture changed during verification")
        return data


def load_capture(path):
    """Validate the complete immutable bundle before planning or resuming."""
    path = Path(path).absolute()
    if not path.is_dir():
        raise MigrationError("Capture bundle missing")
    private_directory(path)
    encoded = _captured_bytes(path, "manifest.json")
    if path.name != "capture-" + digest(encoded):
        raise MigrationError("Capture manifest checksum mismatch")
    try:
        manifest = json.loads(encoded)
        sources = manifest["sources"]
        if manifest["version"] != FORMAT_VERSION or not 1 <= len(sources) <= MAX_SOURCES:
            raise MigrationError("Unsupported capture manifest")
        blobs, total = {}, 0
        for source in sources:
            checksum = source["sha256"]
            if not re.fullmatch("[0-9a-f]{64}", checksum) or source["profile"] not in PROFILES:
                raise MigrationError("Invalid capture entry")
            if checksum not in blobs:
                blobs[checksum] = _captured_bytes(path, checksum)
            data = blobs[checksum]
            total += len(data)
            if total > MAX_CAPTURE_BYTES or len(data) != source["size"] or digest(data) != checksum:
                raise MigrationError("Capture data checksum mismatch or capture too large")
    except (KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise MigrationError("Invalid capture manifest") from exc
    return manifest, blobs
