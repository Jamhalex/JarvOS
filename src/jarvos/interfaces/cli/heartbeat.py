"""CLI entrypoint for the JarvOS heartbeat runtime."""

from jarvos.paths import repository_path

import argparse
import json
import os
import uuid
from typing import List, Optional, Tuple

from jarvos.governance.consent_audit import revoke_consent
from jarvos.application.filesystem_registration import register_filesystem_actions
from jarvos.infrastructure.connectors.filesystem import (
    validate_sandbox_path,
)
from jarvos.application.heartbeat import HeartbeatRequest
from jarvos.application.heartbeat_composition import run_heartbeat
from jarvos.application.llm_router import parse_llm_plan, run_llm_router
from jarvos.application.result_schema import error_result, result_from_heartbeat
from jarvos.application.registry import ActionRegistry, build_help_action


EXIT_OK = 0
EXIT_POLICY = 2
EXIT_MALFORMED = 3
EXIT_INTERNAL = 4
_SESSION_ID: Optional[str] = None


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        repository_path('.runtime'),
    )


def _default_audit_path() -> str:
    return os.path.join(_runtime_dir(), "heartbeat", "audit.log")

def _session_id() -> str:
    global _SESSION_ID
    env_session = os.environ.get("OMNISYSTEM_SESSION_ID")
    if env_session:
        if _SESSION_ID != env_session:
            _SESSION_ID = env_session
        return _SESSION_ID
    if _SESSION_ID:
        return _SESSION_ID
    _SESSION_ID = uuid.uuid4().hex
    return _SESSION_ID


def _attach_session_id(request: HeartbeatRequest) -> HeartbeatRequest:
    request.params = dict(request.params or {})
    request.params.setdefault("session_id", _session_id())
    return request


def _build_registry() -> ActionRegistry:
    registry = ActionRegistry()

    def _echo(intent: dict, context: dict) -> dict:
        return {"ok": True, "output": context.get("input", "")}

    def _noop(intent: dict, context: dict) -> dict:
        return {"ok": True, "output": ""}

    registry.register("ECHO", _echo, "Echo input back to the caller")
    registry.register("NOOP", _noop, "No-op action")
    register_filesystem_actions(registry)
    registry.register("HELP", build_help_action(registry), "List registered tools (help)")
    return registry


