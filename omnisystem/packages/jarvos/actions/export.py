import json
import os
import urllib.request
from typing import Dict

from omnisystem.packages.core.kernel.action_gate import evaluate_action
from omnisystem.packages.jarvos.contracts import ActionRequest, ActionResult
from omnisystem.packages.agent_smith.interpreters.dsar_templates import generate_dsar_template
from omnisystem.packages.core.dsar.store import get_case
from omnisystem.packages.core.identity.profile import load_profile
from omnisystem.packages.data_core.memory_log.store import append_memory_entry


def _api_base() -> str:
    return os.environ.get("OMNISYSTEM_API_URL", "http://127.0.0.1:7788")


def _fetch(path: str) -> Dict:
    with urllib.request.urlopen(f"{_api_base()}{path}", timeout=2) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _check_action(action: ActionRequest) -> ActionResult:
    result = evaluate_action(
        {
            "action_type": action.action_type,
            "params": action.params,
            "purpose": action.purpose,
            "scope": action.scope,
            "retention": action.retention,
            "confidence": action.confidence,
            "consent_id": action.consent_id,
        },
        actor_role="jarvos",
    )
    return ActionResult(
        decision=result["decision"],
        explanation=result["reason"],
        audit_id=result["audit_id"],
    )


def export_audit_log(action: ActionRequest, out_path: str) -> ActionResult:
    result = _check_action(action)
    if result.decision != "ALLOW":
        return result
    audit = _fetch("/audit")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=True, indent=2)
    append_memory_entry(
        {
            "source": "jarvos",
            "type": "EXPORT_AUDIT_LOG",
            "summary": f"Exported audit log to {out_path}",
            "references": [],
            "confidence": action.confidence,
            "tags": ["export"],
            "raw_ref": {"out_path": out_path},
        }
    )
    return result


def export_data_core_manifest(action: ActionRequest, out_path: str) -> ActionResult:
    result = _check_action(action)
    if result.decision != "ALLOW":
        return result
    items = _fetch("/data-core/items")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=True, indent=2)
    append_memory_entry(
        {
            "source": "jarvos",
            "type": "EXPORT_DATA_CORE_MANIFEST",
            "summary": f"Exported data core manifest to {out_path}",
            "references": [],
            "confidence": action.confidence,
            "tags": ["export"],
            "raw_ref": {"out_path": out_path},
        }
    )
    return result


def generate_dsar_template_file(action: ActionRequest, case_id: str, out_path: str) -> ActionResult:
    result = _check_action(action)
    if result.decision != "ALLOW":
        return result
    case = get_case(case_id)
    profile = load_profile()
    text = generate_dsar_template(case, profile)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    append_memory_entry(
        {
            "source": "jarvos",
            "type": "GENERATE_DSAR_TEMPLATE",
            "summary": f"Generated DSAR template for {case_id}",
            "references": [],
            "confidence": action.confidence,
            "tags": ["dsar"],
            "raw_ref": {"case_id": case_id},
        }
    )
    return result
