import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
from urllib.parse import urljoin
from urllib.request import urlopen


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_jsonl(path: str, entries: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry, ensure_ascii=True) + "\n")


def redact_value(selector: str, value: str, redaction_rules: List[str]) -> str:
    lowered = selector.lower()
    if "password" in lowered:
        return "<redacted>"
    for rule in redaction_rules:
        if rule.lower() in lowered:
            return "<redacted>"
    return value


def redact_dom(html: str, redaction_rules: List[str]) -> str:
    redacted = re.sub(
        r'(<input[^>]*type=["\']password["\'][^>]*value=["\'])[^"\']*',
        r"\1<redacted>",
        html,
        flags=re.IGNORECASE,
    )
    for rule in redaction_rules:
        pattern = rf'(<input[^>]*name=["\']{re.escape(rule)}["\'][^>]*value=["\'])[^"\']*'
        redacted = re.sub(pattern, r"\1<redacted>", redacted, flags=re.IGNORECASE)
    return redacted


def _detect_stop(dom: str, stop_conditions: List[str], skip_login: bool) -> Tuple[bool, str]:
    for cond in stop_conditions:
        if cond == "LOGIN_REQUIRED":
            if skip_login:
                continue
            if re.search(r'type=["\']password["\']', dom, flags=re.IGNORECASE):
                return True, "LOGIN_REQUIRED"
            if "login-required" in dom.lower():
                return True, "LOGIN_REQUIRED"
        if cond and cond.lower() in dom.lower():
            return True, cond
    return False, ""


def _load_html(url: str) -> str:
    with urlopen(url) as resp:
        return resp.read().decode("utf-8", errors="replace")


ALLOWED_STEP_TYPES = {"NAVIGATE", "CLICK", "FILL", "WAIT", "SCREENSHOT", "SNAPSHOT"}


def validate_flow_spec(flow_spec: Dict[str, Any]) -> List[str]:
    errors = []
    for key in ("flow_id", "name", "domain", "start_url", "steps"):
        if not flow_spec.get(key):
            errors.append(f"missing_{key}")
    for step in flow_spec.get("steps") or []:
        step_type = str(step.get("type", "")).upper()
        if step_type not in ALLOWED_STEP_TYPES:
            errors.append(f"invalid_step_type:{step_type}")
    return errors


