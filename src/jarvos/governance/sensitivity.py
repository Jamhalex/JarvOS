import os
from typing import Dict, List


SENSITIVE_TAGS = {"health", "finance", "biometric", "child"}


def classify_file(path: str, metadata: Dict[str, object]) -> Dict[str, object]:
    lowered = path.lower()
    tags: List[str] = []

    if any(token in lowered for token in ("ssn", "passport", "id_card", "license")):
        tags.append("pii")
    if any(token in lowered for token in ("bank", "tax", "invoice", "payroll")):
        tags.append("finance")
    if any(token in lowered for token in ("health", "medical", "rx", "diagnosis")):
        tags.append("health")
    if any(token in lowered for token in ("face", "finger", "iris", "biometric")):
        tags.append("biometric")
    if any(token in lowered for token in ("child", "minor", "kid")):
        tags.append("child")
    if any(token in lowered for token in ("password", "2fa", "auth", "token")):
        tags.append("auth")

    ext = os.path.splitext(path)[1].lstrip(".").lower()
    if ext in ("jpg", "png", "heic"):
        tags.append("image")

    confidence = 0.6 if tags else 0.3
    return {"tags": sorted(set(tags)), "confidence": confidence}


def is_sanctuary(tags: List[str]) -> bool:
    return bool(set(tags).intersection(SENSITIVE_TAGS))
