from jarvos.paths import check_runtime_path, installed_resource, installed_runtime, runtime_directory

import json
import os
import re
from typing import Any, Dict


def _runtime_dir() -> str:
    return runtime_directory('omnisystem/packages/.runtime')


def _packs_dir() -> str:
    return installed_resource("config/policy_packs", "policy_packs")


def _active_pack_path() -> str:
    return str(check_runtime_path(os.path.join(_runtime_dir(), "policy", "active_pack.json")))


def load_pack(name: str) -> Dict[str, Any]:
    if installed_runtime() and (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9_]+", name)):
        raise PermissionError("Invalid installed policy pack selector")
    path = os.path.join(_packs_dir(), f"{name}.json")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Policy pack not found: {name}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_active_pack() -> Dict[str, Any]:
    path = _active_pack_path()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return load_pack(data.get("name", "default"))
    return load_pack("default")


def set_active_pack(name: str) -> Dict[str, Any]:
    pack = load_pack(name)
    path = _active_pack_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": pack.get("name", name)}, f, ensure_ascii=True, indent=2)
    return pack


def diff_from_default(pack: Dict[str, Any]) -> Dict[str, Any]:
    default = load_pack("default")
    diff = {}
    for key, value in pack.items():
        if default.get(key) != value:
            diff[key] = value
    return diff
