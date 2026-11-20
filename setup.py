"""Fail packaging if checked-in candidate metadata drifts from root VERSION."""

import json
from pathlib import Path
import re
import tomllib

def check_versions(root):
    def read(name):
        return (root / name).read_text(encoding="utf-8")

    product = read("VERSION").strip()
    match = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-mvp)?", product)
    if match is None:
        raise ValueError("Unsupported product VERSION")
    python = product.replace("-mvp", "+mvp")
    project = tomllib.loads(read("pyproject.toml"))
    resources = project["tool"]["setuptools"]["data-files"].get("share/jarvos", [])
    if not {"VERSION", "distribution/candidate.json"} <= set(resources):
        raise ValueError("Build must package root VERSION and the candidate manifest")
    desktop = "apps/desktop/tauri2/"
    tauri = json.loads(read(desktop + "src-tauri/tauri.conf.json"))
    manifest = json.loads(read("distribution/candidate.json"))
    declarations = {
        "Python project": (project["project"]["version"], python),
        "Tauri npm": (json.loads(read(desktop + "package.json"))["version"], product),
        "Tauri config": (tauri.get("version", tauri.get("package", {}).get("version")), product),
        "Rust crate": (tomllib.loads(read(desktop + "src-tauri/Cargo.toml"))["package"]["version"], product),
        "Shared UI": (json.loads(read("apps/desktop/ui/package.json"))["version"], product),
        "Distribution product": (manifest["product_version"], product),
        "Distribution wheel": (manifest["python_version"], python),
    }
    if "version" in tauri and "version" in tauri.get("package", {}):
        raise ValueError("Duplicate Tauri version declarations")
    mismatched = [name for name, (actual, expected) in declarations.items() if actual != expected]
    if mismatched:
        raise ValueError("Version mismatch in " + ", ".join(mismatched))


if __name__ == "__main__":
    from setuptools import setup

    check_versions(Path(__file__).resolve().parent)
    setup()
