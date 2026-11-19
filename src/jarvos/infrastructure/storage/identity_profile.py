from jarvos.paths import repository_path

import json
import os
from jarvos.domain.consent.identity_profile import IdentityProfile


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        repository_path('omnisystem/.runtime'),
    )


def _profile_path() -> str:
    runtime_dir = _runtime_dir()
    return os.path.join(runtime_dir, "identity", "profile.json")


def load_profile() -> IdentityProfile:
    path = _profile_path()
    if not os.path.exists(path):
        return IdentityProfile()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return IdentityProfile(
        subject_id=str(data.get("subject_id", "miami")),
        names=list(data.get("names") or []),
        emails=list(data.get("emails") or []),
        phones=list(data.get("phones") or []),
        devices=list(data.get("devices") or []),
        domains=list(data.get("domains") or []),
    )


def save_profile(profile: IdentityProfile) -> None:
    path = _profile_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {
        "subject_id": profile.subject_id,
        "names": profile.names,
        "emails": profile.emails,
        "phones": profile.phones,
        "devices": profile.devices,
        "domains": profile.domains,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, indent=2)
