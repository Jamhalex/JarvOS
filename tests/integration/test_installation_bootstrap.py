import json
from pathlib import Path
import runpy
import shutil
import sqlite3
from tempfile import TemporaryDirectory

import pytest

from jarvos.infrastructure.storage.bootstrap import FixtureBootstrap, InstallationState
from jarvos.infrastructure.storage import runtime_root


@pytest.fixture
def bootstrap(tmp_path):
    with TemporaryDirectory(prefix="jarvos-bootstrap-fixture-", dir=tmp_path) as workspace:
        yield FixtureBootstrap(workspace, b"x" * 32)


def test_fresh_bootstrap_has_no_authority_and_passes_runtime_preflight(bootstrap, monkeypatch):
    assert bootstrap.state() == InstallationState.UNINITIALIZED
    root = bootstrap.root
    monkeypatch.setattr(runtime_root, "installed_runtime", lambda: True)
    monkeypatch.setattr(runtime_root, "runtime_directory", lambda _: str(root))
    monkeypatch.setattr(runtime_root, "native_account", lambda: (bootstrap.uid, root.parent))
    monkeypatch.setattr(runtime_root, "check_runtime_path", bootstrap._check)
    with pytest.raises(FileNotFoundError):
        runtime_root.preflight_runtime()
    assert not root.exists()
    assert bootstrap.initialize() == root
    assert bootstrap.state() == InstallationState.INITIALIZED
    runtime_root.preflight_runtime(dashboard=True, enrolling=True)
    assert json.loads((root / "jarvos_state_machine/state.json").read_bytes())["context"] == {
        "authority_confirmed": False, "limits_defined": False, "minimal_core_active": False,
        "operational_active": False, "paused": False, "relation_mode": None, "revoked": False,
    }
    with pytest.raises(FileExistsError):
        bootstrap.initialize()
    with pytest.raises(FileExistsError):
        bootstrap.initialize(resume=True)


@pytest.mark.parametrize("boundary", ["stage-created", "resources-verified", "marker-written", "sealed", "published"])
def test_interruptions_at_bootstrap_boundaries(bootstrap, boundary):
    def interrupt(phase):
        if phase == boundary:
            raise InterruptedError(phase)

    with pytest.raises(InterruptedError, match=boundary):
        bootstrap.initialize(checkpoint=interrupt)
    restarted = FixtureBootstrap(bootstrap.workspace, b"x" * 32)
    if boundary == "published":
        assert restarted.state() == InstallationState.INITIALIZED
        with pytest.raises(FileExistsError):
            restarted.initialize(resume=True)
        return
    assert not restarted.root.exists()
    assert restarted.state() == InstallationState.INCOMPLETE
    with pytest.raises(FileExistsError):
        restarted.initialize()
    if boundary == "sealed":
        assert restarted.initialize(resume=True) == restarted.root
    else:
        before = sorted(p.relative_to(restarted.workspace) for p in restarted.workspace.rglob("*"))
        with pytest.raises(OSError):
            restarted.initialize(resume=True)
        assert before == sorted(p.relative_to(restarted.workspace) for p in restarted.workspace.rglob("*"))


def test_concurrent_and_noncooperating_creation_refuse(bootstrap):
    other = FixtureBootstrap(bootstrap.workspace, b"x" * 32)

    def compete(phase):
        if phase == "sealed":
            assert other.state() == InstallationState.INITIALIZING
            with pytest.raises(BlockingIOError):
                other.initialize()
            bootstrap.root.mkdir(mode=0o700)  # An entrant that ignores the advisory lock.

    with pytest.raises(FileExistsError):
        bootstrap.initialize(checkpoint=compete)
    assert not list(bootstrap.root.iterdir())
    assert bootstrap.state() == InstallationState.CONFLICTED


@pytest.mark.parametrize("fault", ["key", "injected", "tampered", "missing", "symlink"])
def test_unrecognized_recovery_leaves_staging_untouched(bootstrap, fault):
    def stop(phase):
        if phase == "sealed":
            raise InterruptedError

    with pytest.raises(InterruptedError):
        bootstrap.initialize(checkpoint=stop)
    stage = bootstrap.workspace / ".initializing"
    token = stage / "keys/core_access.token"
    candidate = bootstrap
    if fault == "key":
        candidate = FixtureBootstrap(bootstrap.workspace, b"y" * 32)
    elif fault == "injected":
        (stage / "extra").write_bytes(b"unknown")
    elif fault == "tampered":
        token.write_bytes(b"substituted")
    elif fault == "missing":
        token.unlink()
    else:
        token.unlink()
        token.symlink_to(stage / "keys/data_core.key")
    with pytest.raises(OSError):
        candidate.initialize(resume=True)
    assert stage.exists()
    assert not bootstrap.root.exists()


@pytest.mark.parametrize("failure", ["existing", "wide", "certificate", "missing"])
def test_existing_and_inconsistent_roots_are_never_repaired(bootstrap, failure):
    if failure in {"existing", "wide"}:
        bootstrap.root.mkdir(mode=0o700)
        if failure == "wide":
            bootstrap.root.chmod(0o755)
    else:
        bootstrap.initialize()
        key = bootstrap.root / "keys/omnisystem_tls.key"
        if failure == "missing":
            key.unlink()
        else:
            key.write_bytes(b"wrong")
    assert bootstrap.state() in {InstallationState.INCOMPLETE, InstallationState.CONFLICTED}
    with pytest.raises(FileExistsError):
        bootstrap.initialize()
    with pytest.raises(FileExistsError):
        bootstrap.initialize(resume=True)


def test_existing_canonical_rows_and_historical_paths_are_untouched(bootstrap, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    historical = tmp_path / ".runtime"
    historical.mkdir()
    sentinel = historical / "identity"
    sentinel.write_bytes(b"historical fixture")
    root = bootstrap.initialize()
    database = root / "governance/enforcement.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE preserved(value TEXT)")
        db.execute("INSERT INTO preserved VALUES ('existing evidence')")
    previous = database.read_bytes()
    with pytest.raises(FileExistsError):
        bootstrap.initialize()
    assert database.read_bytes() == previous
    assert sentinel.read_bytes() == b"historical fixture"


@pytest.mark.parametrize("metadata", [
    "VERSION", "pyproject.toml", "apps/desktop/tauri2/package.json",
    "apps/desktop/tauri2/src-tauri/tauri.conf.json", "apps/desktop/tauri2/src-tauri/Cargo.toml",
    "apps/desktop/ui/package.json", "distribution/candidate.json",
])
def test_build_version_mismatches_refuse(tmp_path, metadata):
    checkout = Path(__file__).resolve().parents[2]
    checker = runpy.run_path(str(checkout / "setup.py"))["check_versions"]
    checker(checkout)
    for line in (checkout / "MANIFEST.in").read_text().splitlines():
        path = line.removeprefix("include ")
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(checkout / path, tmp_path / path)
    shutil.copyfile(checkout / "pyproject.toml", tmp_path / "pyproject.toml")
    target = tmp_path / metadata
    target.write_text(target.read_text().replace("0.1.1", "9.9.9"))
    with pytest.raises(ValueError, match="Version mismatch"):
        checker(tmp_path)
