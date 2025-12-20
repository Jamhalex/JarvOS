import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _cases_path() -> str:
    runtime_dir = _runtime_dir()
    return os.path.join(runtime_dir, "dsar", "cases.jsonl")


def _load_cases() -> List[Dict[str, Any]]:
    path = _cases_path()
    if not os.path.exists(path):
        return []
    cases: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return cases


def _write_cases(cases: List[Dict[str, Any]]) -> None:
    path = _cases_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for case in cases:
            f.write(json.dumps(case, ensure_ascii=True) + "\n")


def create_case(subject_id: str, controller: str, request_type: str) -> str:
    case_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    case = {
        "case_id": case_id,
        "subject_id": subject_id,
        "controller": controller,
        "request_type": request_type,
        "status": "DRAFT",
        "created_at": now,
        "updated_at": now,
        "deadlines": {},
        "owner_claim_summary": {},
        "artifacts": [],
        "notes": "",
    }
    cases = _load_cases()
    cases.append(case)
    _write_cases(cases)
    return case_id


def update_status(case_id: str, status: str) -> Dict[str, Any]:
    cases = _load_cases()
    now = datetime.now(timezone.utc).isoformat()
    for case in cases:
        if case.get("case_id") == case_id:
            case["status"] = status
            case["updated_at"] = now
            _write_cases(cases)
            return case
    return {}


def add_artifact(case_id: str, kind: str, ref: str) -> Dict[str, Any]:
    cases = _load_cases()
    now = datetime.now(timezone.utc).isoformat()
    for case in cases:
        if case.get("case_id") == case_id:
            case.setdefault("artifacts", [])
            case["artifacts"].append({"kind": kind, "path_or_ref": ref, "created_at": now})
            case["updated_at"] = now
            _write_cases(cases)
            return case
    return {}


def set_owner_claim_summary(case_id: str, summary: Dict[str, Any]) -> Dict[str, Any]:
    cases = _load_cases()
    now = datetime.now(timezone.utc).isoformat()
    for case in cases:
        if case.get("case_id") == case_id:
            case["owner_claim_summary"] = summary
            case["updated_at"] = now
            _write_cases(cases)
            return case
    return {}


def list_cases() -> List[Dict[str, Any]]:
    return _load_cases()


def get_case(case_id: str) -> Dict[str, Any]:
    for case in _load_cases():
        if case.get("case_id") == case_id:
            return case
    return {}
