import json
import os
from typing import Dict, List
from urllib.parse import urlparse


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _allowlist_path() -> str:
    return os.path.join(_runtime_dir(), "allowlist.json")


def load_allowlist() -> Dict[str, List[str]]:
    path = _allowlist_path()
    if not os.path.exists(path):
        return {"domains": [], "urls": [], "methods": []}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def is_allowed(method: str, url: str) -> bool:
    allowlist = load_allowlist()
    methods = [m.upper() for m in allowlist.get("methods") or []]
    if methods and method.upper() not in methods:
        return False
    parsed = urlparse(url)
    host = parsed.hostname or ""
    urls = allowlist.get("urls") or []
    domains = allowlist.get("domains") or []
    if url in urls:
        return True
    if host in domains:
        return True
    return False