def _parse_command_text(text: str) -> Tuple[str, Optional[dict], str]:
    normalized = " ".join((text or "").strip().split())
    if not normalized:
        return "", None, ""
    parts = normalized.split(" ", 1)
    verb = parts[0].lower()
    remainder = parts[1].strip() if len(parts) > 1 else ""
    if verb in {"list", "read"}:
        action_type = "LIST_DIR" if verb == "list" else "READ_FILE"
        path = remainder.strip()
        if not path:
            return action_type, {"path": ""}, "Missing path"
        ok, _, reason = validate_sandbox_path(path)
        if not ok:
            return action_type, {"path": path}, reason
        return action_type, {"path": path}, ""
    if verb in {"write", "append"}:
        if not remainder:
            return "WRITE_FILE", {"path": ""}, "Missing path"
        pieces = remainder.split(" ", 1)
        path = pieces[0].strip()
        content = pieces[1] if len(pieces) > 1 else ""
        mode = "append" if verb == "append" else "write"
        if not path:
            return "WRITE_FILE", {"path": ""}, "Missing path"
        if not content:
            return "WRITE_FILE", {"path": path, "mode": mode}, "Missing content"
        ok, _, reason = validate_sandbox_path(path)
        if not ok:
            return "WRITE_FILE", {"path": path, "mode": mode, "content": content}, reason
        return "WRITE_FILE", {"path": path, "mode": mode, "content": content}, ""
    if verb == "search":
        if not remainder:
            return "SEARCH_TEXT", {"path": ""}, "Missing path"
        pieces = remainder.split(" ", 1)
        path = pieces[0].strip()
        query = pieces[1] if len(pieces) > 1 else ""
        if not path:
            return "SEARCH_TEXT", {"path": ""}, "Missing path"
        if not query:
            return "SEARCH_TEXT", {"path": path}, "Missing query"
        ok, _, reason = validate_sandbox_path(path)
        if not ok:
            return "SEARCH_TEXT", {"path": path, "query": query}, reason
        return "SEARCH_TEXT", {"path": path, "query": query}, ""
    if verb == "stat":
        path = remainder.strip()
        if not path:
            return "STAT_FILE", {"path": ""}, "Missing path"
        ok, _, reason = validate_sandbox_path(path)
        if not ok:
            return "STAT_FILE", {"path": path}, reason
        return "STAT_FILE", {"path": path}, ""
    if verb == "commit":
        change_id = remainder.strip()
        if not change_id:
            return "COMMIT_WRITE", {"change_id": ""}, "Missing change_id"
        return "COMMIT_WRITE", {"change_id": change_id}, ""
    if verb == "rollback":
        change_id = remainder.strip()
        if not change_id:
            return "ROLLBACK_WRITE", {"change_id": ""}, "Missing change_id"
        return "ROLLBACK_WRITE", {"change_id": change_id}, ""
    if verb == "review":
        change_id = remainder.strip()
        if not change_id:
            return "REVIEW_WRITE", {"change_id": ""}, "Missing change_id"
        return "REVIEW_WRITE", {"change_id": change_id}, ""
    if verb == "review-bundle":
        change_ids = [item for item in remainder.split(" ") if item.strip()]
        if not change_ids:
            return "REVIEW_BUNDLE", {"change_ids": []}, "Missing change_ids"
        return "REVIEW_BUNDLE", {"change_ids": change_ids}, ""
    if verb == "commit-bundle":
        bundle_id = remainder.strip()
        if not bundle_id:
            return "COMMIT_BUNDLE", {"bundle_id": ""}, "Missing bundle_id"
        return "COMMIT_BUNDLE", {"bundle_id": bundle_id}, ""
    if verb == "rollback-bundle":
        bundle_id = remainder.strip()
        if not bundle_id:
            return "ROLLBACK_BUNDLE", {"bundle_id": ""}, "Missing bundle_id"
        return "ROLLBACK_BUNDLE", {"bundle_id": bundle_id}, ""
    if verb == "help":
        if remainder:
            return "HELP", {}, "Unexpected arguments"
        return "HELP", {}, ""
    return "", None, ""


def _preflight_path_error(action_type: str, params: dict) -> str:
    if action_type not in {"LIST_DIR", "READ_FILE", "WRITE_FILE", "SEARCH_TEXT", "STAT_FILE"}:
        return ""
    path = ""
    if isinstance(params, dict):
        path = str(params.get("path", "")).strip()
    if not path:
        return "Missing path"
    ok, _, reason = validate_sandbox_path(path)
    if not ok:
        return reason
    return ""


def _maybe_infer_action(request: HeartbeatRequest) -> HeartbeatRequest:
    action_type, params, reason = _parse_command_text(request.text)
    if action_type and params is not None and not reason:
        request.action_type = action_type
        request.params = dict(request.params or {})
        request.params.update(params)
    if action_type and reason:
        request.action_type = action_type
        request.params = dict(request.params or {})
        request.params["preflight_error"] = reason
        if params:
            request.params.update(params)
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


def _format_result(result: dict, as_json: bool, verbose: bool, detail: Optional[dict] = None) -> str:
    if as_json:
        return json.dumps(result, ensure_ascii=True, indent=2)
    action = result.get("action", "")
    output = result.get("output", "")
    if action in {"REVIEW_WRITE", "REVIEW_BUNDLE"} and isinstance(output, dict):
        header = [
            f"decision: {result['decision']}",
            f"reason: {result['reason']}",
            f"action: {result['action']}",
        ]
        review_body = _format_review_sections(output, action == "REVIEW_BUNDLE")
        return "\n".join(header + ["", review_body])
    lines = [
        f"decision: {result['decision']}",
        f"reason: {result['reason']}",
        f"action: {result['action']}",
        f"output: {result['output']}",
        f"audit_id: {result['audit_id']}",
    ]
    if verbose:
        lines.append(f"confidence: {result['confidence']}")
        if detail:
            if "sensitivity" in detail:
                lines.append(f"sensitivity: {detail['sensitivity']}")
            if "policy" in detail:
                lines.append(f"policy: {detail['policy']}")
    return "\n".join(lines)


