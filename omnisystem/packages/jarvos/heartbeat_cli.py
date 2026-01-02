"""CLI entrypoint for the JarvOS heartbeat runtime."""

import argparse
import json
import os
from typing import Optional, Tuple

from omnisystem.packages.jarvos.heartbeat import HeartbeatRequest, run_heartbeat
from omnisystem.packages.jarvos.registry import ActionRegistry


EXIT_OK = 0
EXIT_REFUSE = 1
EXIT_DEGRADE = 2
EXIT_ERROR = 3


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _default_audit_path() -> str:
    return os.path.join(_runtime_dir(), "heartbeat", "audit.log")


def _build_registry() -> ActionRegistry:
    registry = ActionRegistry()

    def _echo(intent: dict, context: dict) -> dict:
        return {"ok": True, "output": context.get("input", "")}

    def _noop(intent: dict, context: dict) -> dict:
        return {"ok": True, "output": ""}

    registry.register("ECHO", _echo)
    registry.register("NOOP", _noop)
    return registry


def _parse_json_payload(payload: str) -> Tuple[Optional[HeartbeatRequest], Optional[str]]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON: {exc}"
    text = str(data.get("input", ""))
    if not text and "input" not in data:
        return None, "JSON payload missing 'input'"
    return (
        HeartbeatRequest(
            text=text,
            source=str(data.get("source", "cli")),
            action_type=str(data.get("action_type", "")),
            purpose=str(data.get("purpose", "user command")),
            scope=str(data.get("scope", "local.command")),
            retention=str(data.get("retention", "session")),
            confidence=float(data.get("confidence", 0.9)),
            consent_id=str(data.get("consent_id", "")),
            params=data.get("params") or {},
        ),
        None,
    )


def _format_result(result: dict, as_json: bool, verbose: bool) -> str:
    if as_json:
        return json.dumps(result, ensure_ascii=True, indent=2)
    lines = [
        f"decision: {result['decision']}",
        f"reason: {result['reason']}",
        f"action: {result['action_type']}",
        f"output: {result['output']}",
        f"audit_id: {result['audit_id']}",
    ]
    if verbose:
        lines.append(f"confidence: {result['confidence']}")
        lines.append(f"sensitivity: {result['sensitivity']}")
        lines.append(f"policy: {result['policy']}")
    return "\n".join(lines)


def run_once(
    request: HeartbeatRequest,
    audit_path: str,
    json_output: bool = False,
    verbose: bool = False,
) -> Tuple[int, str]:
    registry = _build_registry()
    result = run_heartbeat(request, registry, audit_path)
    payload = {
        "decision": result.decision,
        "reason": result.reason,
        "action_type": result.action_type,
        "output": result.output,
        "audit_id": result.audit_id,
        "confidence": result.confidence,
        "sensitivity": result.sensitivity,
        "policy": result.policy,
    }
    exit_code = {
        "ALLOW": EXIT_OK,
        "REFUSE": EXIT_REFUSE,
        "DEGRADE": EXIT_DEGRADE,
    }.get(result.decision, EXIT_ERROR)
    return exit_code, _format_result(payload, as_json=json_output, verbose=verbose)


def _run_repl(audit_path: str, verbose: bool) -> int:
    registry = _build_registry()
    try:
        while True:
            try:
                line = input("jarvos> ")
            except EOFError:
                print("")
                return EXIT_OK
            if not line:
                continue
            lowered = line.strip().lower()
            if lowered in {"exit", "quit"}:
                return EXIT_OK
            request = HeartbeatRequest(text=line)
            result = run_heartbeat(request, registry, audit_path)
            payload = {
                "decision": result.decision,
                "reason": result.reason,
                "action_type": result.action_type,
                "output": result.output,
                "audit_id": result.audit_id,
                "confidence": result.confidence,
                "sensitivity": result.sensitivity,
                "policy": result.policy,
            }
            print(_format_result(payload, as_json=False, verbose=verbose))
    except KeyboardInterrupt:
        print("")
        return EXIT_OK


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="JarvOS heartbeat CLI")
    parser.add_argument("--audit-path", default=_default_audit_path())
    parser.add_argument("--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run")
    run.add_argument("text", nargs="?", default="")
    run.add_argument("--json", dest="json_payload", default="")

    sub.add_parser("repl")

    args = parser.parse_args(argv)

    if args.cmd == "repl":
        return _run_repl(args.audit_path, args.verbose)

    if args.cmd == "run":
        if args.json_payload:
            request, error = _parse_json_payload(args.json_payload)
            if error:
                print(error)
                return EXIT_ERROR
            exit_code, output = run_once(
                request,
                args.audit_path,
                json_output=True,
                verbose=args.verbose,
            )
            print(output)
            return exit_code
        request = HeartbeatRequest(text=args.text)
        exit_code, output = run_once(
            request,
            args.audit_path,
            json_output=False,
            verbose=args.verbose,
        )
        print(output)
        return exit_code

    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
