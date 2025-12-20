import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _sites_path() -> str:
    return os.path.join(_runtime_dir(), "reputation", "sites.jsonl")


def _load_sites() -> List[Dict[str, Any]]:
    path = _sites_path()
    if not os.path.exists(path):
        return []
    sites = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                sites.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return sites


def _write_sites(sites: List[Dict[str, Any]]) -> None:
    path = _sites_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for site in sites:
            f.write(json.dumps(site, ensure_ascii=True) + "\n")


def get_site(domain: str) -> Dict[str, Any]:
    for site in _load_sites():
        if site.get("domain") == domain:
            return site
    return {}


def list_sites() -> List[Dict[str, Any]]:
    return _load_sites()


def delete_site(domain: str) -> None:
    sites = [site for site in _load_sites() if site.get("domain") != domain]
    _write_sites(sites)


def upsert_site(domain: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    sites = _load_sites()
    now = datetime.now(timezone.utc).isoformat()
    for idx, site in enumerate(sites):
        if site.get("domain") == domain:
            site.update(updates)
            site["last_seen"] = now
            sites[idx] = site
            _write_sites(sites)
            return site
    site = {
        "domain": domain,
        "trust_tier": "UNKNOWN",
        "notes": "",
        "first_seen": now,
        "last_seen": now,
        "signals": {
            "trackers_detected_count": 0,
            "third_party_domains": [],
            "tos_flags": [],
            "dsar_history": {"cases": 0, "fulfilled": 0, "rejected": 0},
        },
    }
    site.update(updates)
    sites.append(site)
    _write_sites(sites)
    return site


def increment_trackers(domain: str, count: int = 1, third_parties: List[str] = None) -> Dict[str, Any]:
    third_parties = third_parties or []
    site = upsert_site(domain, {})
    signals = site.get("signals", {})
    signals["trackers_detected_count"] = int(signals.get("trackers_detected_count", 0)) + int(count)
    existing = set(signals.get("third_party_domains") or [])
    for item in third_parties:
        if item:
            existing.add(item)
    signals["third_party_domains"] = sorted(existing)
    site["signals"] = signals
    return upsert_site(domain, {"signals": signals})


def add_tos_flags(domain: str, flags: List[str]) -> Dict[str, Any]:
    site = upsert_site(domain, {})
    signals = site.get("signals", {})
    existing = set(signals.get("tos_flags") or [])
    for flag in flags:
        if flag:
            existing.add(flag)
    signals["tos_flags"] = sorted(existing)
    site["signals"] = signals
    return upsert_site(domain, {"signals": signals})


def update_dsar_history(domain: str, status: str) -> Dict[str, Any]:
    site = upsert_site(domain, {})
    signals = site.get("signals", {})
    history = signals.get("dsar_history") or {"cases": 0, "fulfilled": 0, "rejected": 0}
    if status == "CREATED":
        history["cases"] = int(history.get("cases", 0)) + 1
    if status == "FULFILLED":
        history["fulfilled"] = int(history.get("fulfilled", 0)) + 1
    if status == "REJECTED":
        history["rejected"] = int(history.get("rejected", 0)) + 1
    signals["dsar_history"] = history
    site["signals"] = signals
    return upsert_site(domain, {"signals": signals})