def _run_flow_mock(flow_spec: Dict[str, Any]) -> Dict[str, Any]:
    run_id = uuid.uuid4().hex
    runtime_dir = _runtime_dir()
    run_dir = os.path.join(runtime_dir, "automation", "runs", run_id)
    os.makedirs(run_dir, exist_ok=True)
    actions_log: List[Dict[str, Any]] = []
    snapshots: List[str] = []
    screenshots: List[str] = []

    errors = validate_flow_spec(flow_spec)
    if errors:
        _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
        return {
            "run_id": run_id,
            "status": "REFUSED",
            "stop_reason": "INVALID_FLOW",
            "errors": errors,
            "actions_log": actions_log,
            "snapshots": snapshots,
            "screenshots": screenshots,
            "start_url": flow_spec.get("start_url", ""),
        }

    current_url = flow_spec.get("start_url", "")
    dom = ""
    steps = flow_spec.get("steps") or []
    stop_conditions = flow_spec.get("stop_conditions") or []
    redaction_rules = flow_spec.get("redaction_rules") or []
    domain = flow_spec.get("domain") or ""
    session_controls = flow_spec.get("session_controls") or {}
    allow_use = bool(session_controls.get("allow_use"))
    allow_save = bool(session_controls.get("allow_save"))
    ttl_minutes = int(session_controls.get("ttl_minutes") or 60)
    manual_confirm = bool(session_controls.get("manual_confirm"))
    session_active = False
    if allow_use:
        session = load_session(domain)
        if session:
            actions_log.append(
                {"step": 0, "type": "SESSION_INJECT", "timestamp": _now(), "note": "session reused"}
            )
            session_active = True

    for idx, step in enumerate(steps):
        step_type = str(step.get("type", "")).upper()
        selector = step.get("selector") or ""
        value_ref = step.get("value_ref") or ""
        note = str(step.get("note") or "")
        if flow_spec.get("mode") == "READ_ONLY":
            if step_type == "CLICK" and "submit" in (selector + note).lower():
                _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
                return {
                    "run_id": run_id,
                    "status": "STOPPED",
                    "stop_reason": "READ_ONLY_BLOCKED",
                    "actions_log": actions_log,
                    "snapshots": snapshots,
                    "screenshots": screenshots,
                    "start_url": flow_spec.get("start_url", ""),
                }
            if step_type == "FILL" and "password" in selector.lower():
                _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
                return {
                    "run_id": run_id,
                    "status": "STOPPED",
                    "stop_reason": "LOGIN_REQUIRED",
                    "actions_log": actions_log,
                    "snapshots": snapshots,
                    "screenshots": screenshots,
                    "start_url": flow_spec.get("start_url", ""),
                }
        action_entry = {
            "step": idx + 1,
            "type": step_type,
            "selector": selector,
            "timestamp": _now(),
        }
        if step_type == "NAVIGATE":
            current_url = step.get("url") or current_url
            dom = _load_html(current_url)
        elif step_type == "CLICK":
            action_entry["note"] = "click recorded"
        elif step_type == "FILL":
            action_entry["value"] = redact_value(selector, str(value_ref), redaction_rules)
        elif step_type == "WAIT":
            action_entry["note"] = "wait recorded"
        elif step_type == "SNAPSHOT":
            redacted_dom = redact_dom(dom, redaction_rules)
            snap_path = os.path.join(run_dir, f"snapshot_{idx+1}.html")
            with open(snap_path, "w", encoding="utf-8") as f:
                f.write(redacted_dom)
            snapshots.append(snap_path)
        elif step_type == "SCREENSHOT":
            shot_path = os.path.join(run_dir, f"screenshot_{idx+1}.txt")
            with open(shot_path, "w", encoding="utf-8") as f:
                f.write(f"[mock screenshot] {current_url}")
            screenshots.append(shot_path)
        actions_log.append(action_entry)

        if dom:
            hit, reason = _detect_stop(dom, stop_conditions, session_active)
            if hit:
                if reason == "LOGIN_REQUIRED" and manual_confirm:
                    actions_log.append(
                        {
                            "step": idx + 1,
                            "type": "LOGIN_COMPLETED_BY_USER",
                            "timestamp": _now(),
                            "note": domain,
                        }
                    )
                    session_active = True
                    if allow_save:
                        store_session(
                            domain,
                            {"cookies": [{"name": "session"}], "storage": {}},
                            ttl_minutes,
                        )
                else:
                    _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
                    return {
                        "run_id": run_id,
                        "status": "STOPPED",
                        "stop_reason": reason,
                        "actions_log": actions_log,
                        "snapshots": snapshots,
                        "screenshots": screenshots,
                        "start_url": flow_spec.get("start_url", ""),
                        "manual_login_required": reason == "LOGIN_REQUIRED",
                    }

    _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
    return {
        "run_id": run_id,
        "status": "COMPLETED",
        "stop_reason": "",
        "actions_log": actions_log,
        "snapshots": snapshots,
        "screenshots": screenshots,
        "start_url": flow_spec.get("start_url", ""),
        "session_saved": allow_save and session_active,
        "session_used": session_active,
    }


