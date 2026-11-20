"""Run the legacy kernel demonstration using a temporary synthetic audit store."""

from pathlib import Path
import subprocess
import sys


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-m", "tests.helpers.legacy.kernel_demo"], cwd=root, check=False)
    raise SystemExit(result.returncode)
