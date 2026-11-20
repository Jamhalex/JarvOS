"""Resolve immutable resources and select one installed runtime directory."""

import os
import stat
import sys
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


def installed_runtime() -> bool:
    return checkout_root() is None


def native_account_identity() -> tuple[int, str, Path]:
    if sys.platform != "linux" or os.getuid() == 0 or os.getuid() != os.geteuid():
        raise PermissionError("Native runtime account unavailable")
    import pwd

    uid = os.getuid()
    try:
        account = pwd.getpwuid(uid)
        home = Path(account.pw_dir)
    except KeyError:
        raise PermissionError("Native runtime account unavailable") from None
    if account.pw_uid != uid or not account.pw_name:
        raise PermissionError("Native runtime account unavailable")
    if not home.is_absolute() or home == Path("/") or ".." in home.parts:
        raise PermissionError("Native runtime home is invalid")
    return uid, account.pw_name, home


def native_account() -> tuple[int, Path]:
    uid, _, home = native_account_identity()
    return uid, home


def runtime_directory(development_default: str) -> str:
    """Resolve paths without opening or creating runtime state."""
    supplied = os.environ.get("OMNISYSTEM_RUNTIME_DIR")
    checkout = checkout_root()
    if checkout is not None:
        if supplied is not None:
            if not Path(supplied).is_absolute() or ".." in Path(supplied).parts:
                raise PermissionError("Development runtime root must be absolute")
            return supplied
        return str(checkout / development_default)

    _, home = native_account()
    root = str(home / ".local" / "state" / "jarvos")
    if supplied is not None and supplied != root:
        raise PermissionError("Runtime directory conflicts with the native installation root")
    return root


def check_runtime_path(path: str | Path, *, directory: bool = False, required: bool = False) -> Path:
    """Check an active installed path without following links or creating files."""
    target = Path(path)
    if checkout_root() is not None:
        return target
    root = Path(runtime_directory(".runtime"))
    uid, home = native_account()
    if not target.is_relative_to(root) or ".." in target.parts:
        raise PermissionError("Path is outside the native runtime root")
    for component in (*reversed(target.parents), target):
        try:
            info = component.lstat()
        except FileNotFoundError:
            if required or not component.is_relative_to(root) or component == root:
                raise FileNotFoundError("Required runtime resource is missing") from None
            return target
        private = component.is_relative_to(root)
        expected_owners = {uid} if component.is_relative_to(home) else {0, uid}
        is_directory = component != target or directory
        sticky_shared_ancestor = (
            not component.is_relative_to(home) and info.st_uid == 0
            and stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX
        )
        if (info.st_uid not in expected_owners
                or (info.st_mode & (0o077 if private else 0o022) and not sticky_shared_ancestor)
                or (is_directory and not stat.S_ISDIR(info.st_mode))
                or (not is_directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))):
            raise PermissionError("Unsafe runtime resource ownership, permissions or file type")
    return target


def installed_resource(checkout_path: str, installed_path: str) -> str:
    root = checkout_root()
    if root is not None:
        return str(root / checkout_path)
    return str(Path(sysconfig.get_path("data")) / "share" / "jarvos" / installed_path)