def _format_review_sections(payload: dict, is_bundle: bool) -> str:
    lines: List[str] = []
    if is_bundle:
        lines.append("── METADATA ──")
        lines.append(f"bundle_id: {payload.get('bundle_id', '')}")
        lines.append(f"expires_at: {payload.get('expires_at', '')}")
        changes = payload.get("changes", [])
        lines.append(f"changes: {len(changes) if isinstance(changes, list) else 0}")
        for change in changes if isinstance(changes, list) else []:
            lines.append("")
            lines.append(f"change_id: {change.get('change_id', '')}")
            lines.extend(_format_review_change(change))
        return "\n".join(lines)
    lines.extend(_format_review_change(payload))
    return "\n".join(lines)


def _format_review_change(change: dict) -> List[str]:
    lines: List[str] = []
    lines.append("── METADATA ──")
    lines.append(f"path: {change.get('path', '')}")
    lines.append(f"mode: {change.get('mode', '')}")
    lines.append(f"bytes: {change.get('bytes', '')}")
    lines.append(f"expires_at: {change.get('expires_at', '')}")
    lines.append(f"session_id: {change.get('session_id', '')}")
    lines.append(f"caller: {change.get('caller', '')}")
    self_review = change.get("self_review")
    if isinstance(self_review, dict):
        lines.append("── SELF REVIEW ──")
        lines.append(f"summary: {self_review.get('summary', '')}")
        lines.append(f"rationale: {self_review.get('rationale', '')}")
        risks = self_review.get("risks", [])
        if isinstance(risks, list):
            lines.append(f"risks: {', '.join([str(item) for item in risks])}")
        else:
            lines.append("risks: ")
        lines.append(f"confidence: {self_review.get('confidence', '')}")
    diff = change.get("diff", {})
    lines.append("── DIFF PREVIEW ──")
    lines.append("before:")
    lines.append(str(diff.get("before", "")))
    lines.append("after:")
    lines.append(str(diff.get("after", "")))
    return lines


def run_once(
    request: HeartbeatRequest,
    audit_path: str,
    output_format: str = "text",
    verbose: bool = False,
) -> Tuple[int, str]:
    if output_format == "json":
        request.params = dict(request.params or {})
        request.params["output_format"] = "json"
    request = _maybe_infer_action(request)
    if output_format == "text" and request.action_type in {"REVIEW_WRITE", "REVIEW_BUNDLE"}:
        request.params = dict(request.params or {})
        request.params["output_format"] = "json"
    request = _attach_session_id(request)
    registry = _build_registry()
    try:
        result = run_heartbeat(request, registry, audit_path)
    except Exception as exc:
        payload = error_result(f"Internal error: {exc}")
        return EXIT_INTERNAL, _format_result(payload, as_json=output_format == "json", verbose=verbose)
    payload = result_from_heartbeat(result)
    exit_code = {
        "ALLOW": EXIT_OK,
        "REFUSE": EXIT_POLICY,
        "DEGRADE": EXIT_POLICY,
    }.get(result.decision, EXIT_INTERNAL)
    detail = {"sensitivity": result.sensitivity, "policy": result.policy} if verbose else None
    return exit_code, _format_result(payload, as_json=output_format == "json", verbose=verbose, detail=detail)


