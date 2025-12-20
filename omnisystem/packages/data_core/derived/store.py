import json
import os
from typing import Any, Dict, List


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _features_path() -> str:
    return os.path.join(_runtime_dir(), "data_core", "derived", "twin_features.jsonl")


def append_features(features: List[Dict[str, Any]]) -> None:
    path = _features_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for feature in features:
            f.write(json.dumps(feature, ensure_ascii=True) + "\n")


def list_features(subject_id: str = "") -> List[Dict[str, Any]]:
    path = _features_path()
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if subject_id and data.get("subject_id") != subject_id:
                continue
            out.append(data)
    return out
