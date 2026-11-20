"""Local persistence for lifecycle snapshots and the status audit view."""

import copy
import json
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from jarvos.paths import check_runtime_path, installed_runtime, runtime_directory


def _runtime_dir() -> str:
    return runtime_directory('omnisystem/.runtime')


def enforcement_directory() -> Path:
    return Path(_runtime_dir()) / "governance"


def _state_path() -> str:
    return str(check_runtime_path(
        os.path.join(_runtime_dir(), "jarvos_state_machine", "state.json"), required=True,
    ))


def _audit_path() -> str:
    return str(check_runtime_path(os.path.join(_runtime_dir(), "audit.jsonl")))


def load_snapshot() -> dict:
    path = _state_path()
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        snapshot = json.load(f)
    if installed_runtime() and (
        type(snapshot) is not dict or "current_state" not in snapshot or "_lifecycle_revision" not in snapshot
    ):
        raise PermissionError("Runtime lifecycle snapshot is incomplete")
    return snapshot


def persist_snapshot(snapshot: dict) -> None:
    path = _state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = copy.deepcopy(snapshot)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    fd, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".state-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=True, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
        if os.name == "posix":
            directory = os.open(os.path.dirname(path), os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_audit_tail(limit: int) -> List[dict]:
    if limit <= 0:
        return []
    path = _audit_path()
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries[-limit:]


_INTENT = "_transition_audit_intent"
_CANONICAL_INTENT = "_canonical_lifecycle_attempt"
_REVISION = "_lifecycle_revision"


def snapshot_revision(snapshot, *, allow_pending=False):
    if _INTENT in snapshot and not allow_pending:
        raise PermissionError("Lifecycle audit reconciliation required")
    revision = snapshot.get(_REVISION, 0)
    if type(revision) is not int or revision < 0:
        raise PermissionError("Invalid lifecycle revision")
    return revision


def read_revision():
    return snapshot_revision(load_snapshot())


@contextmanager
def writer_lock(*, timeout=10):
    # The lock is independent of snapshot availability for audit reconciliation.
    path = os.path.join(_runtime_dir(), "jarvos_state_machine", "state.json.lock.sqlite3")
    if installed_runtime():
        lock = check_runtime_path(path, required=True)
        for suffix in ("-journal", "-wal", "-shm"):
            check_runtime_path(path + suffix)
        connection = sqlite3.connect(lock.as_uri() + "?mode=rw", uri=True, timeout=timeout, isolation_level=None)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        connection = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    try:
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            raise OSError("Lifecycle writer unavailable") from exc
        yield
    finally:
        connection.close()


class LocalLifecycleStore:
    """Serialize writers and recover the pending audit projection before mutation."""

    def __init__(self, record_transition, *, canonical=None):
        self.record_transition = record_transition
        self.canonical = canonical

    def load_legacy_snapshot(self):
        return self._legacy_snapshot(load_snapshot())

    @staticmethod
    def _legacy_snapshot(snapshot):
        return {key: value for key, value in snapshot.items() if key not in (_INTENT, _CANONICAL_INTENT, _REVISION)}

    def persist_processing(self, snapshot):
        current = load_snapshot()
        if _REVISION in current:
            snapshot = {**snapshot, _REVISION: current[_REVISION]}
        persist_snapshot(snapshot)

    def read(self):
        snapshot = load_snapshot()
        if _INTENT in snapshot:
            raise PermissionError("Lifecycle audit reconciliation required")
        return self._legacy_snapshot(snapshot)

    @contextmanager
    def transaction(self):
        with writer_lock():
            snapshot = load_snapshot()
            snapshot_revision(snapshot, allow_pending=True)
            if _INTENT in snapshot:
                self._project(snapshot)
            if self.canonical is not None:
                self.canonical.recover_interrupted_transitions()
            yield

    def commit(self, snapshot, record, *, attempt=None):
        current = load_snapshot()
        updated = {
            **snapshot,
            _REVISION: snapshot_revision(current) + 1,
            _INTENT: record,
        }
        if self.canonical is not None:
            if not attempt:
                raise PermissionError("Lifecycle authorization missing")
            updated[_CANONICAL_INTENT] = attempt
        persist_snapshot(updated)
        self._project(updated)

    def _project(self, snapshot):
        _project_canonical(snapshot, self.canonical)
        self.record_transition(snapshot[_INTENT])
        persist_snapshot({key: value for key, value in snapshot.items() if key not in (_INTENT, _CANONICAL_INTENT)})


def _project_canonical(snapshot, canonical):
    if _CANONICAL_INTENT in snapshot:
        if canonical is None or _INTENT not in snapshot:
            raise PermissionError("Canonical lifecycle projection unavailable")
        canonical.commit_transition(
            snapshot[_CANONICAL_INTENT], snapshot["current_state"], snapshot[_REVISION],
        )


def reconcile_canonical_audit(canonical):
    """Close pending journal dispositions without executing effects or rewriting the snapshot."""
    with writer_lock(timeout=0):
        snapshot = load_snapshot()
        snapshot_revision(snapshot, allow_pending=True)
        _project_canonical(snapshot, canonical)
        canonical.recover_interrupted_transitions()