def run_flow(flow_spec: Dict[str, Any]) -> Dict[str, Any]:
    driver = os.environ.get("OMNISYSTEM_AUTOMATION_DRIVER", "mock").lower()
    if driver != "playwright":
        return _run_flow_mock(flow_spec)
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise RuntimeError("Playwright not installed") from exc

    run_id = uuid.uuid4().hex
    runtime_dir = _runtime_dir()
    run_dir = os.path.join(runtime_dir, "automation", "runs", run_id)
    os.makedirs(run_dir, exist_ok=True)
    actions_log: List[Dict[str, Any]] = []
    snapshots: List[str] = []
    screenshots: List[str] = []

    errors = validate_flow_spec(flow_spec)
    if errors:
        _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
        return {
            "run_id": run_id,
            "status": "REFUSED",
            "stop_reason": "INVALID_FLOW",
            "errors": errors,
            "actions_log": actions_log,
            "snapshots": snapshots,
            "screenshots": screenshots,
            "start_url": flow_spec.get("start_url", ""),
        }

    steps = flow_spec.get("steps") or []
    stop_conditions = flow_spec.get("stop_conditions") or []
    redaction_rules = flow_spec.get("redaction_rules") or []
    mode = flow_spec.get("mode", "READ_ONLY")
    domain = flow_spec.get("domain") or ""
    session_controls = flow_spec.get("session_controls") or {}
    allow_use = bool(session_controls.get("allow_use"))
    allow_save = bool(session_controls.get("allow_save"))
    ttl_minutes = int(session_controls.get("ttl_minutes") or 60)
    manual_confirm = bool(session_controls.get("manual_confirm"))
    session_active = False

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        dom = ""
        if allow_use:
            session = load_session(domain)
            if session and session.get("cookies"):
                try:
                    page.context.add_cookies(session.get("cookies"))
                except Exception:
                    pass
                actions_log.append(
                    {"step": 0, "type": "SESSION_INJECT", "timestamp": _now(), "note": "session reused"}
                )
                session_active = True
        for idx, step in enumerate(steps):
            step_type = str(step.get("type", "")).upper()
            selector = step.get("selector") or ""
            value_ref = step.get("value_ref") or ""
            note = str(step.get("note") or "")
            if mode == "READ_ONLY":
                if step_type == "CLICK" and "submit" in (selector + note).lower():
                    _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
                    browser.close()
                    return {
                        "run_id": run_id,
                        "status": "STOPPED",
                        "stop_reason": "READ_ONLY_BLOCKED",
                        "actions_log": actions_log,
                        "snapshots": snapshots,
                        "screenshots": screenshots,
                        "start_url": flow_spec.get("start_url", ""),
                    }
                if step_type == "FILL" and "password" in selector.lower():
                    _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
                    browser.close()
                    return {
                        "run_id": run_id,
                        "status": "STOPPED",
                        "stop_reason": "LOGIN_REQUIRED",
                        "actions_log": actions_log,
                        "snapshots": snapshots,
                        "screenshots": screenshots,
                        "start_url": flow_spec.get("start_url", ""),
                    }

            action_entry = {
                "step": idx + 1,
                "type": step_type,
                "selector": selector,
                "timestamp": _now(),
            }
            if step_type == "NAVIGATE":
                page.goto(step.get("url") or flow_spec.get("start_url"))
            elif step_type == "CLICK":
                page.click(selector)
            elif step_type == "FILL":
                page.fill(selector, str(value_ref))
                action_entry["value"] = redact_value(selector, str(value_ref), redaction_rules)
            elif step_type == "WAIT":
                page.wait_for_selector(selector)
            elif step_type == "SNAPSHOT":
                dom = page.content()
                redacted_dom = redact_dom(dom, redaction_rules)
                snap_path = os.path.join(run_dir, f"snapshot_{idx+1}.html")
                with open(snap_path, "w", encoding="utf-8") as f:
                    f.write(redacted_dom)
                snapshots.append(snap_path)
            elif step_type == "SCREENSHOT":
                shot_path = os.path.join(run_dir, f"screenshot_{idx+1}.png")
                page.screenshot(path=shot_path, full_page=True)
                screenshots.append(shot_path)

            actions_log.append(action_entry)

            dom = page.content()
            hit, reason = _detect_stop(dom, stop_conditions, session_active)
            if hit:
                if reason == "LOGIN_REQUIRED" and manual_confirm:
                    actions_log.append(
                        {
                            "step": idx + 1,
                            "type": "LOGIN_COMPLETED_BY_USER",
                            "timestamp": _now(),
                            "note": domain,
                        }
                    )
                    session_active = True
                    if allow_save:
                        try:
                            cookies = page.context.cookies()
                            store_session(domain, {"cookies": cookies, "storage": {}}, ttl_minutes)
                        except Exception:
                            pass
                else:
                    _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
                    browser.close()
                    return {
                        "run_id": run_id,
                        "status": "STOPPED",
                        "stop_reason": reason,
                        "actions_log": actions_log,
                        "snapshots": snapshots,
                        "screenshots": screenshots,
                        "start_url": flow_spec.get("start_url", ""),
                        "manual_login_required": reason == "LOGIN_REQUIRED",
                    }

        _write_jsonl(os.path.join(run_dir, "actions.jsonl"), actions_log)
        browser.close()
        return {
            "run_id": run_id,
            "status": "COMPLETED",
            "stop_reason": "",
            "actions_log": actions_log,
            "snapshots": snapshots,
            "screenshots": screenshots,
            "start_url": flow_spec.get("start_url", ""),
            "session_saved": allow_save and session_active,
            "session_used": session_active,
        }
from omnisystem.packages.core.identity.session_vault import load_session, store_session
