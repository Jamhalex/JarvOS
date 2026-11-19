"""Find checkout resources while preserving legacy runtime directory names."""

import sysconfig
from pathlib import Path
from typing import Optional


def checkout_root() -> Optional[Path]:
    for parent in Path(__file__).resolve().parents:
        if (parent / "Constitution.md").is_file() and (parent / "pyproject.toml").is_file():
            return parent
    return None


def repository_path(relative: str) -> str:
    return str((checkout_root() or Path.cwd()) / relative)


def installed_resource(checkout_path: str, installed_path: str) -> str:
    root = checkout_root()
    if root is not None:
        return str(root / checkout_path)
    return str(Path(sysconfig.get_path("data")) / "share" / "jarvos" / installed_path)
