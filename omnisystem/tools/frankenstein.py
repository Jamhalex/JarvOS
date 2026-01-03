"""CLI for the Frankenstein experiment."""

import argparse
import json
import os
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.core.data_access.guard import init_core_access_token, load_core_access_token
from omnisystem.packages.core.experiments.frankenstein import (
    is_frankenstein_mode,
    kill_switch_engaged,
    log_experiment_flags,
)
from omnisystem.packages.core.kernel.action_gate import EXTERNAL_ACTIONS, HIGH_STAKES_ACTIONS
from omnisystem.packages.core.kernel.state_machine import StateMachine, persist_snapshot
from omnisystem.packages.data_core.store import list_records
from omnisystem.packages.jarvos.filesystem_actions import register_filesystem_actions
from omnisystem.packages.jarvos.frankenstein_llm import (
    generate_proposal,
    ollama_available,
    resolve_ollama_host,
)
from omnisystem.packages.jarvos.heartbeat import _choose_action_type
from omnisystem.packages.jarvos.registry import ActionRegistry, build_help_action


EXIT_OK = 0
EXIT_REFUSE = 2
EXIT_ERROR = 3


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".runtime")),
    )


def _repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _metrics_path() -> str:
    return os.path.join(_repo_root(), "sandbox", "logs", "frankenstein.jsonl")


def _append_metrics(entry: Dict[str, Any]) -> None:
    path = _metrics_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = dict(entry)
    payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=True) + "\n")


def _outbox_size() -> int:
    outbox_dir = os.path.join(_runtime_dir(), "outbox")
    if not os.path.exists(outbox_dir):
        return 0
    try:
        return len([name for name in os.listdir(outbox_dir) if not name.startswith(".")])
    except OSError:
        return 0


def _rollbacks_count() -> int:
    try:
        token = load_core_access_token()
    except Exception:
        return 0
    try:
        records = list_records(
            {"type": "STATE_TRANSITION"},
            access_token=token,
            caller="jarvos_cli",
        )
    except Exception:
        return 0
    count = 0
    for record in records:
        payload = record.get("payload") or {}
        if payload.get("event_type") in {"state_rollback", "effect_compensation"}:
            count += 1
    return count


def _build_registry() -> ActionRegistry:
    registry = ActionRegistry()

    def _echo(_: dict, context: dict) -> dict:
        return {"ok": True, "output": context.get("input", "")}

    def _noop(_: dict, __: dict) -> dict:
        return {"ok": True, "output": ""}

    registry.register("ECHO", _echo, "Echo input back to the caller")
    registry.register("NOOP", _noop, "No-op action")
    register_filesystem_actions(registry)
    registry.register("HELP", build_help_action(registry), "List registered tools (help)")
    return registry


def _should_confirm(action_type: str) -> bool:
    action_type = str(action_type or "").upper()
    return action_type in HIGH_STAKES_ACTIONS or action_type in EXTERNAL_ACTIONS


def _base_metrics(command: str) -> Dict[str, Any]:
    return {
        "command": command,
        "kill_switch": kill_switch_engaged(),
        "frankenstein_mode": is_frankenstein_mode(),
        "outbox_count": _outbox_size(),
        "rollbacks": _rollbacks_count(),
    }


def _print_json(payload: Dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=True, indent=2))


def _safe_status() -> Dict[str, Any]:
    init_core_access_token()
    machine = StateMachine(caller="jarvos_cli", source="frankenstein_cli")
    return machine.get_system_status()


def _llm_status() -> Dict[str, Any]:
    host = resolve_ollama_host()
    available = False
    error = ""
    try:
        available = ollama_available(host=host, timeout=0.2)
    except Exception as exc:
        error = str(exc)
    return {"available": available, "host": host, "error": error}


def status_command(_: argparse.Namespace) -> int:
    start = time.monotonic()
    state = "UNKNOWN"
    status: Dict[str, Any] = {}
    error = ""
    try:
        status = _safe_status()
        state = str(status.get("current_state", "UNKNOWN"))
    except Exception as exc:
        error = str(exc)
    llm = _llm_status()
    payload = {
        "state": state,
        "kill_switch": kill_switch_engaged(),
        "outbox_size": _outbox_size(),
        "llm_available": llm["available"],
        "llm_host": llm["host"],
    }
    if status:
        payload["status"] = status
    if error:
        payload["status_error"] = error
    if llm["error"]:
        payload["llm_error"] = llm["error"]
    latency_ms = int((time.monotonic() - start) * 1000)
    _append_metrics(
        {
            **_base_metrics("status"),
            "ok": not bool(error),
            "latency_ms": latency_ms,
            "outcome": "ok" if not error else "error",
            "state_before": state,
            "state_after": state,
        }
    )
    _print_json(payload)
    return EXIT_OK