def _run_repl(audit_path: str, verbose: bool, output_format: str) -> int:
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
            if output_format == "json":
                request.params = dict(request.params or {})
                request.params["output_format"] = "json"
            if output_format == "text" and request.action_type in {"REVIEW_WRITE", "REVIEW_BUNDLE"}:
                request.params = dict(request.params or {})
                request.params["output_format"] = "json"
            request = _attach_session_id(request)
            try:
                result = run_heartbeat(request, registry, audit_path)
            except Exception as exc:
                payload = error_result(f"Internal error: {exc}")
                print(_format_result(payload, as_json=output_format == "json", verbose=verbose))
                return EXIT_INTERNAL
            payload = result_from_heartbeat(result)
            detail = {"sensitivity": result.sensitivity, "policy": result.policy} if verbose else None
            print(
                _format_result(
                    payload,
                    as_json=output_format == "json",
                    verbose=verbose,
                    detail=detail,
                )
            )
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
    run.add_argument("--format", choices=("text", "json"), default="text")
    run.add_argument("--llm", action="store_true", help="Route input through the LLM planner")
    run.add_argument("--llm-plan-file", default="", help="Load a proposed plan JSON from file")
    run.add_argument("--purpose")
    run.add_argument("--scope")
    run.add_argument("--retention")
    run.add_argument("--consent-id")

    repl = sub.add_parser("repl")
    repl.add_argument("--format", choices=("text", "json"), default="text")
    revoke = sub.add_parser("revoke")
    revoke.add_argument("consent_id")

    args = parser.parse_args(argv)

    if args.cmd == "repl":
        return _run_repl(args.audit_path, args.verbose, args.format)

    if args.cmd == "revoke":
        revoked = revoke_consent(args.consent_id)
        if revoked:
            print(f"revoked: {args.consent_id}")
            return EXIT_OK
        print(f"not found: {args.consent_id}")
        return EXIT_POLICY

    if args.cmd == "run":
        if args.llm:
            plan = None
            if args.llm_plan_file:
                try:
                    with open(args.llm_plan_file, "r", encoding="utf-8") as handle:
                        plan = parse_llm_plan(handle.read())
                except (OSError, ValueError) as exc:
                    payload = error_result(f"Invalid plan file: {exc}")
                    print(_format_result(payload, as_json=True, verbose=args.verbose))
                    return EXIT_MALFORMED
            if args.json_payload:
                request, error = _parse_json_payload(args.json_payload)
                if error:
                    if args.format == "json":
                        payload = error_result(error)
                        print(_format_result(payload, as_json=True, verbose=args.verbose))
                    else:
                        print(error)
                    return EXIT_MALFORMED
                user_input = request.text
                base_request = request
            else:
                consent_provided = any(
                    value is not None
                    for value in (args.purpose, args.scope, args.retention, args.consent_id)
                )
                user_input = args.text
                base_request = HeartbeatRequest(
                    text=user_input,
                    purpose=args.purpose or "user command",
                    scope=args.scope or "local.command",
                    retention=args.retention or "session",
                    consent_id=args.consent_id or "",
                    consent_provided=consent_provided,
                )
            base_request.params = dict(base_request.params or {})
            base_request.params.setdefault("session_id", _session_id())
            registry = _build_registry()
            tools = registry.list_action_info()
            try:
                payload = run_llm_router(
                    user_input=user_input,
                    registry=registry,
                    audit_path=args.audit_path,
                    base_request=base_request,
                    tools=tools,
                    plan=plan,
                )
            except Exception as exc:
                payload = error_result(f"LLM plan error: {exc}")
                print(_format_result(payload, as_json=True, verbose=args.verbose))
                return EXIT_INTERNAL
            print(json.dumps(payload, ensure_ascii=True, indent=2))
            return {
                "ALLOW": EXIT_OK,
                "REFUSE": EXIT_POLICY,
                "DEGRADE": EXIT_POLICY,
            }.get(payload.get("decision", ""), EXIT_INTERNAL)
        if args.json_payload:
            request, error = _parse_json_payload(args.json_payload)
            if error:
                if args.format == "json":
                    payload = error_result(error)
                    print(_format_result(payload, as_json=True, verbose=args.verbose))
                else:
                    print(error)
                return EXIT_MALFORMED
            exit_code, output = run_once(
                request,
                args.audit_path,
                output_format=args.format,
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
            output_format=args.format,
            verbose=args.verbose,
        )
        print(output)
        return exit_code

    return EXIT_INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
