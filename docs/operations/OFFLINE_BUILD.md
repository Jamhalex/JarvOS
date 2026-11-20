# Offline Python build and installation

Use this procedure for disposable verification on Ubuntu 24.04 x86-64 with distro CPython 3.12 and venv support. It produces a candidate wheel with the current package version `0.1.1+mvp`. It performs no enrollment or key provisioning. The separate native Tauri bundle is still blocked. [Platform inventory](../architecture/PLATFORM_INVENTORY.md), [Dependency manifest](../architecture/DEPENDENCY_MANIFEST.md)

## Stage approved artifacts

1. Obtain the exact files in the manifest from an approved local source. For this pass they came from the Ubuntu pip-wheel package and retained PyPI response bodies already on disk. If using the retained cache, find the manifest's named hash key under pip's `http-v2` cache, validate the response metadata, and copy its `.body` to the exact listed wheel filename. Do not repackage installed modules.
2. Put those files in a dedicated local directory. Set `WHEELHOUSE` to its absolute path. Fail if a required artifact is missing or a digest differs. A missing input remains a blocker until explicitly authorized acquisition provides it.
3. Use a network-isolated execution environment. In this pass the command sandbox denied IPv4 and IPv6 socket creation. Disable index, user pip configuration and cache use as additional controls. Start with a clean shell and clear ambient `PYTHONPATH`, `PYTHONHOME` and pip override variables. The following precheck validates the staged hashes against all three locks.

```sh
python3.12 - "$WHEELHOUSE" <<'PY'
from hashlib import sha256
from pathlib import Path
import re
import sys

directory = Path(sys.argv[1])
observed = {sha256(wheel.read_bytes()).hexdigest() for wheel in directory.glob("*.whl")}
required = {
    digest
    for lock in Path("requirements/offline").glob("*.txt")
    for digest in re.findall(r"--hash=sha256:([a-f0-9]{64})", lock.read_text())
}
if not required or not required <= observed:
    raise SystemExit("missing or mismatched locked wheel")
PY
```

## Build and install twice

From the repository root, run the following in each of two independently created scratch directories. The distro venv bootstrap supplies the listed pip 24.0 wheel. Record the pinned Python and OS versions alongside the outputs. The epoch fixes archive timestamps for this comparison and carries no release date meaning.

```sh
set -eu
scratch=$(mktemp -d)
mkdir -p "$scratch/source" "$scratch/output" "$scratch/elsewhere"
tar --exclude='__pycache__' --exclude='*.pyc' --exclude='*.egg-info' \
  -cf - pyproject.toml setup.py MANIFEST.in VERSION src config requirements distribution \
  apps/desktop/tauri2/package.json apps/desktop/tauri2/src-tauri/tauri.conf.json \
  apps/desktop/tauri2/src-tauri/Cargo.toml apps/desktop/ui/package.json | tar -xf - -C "$scratch/source"
python3.12 -m venv "$scratch/build"
python3.12 -m venv "$scratch/install"

export PIP_CONFIG_FILE=/dev/null PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_NO_CACHE_DIR=1 SOURCE_DATE_EPOCH=1735689600 PYTHONHASHSEED=0
"$scratch/build/bin/python" -m pip install --no-index --find-links="$WHEELHOUSE" \
  --only-binary=:all: --require-hashes -r requirements/offline/build.txt
"$scratch/build/bin/python" -m pip wheel --no-index --no-deps --no-build-isolation \
  --wheel-dir "$scratch/output" "$scratch/source"

wheel="$scratch/output/jarvos_omnisystem-0.1.1+mvp-py3-none-any.whl"
digest=$(sha256sum "$wheel" | cut -d ' ' -f 1)
printf 'jarvos-omnisystem==0.1.1+mvp --hash=sha256:%s\n' "$digest" > "$scratch/project.txt"
"$scratch/install/bin/python" -m pip install --no-index \
  --find-links="$WHEELHOUSE" --find-links="$scratch/output" --only-binary=:all: \
  --require-hashes -r requirements/offline/runtime.txt -r "$scratch/project.txt"
"$scratch/install/bin/python" -m pip check
printf '%s  %s\n' "$digest" "$wheel"
```

Compare the two wheel files byte-for-byte. Check packaged VERSION and candidate manifest against the installed distribution version. For the separate disposable initialization check, use the explicit fixture composition. [Fixture installation](INSTALLATION.md)

Use each install from its own unrelated working directory with no source-tree imports. Check installed VERSION and policy packs through the installed resource resolver, dashboard assets, schemas and Agent Smith flow data. Inspect metadata for the seven console commands and resolve the eight current or compatibility module delegates. Check that test and checkout-only trees are absent. Exercise the guarded legacy refusals. The dashboard should fail without its required synthetic or actual bootstrap material. Use an inert listener double to verify the legacy server's refusal without listening. Check the crypto adapter with synthetic round-trip data and load the two PAM libraries without initiating a PAM transaction. [Installed scope](../architecture/OPERATION_INVENTORY.md)

## Full regression environment

Install the build, runtime and test locks into a separate fresh venv using the same hash-checked local wheelhouse. From the isolated source copy, install that copy into the venv with `python -m pip install --no-index --no-deps --no-build-isolation -e .`. Put the venv first on PATH before running the suite. Several legacy test subprocesses replace PYTHONPATH with the checkout root, so source-only PYTHONPATH setup is insufficient. Existing integration fixtures require local loopback. Run that suite under a separately scoped loopback-capable test configuration. Record all failed attempts and any clock observations. The offline install check itself needs no socket permission. Run installed smoke checks outside the checkout. Verify packaged resources and canonical runtime resolution separately. Use disposable account fixtures for protected-state verification. Installed commands that require protected state refuse an absent or incomplete root. [Offline foundation](../architecture/PLATFORM_FOUNDATION_IMPLEMENTATION.md), [Runtime root verification](../architecture/RUNTIME_ROOT_IMPLEMENTATION.md)
