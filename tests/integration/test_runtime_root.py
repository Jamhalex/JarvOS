"""Exercise the installed runtime profile with explicitly provisioned synthetic state."""

import json
import os
import shutil
import sqlite3
from hashlib import sha256
from pathlib import Path

import pytest

from jarvos import paths
from jarvos.application.local_reads import item_binding
from jarvos.application.owner_privacy import owner_privacy_store
from jarvos.infrastructure.storage import lifecycle, records, session_vault
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.runtime_root import preflight_runtime
from jarvos.interfaces.api.dashboard import DashboardHandler
from tests.helpers.runtime import init_runtime_security
from tests.integration.test_microkernel_item_read import OPERATIONAL


KEY_FILES = ("keys/core_access.token", "keys/data_core.key",
             "keys/omnisystem_tls.crt", "keys/omnisystem_tls.key")


def provision(home, monkeypatch, *, enrolled=True):
    """Prepare only this test's disposable root using the existing fixture adapters."""
    root = home / ".local/state/jarvos"
    root.mkdir(parents=True, mode=0o700)
    uid = os.getuid()
    principal = f"uid:{uid}"
    with monkeypatch.context() as fixture:
        fixture.setenv("OMNISYSTEM_RUNTIME_DIR", str(root))
        init_runtime_security(str(root))
        # TLS parse is covered by the existing dashboard suite. Fingerprints
        # here use inert fixture bytes so no actual certification is needed.
        for name in KEY_FILES[2:]:
            (root / name).write_bytes(name.encode())
        store = LocalEnforcementStore(lifecycle.enforcement_directory(), enrolled_only=True,
                                      verify_presence=lambda *args: args == (principal, "owner", "native"))
        with store.transaction() as db:
            key = store._key(db)
        token = store.issue_owner_session(principal, enroll=True) if enrolled else None
        snapshot = {"current_state": "INIT", "_lifecycle_revision": 0}
        lifecycle.persist_snapshot({**snapshot, **OPERATIONAL} if enrolled else snapshot)
        with lifecycle.writer_lock():
            pass
        record = records.store_record({"event_type": "FIXTURE", "payload": {"text": "synthetic"}},
                                      access_token=load_core_access_token())
        receipt = (store.grant(token, "OPERATIONAL", expires=store.clock() + 60,
                               declared=True, **item_binding(record)) if enrolled else None)
        if enrolled:
            session_vault.store_session("fixture.test", {"cookies": []}, 10)
        marker = {
            "version": 1, "uid": uid, "root": str(root), "binding": sha256(key).hexdigest(),
            "keys": {name: sha256((root / name).read_bytes()).hexdigest() for name in KEY_FILES},
        }
        (root / "installation.json").write_text(json.dumps(marker))
    for item in root.rglob("*"):
        item.chmod(0o700 if item.is_dir() else 0o600)
    return root, token, record, receipt


def installed(monkeypatch, home):
    monkeypatch.setattr(paths, "checkout_root", lambda: None)
    monkeypatch.setattr(paths, "native_account", lambda: (os.getuid(), home))
    # The preflight imports this adapter directly for its metadata checks.
    monkeypatch.setattr("jarvos.infrastructure.storage.runtime_root.native_account", paths.native_account)
    monkeypatch.delenv("OMNISYSTEM_RUNTIME_DIR", raising=False)
    lstat = Path.lstat

    def native_ancestors(path):
        info = lstat(path)
        if path in (Path("/"), Path("/tmp")) and info.st_uid == 65534:
            # The sandbox can report unmapped host root for these ancestors.
            attributes = list(info)
            attributes[4] = 0
            return os.stat_result(attributes)
        return info

    monkeypatch.setattr(Path, "lstat", native_ancestors)


def snapshot_bytes(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def native_fixture(tmp_path, monkeypatch):
    home = tmp_path / "native"
    fixture = provision(home, monkeypatch)
    installed(monkeypatch, home)
    return fixture


def test_installed_root_is_independent_of_working_directory_home_and_legacy_paths(tmp_path, monkeypatch):
    home = tmp_path / "native"
    home.mkdir()
    installed(monkeypatch, home)
    monkeypatch.setenv("HOME", str(tmp_path / "spoofed-home"))
    first = tmp_path / "first"
    second = tmp_path / "second"
    legacy = [first / ".runtime", first / "omnisystem/.runtime", second / "omnisystem/packages/.runtime"]
    for path in legacy:
        path.mkdir(parents=True)
        (path / "sentinel").write_text("unrelated legacy fixture")
    before = snapshot_bytes(tmp_path)
    expected = str(home / ".local/state/jarvos")
    for cwd in (first, second):
        monkeypatch.chdir(cwd)
        assert lifecycle._runtime_dir() == records._runtime_dir() == session_vault._runtime_dir() == expected
        with pytest.raises(FileNotFoundError, match="missing"):
            preflight_runtime()
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(legacy[0]))
    with pytest.raises(PermissionError, match="conflicts"):
        paths.runtime_directory(".runtime")
    assert snapshot_bytes(tmp_path) == before
    assert not Path(expected).exists()


