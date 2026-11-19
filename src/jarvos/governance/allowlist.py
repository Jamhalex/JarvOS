from typing import Dict, List
from urllib.parse import urlparse


def is_allowed(method: str, url: str, allowlist: Dict[str, List[str]]) -> bool:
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