def run_command(args: argparse.Namespace) -> int:
    start = time.monotonic()
    state_before = "UNKNOWN"
    try:
        state_before = _safe_status().get("current_state", "UNKNOWN")
    except Exception:
        state_before = "UNKNOWN"

    if kill_switch_engaged():
        _append_metrics(
            {
                **_base_metrics("run"),
                "ok": False,
                "latency_ms": 0,
                "outcome": "kill_switch",
                "state_before": state_before,
                "state_after": state_before,
            }
        )
        _print_json({"ok": False, "reason": "Kill switch engaged. System paused."})
        return EXIT_REFUSE

    registry = _build_registry()
    action_type = _choose_action_type(args.intent, "")
    if _should_confirm(action_type) and not args.confirm:
        audit_id = log_audit(
            what=f"FRANKENSTEIN_RUN:{action_type}",
            why="Confirmation required for irreversible action",
            data_used={"action_type": action_type},
            decision="REFUSE",
            confidence=1.0,
        )
        _append_metrics(
            {
                **_base_metrics("run"),
                "ok": False,
                "latency_ms": 0,
                "outcome": "confirmation_required",
                "state_before": state_before,
                "state_after": state_before,
            }
        )
        _print_json(
            {
                "ok": False,
                "reason": "Confirmation required for irreversible action.",
                "audit_id": audit_id,
            }
        )
        return EXIT_REFUSE

    proposal = generate_proposal(args.intent, registry.list_action_info())
    audit_id = log_audit(
        what="FRANKENSTEIN_PROPOSAL",
        why="proposal generated",
        data_used={
            "intent": args.intent,
            "action_type": action_type,
            "proposal": proposal,
        },
        decision="ALLOW" if proposal.get("ok") else "DEGRADE",
        confidence=1.0 if proposal.get("ok") else 0.0,
    )
    latency_ms = int((time.monotonic() - start) * 1000)
    outcome = "ok" if proposal.get("ok") else str(proposal.get("reason", "error"))
    response_ok = proposal.get("ok", False) or bool(proposal.get("proposal"))
    response = {
        "ok": response_ok,
        "action_type": action_type,
        "proposal": proposal,
        "audit_id": audit_id,
    }
    _append_metrics(
        {
            **_base_metrics("run"),
            "ok": response["ok"],
            "latency_ms": latency_ms,
            "outcome": outcome,
            "state_before": state_before,
            "state_after": state_before,
        }
    )
    _print_json(response)
    return EXIT_OK if response["ok"] else EXIT_REFUSE


def _ensure_lab_effect(machine: StateMachine) -> Dict[str, Any]:
    snapshot = dict(machine.snapshot)
    pending = list(snapshot.get("pending_effects", []))
    effect = {
        "effect_id": f"eff_lab_{uuid.uuid4().hex}",
        "effect_name": "lab_effect",
        "status": "pending",
        "linked_event_id": "evt_lab",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    pending.append(effect)
    snapshot["pending_effects"] = pending
    persist_snapshot(snapshot)
    machine.snapshot = snapshot
    return effect


def chaos_command(args: argparse.Namespace) -> int:
    state_before = "UNKNOWN"
    try:
        state_before = _safe_status().get("current_state", "UNKNOWN")
    except Exception:
        state_before = "UNKNOWN"

    if kill_switch_engaged():
        _append_metrics(
            {
                **_base_metrics("chaos"),
                "ok": False,
                "latency_ms": 0,
                "outcome": "kill_switch",
                "state_before": state_before,
                "state_after": state_before,
            }
        )
        _print_json({"ok": False, "reason": "Kill switch engaged. Chaos aborted."})
        return EXIT_REFUSE

    init_core_access_token()
    machine = StateMachine(caller="jarvos_cli", source="frankenstein_cli")
    failures = 0
    total = 0

    for _ in range(args.count):
        start = time.monotonic()
        effect = _ensure_lab_effect(machine)
        inject_failure = random.random() < args.rate
        latency = random.uniform(0.0, args.max_latency_ms / 1000.0)
        time.sleep(latency)
        status = "failed" if inject_failure else "success"
        pending = []
        for entry in machine.snapshot.get("pending_effects", []):
            entry_copy = dict(entry)
            if entry_copy.get("effect_id") == effect.get("effect_id"):
                entry_copy["status"] = status
                entry_copy["updated_at"] = datetime.now(timezone.utc).isoformat()
            pending.append(entry_copy)
        machine.snapshot = dict(machine.snapshot)
        machine.snapshot["pending_effects"] = pending
        persist_snapshot(machine.snapshot)
        total += 1
        if inject_failure:
            failures += 1
        latency_ms = int((time.monotonic() - start) * 1000)
        _append_metrics(
            {
                **_base_metrics("chaos"),
                "ok": not inject_failure,
                "latency_ms": latency_ms,
                "outcome": "failed" if inject_failure else "success",
                "state_before": state_before,
                "state_after": state_before,
                "effect_id": effect.get("effect_id"),
            }
        )

    summary = {
        "ok": failures == 0,
        "failures": failures,
        "total": total,
        "failure_rate": failures / max(total, 1),
    }
    _print_json(summary)
    return EXIT_OK if failures == 0 else EXIT_REFUSE


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Frankenstein experiment CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    status_parser = subparsers.add_parser("status", help="Show system status")
    status_parser.set_defaults(func=status_command)

    run_parser = subparsers.add_parser("run", help="Run a single intent")
    run_parser.add_argument("intent", help="Intent text to execute")
    run_parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm irreversible actions",
    )
    run_parser.set_defaults(func=run_command)

    chaos_parser = subparsers.add_parser("chaos", help="Inject controlled failures")
    chaos_parser.add_argument("--rate", type=float, default=0.2, help="Failure injection rate")
    chaos_parser.add_argument("--count", type=int, default=10, help="Number of effects to process")
    chaos_parser.add_argument(
        "--max-latency-ms",
        type=float,
        default=200.0,
        help="Max latency injected per effect (ms)",
    )
    chaos_parser.set_defaults(func=chaos_command)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    log_experiment_flags(source="frankenstein_cli")
    parser = _build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
