"""CLI entrypoint for the JarvOS heartbeat runtime."""

import argparse
import json
import os
from typing import Optional, Tuple

from omnisystem.packages.core.consent_audit import revoke_consent
from omnisystem.packages.jarvos.filesystem_actions import (
    register_filesystem_actions,
    validate_sandbox_path,
)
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
    register_filesystem_actions(registry)
    return registry


def _parse_command_text(text: str) -> Tuple[str, Optional[str], str]:
    normalized = " ".join((text or "").strip().split())
    if not normalized:
        return "", None, ""
    parts = normalized.split(" ", 1)
    verb = parts[0].lower()
    if verb not in {"list", "read"}:
        return "", None, ""
    action_type = "LIST_DIR" if verb == "list" else "READ_FILE"
    path = parts[1].strip() if len(parts) > 1 else ""
    ok, _, reason = validate_sandbox_path(path)
    if not ok:
        return action_type, path or None, reason
    return action_type, path, ""


def _preflight_path_error(action_type: str, params: dict) -> str:
    if action_type not in {"LIST_DIR", "READ_FILE"}:
        return ""
    path = ""
    if isinstance(params, dict):
        path = str(params.get("path", "")).strip()
    ok, _, reason = validate_sandbox_path(path)
    if not ok:
        return reason
    return ""


def _maybe_infer_action(request: HeartbeatRequest) -> HeartbeatRequest:
    action_type, path, reason = _parse_command_text(request.text)
    if action_type and path:
        request.action_type = action_type
        request.params = dict(request.params or {})
        request.params["path"] = path
    if action_type and reason:
        request.action_type = action_type
        request.params = dict(request.params or {})
        request.params["preflight_error"] = reason
        if path:
            request.params.setdefault("path", path)
        return request
    if request.action_type:
        request.params = dict(request.params or {})
        reason = _preflight_path_error(request.action_type, request.params)
        if reason:
            request.params["preflight_error"] = reason
    return request


def _parse_json_payload(payload: str) -> Tuple[Optional[HeartbeatRequest], Optional[str]]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON: {exc}"
    text = str(data.get("input", ""))
    if not text and "input" not in data:
        return None, "JSON payload missing 'input'"
    consent_provided = any(
        key in data for key in ("purpose", "scope", "retention", "consent_id")
    )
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
            consent_provided=consent_provided,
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
    if json_output:
        request.params = dict(request.params or {})
        request.params["output_format"] = "json"
    request = _maybe_infer_action(request)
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
            request = _maybe_infer_action(HeartbeatRequest(text=line))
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
    run.add_argument("--purpose")
    run.add_argument("--scope")
    run.add_argument("--retention")
    run.add_argument("--consent-id")

    sub.add_parser("repl")
    revoke = sub.add_parser("revoke")
    revoke.add_argument("consent_id")

    args = parser.parse_args(argv)

    if args.cmd == "repl":
        return _run_repl(args.audit_path, args.verbose)

    if args.cmd == "revoke":
        revoked = revoke_consent(args.consent_id)
        if revoked:
            print(f"revoked: {args.consent_id}")
            return EXIT_OK
        print(f"not found: {args.consent_id}")
        return EXIT_REFUSE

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
        consent_provided = any(
            value is not None for value in (args.purpose, args.scope, args.retention, args.consent_id)
        )
        request = HeartbeatRequest(
            text=args.text,
            purpose=args.purpose or "user command",
            scope=args.scope or "local.command",
            retention=args.retention or "session",
            consent_id=args.consent_id or "",
            consent_provided=consent_provided,
        )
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
