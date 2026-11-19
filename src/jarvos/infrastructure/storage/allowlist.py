from jarvos.paths import repository_path

import json
import os
from typing import Dict, List


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        repository_path('omnisystem/.runtime'),
    )


def _allowlist_path() -> str:
    return os.path.join(_runtime_dir(), "allowlist.json")


def load_allowlist() -> Dict[str, List[str]]:
    path = _allowlist_path()
    if not os.path.exists(path):
        return {"domains": [], "urls": [], "methods": []}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