def test_explicit_checkout_root_stays_isolated_and_resolution_does_not_initialize(tmp_path, monkeypatch):
    override = tmp_path / "untouched"
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(override))
    assert paths.runtime_directory(".runtime") == str(override)
    preflight_runtime()
    assert not override.exists()
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", "../ambiguous")
    with pytest.raises(PermissionError, match="absolute"):
        paths.runtime_directory(".runtime")


def test_preflight_is_read_only_and_active_routes_use_the_same_root(native_fixture):
    root, token, record, receipt = native_fixture
    before = snapshot_bytes(root)
    preflight_runtime(dashboard=True)
    assert snapshot_bytes(root) == before
    assert owner_privacy_store().directory == root / "governance"
    assert lifecycle.enforcement_directory() == root / "governance"
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}", "X-JarvOS-Consent": receipt}
    with lifecycle.writer_lock():
        status, result = handler._dispatch_protected("GET", f"/data-core/items/{record}")
    assert status == 200 and result["item"]["record_id"] == record
    assert handler._dispatch_protected("GET", "/audit")[0] == 200
    with lifecycle.writer_lock():
        assert handler._dispatch_protected("POST", f"/consents/{receipt}/revoke")[0] == 200
        with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
            handler._dispatch_protected("GET", f"/data-core/items/{record}")
        assert handler._dispatch_protected("GET", "/mode")[0] == 200
        assert handler._dispatch_protected("GET", "/sessions")[0] == 200
    (root / "keys/data_core.key").unlink()
    before = snapshot_bytes(root)
    lifecycle_path = root / "jarvos_state_machine/state.json"
    lifecycle_path.unlink()
    with pytest.raises(FileNotFoundError, match="missing"):
        lifecycle.load_snapshot()
    assert handler._dispatch_protected("GET", "/audit")[0] == 200
    assert not lifecycle_path.exists()
    assert set(snapshot_bytes(root)) == set(before) - {lifecycle_path.relative_to(root)}


@pytest.mark.parametrize("fault", ["root_mode", "symlink", "hardlink", "marker_uid", "foreign_binding",
                                   "missing_db", "partial_schema", "missing_key", "substituted_key"])
def test_preflight_refuses_unsafe_or_incomplete_roots_without_repairs(native_fixture, tmp_path, fault):
    root, _, _, _ = native_fixture
    key = root / "keys/data_core.key"
    marker = root / "installation.json"
    database = root / "governance/enforcement.sqlite3"
    if fault == "root_mode":
        root.chmod(0o755)
    elif fault in {"symlink", "hardlink"}:
        other = tmp_path / "other"
        shutil.copyfile(key, other)
        other.chmod(0o600)
        key.unlink()
        if fault == "symlink":
            key.symlink_to(other)
        else:
            os.link(other, key)
    elif fault in {"marker_uid", "foreign_binding"}:
        data = json.loads(marker.read_text())
        data["uid" if fault == "marker_uid" else "binding"] = -1 if fault == "marker_uid" else "0" * 64
        marker.write_text(json.dumps(data))
    elif fault == "missing_db":
        database.unlink()
    elif fault == "partial_schema":
        with sqlite3.connect(database) as db:
            db.execute("DROP TABLE settings_claims")
    elif fault == "missing_key":
        key.unlink()
    else:
        key.write_bytes(b"substituted")
    before = snapshot_bytes(root)
    with pytest.raises((OSError, PermissionError)):
        preflight_runtime(dashboard=True)
    assert snapshot_bytes(root) == before


def test_fresh_preflight_never_enrolls_and_rejects_ownerless_non_genesis(tmp_path, monkeypatch):
    home = tmp_path / "native"
    root, _, _, _ = provision(home, monkeypatch, enrolled=False)
    installed(monkeypatch, home)
    before = snapshot_bytes(root)
    preflight_runtime(enrolling=True)
    assert snapshot_bytes(root) == before
    lifecycle.persist_snapshot(OPERATIONAL)
    with pytest.raises(PermissionError, match="genesis"):
        preflight_runtime(enrolling=True)


def test_independent_fixture_roots_cannot_share_evidence(tmp_path, monkeypatch):
    first_home, second_home = tmp_path / "first", tmp_path / "second"
    first, token, _, _ = provision(first_home, monkeypatch)
    second, other_token, _, _ = provision(second_home, monkeypatch)
    before = snapshot_bytes(first)
    installed(monkeypatch, second_home)
    store = owner_privacy_store()
    assert store.directory == second / "governance"
    store.verify_lifecycle_owner(other_token)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        store.verify_lifecycle_owner(token)
    assert snapshot_bytes(first) == before
