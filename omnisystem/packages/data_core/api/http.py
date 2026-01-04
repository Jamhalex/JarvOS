import json
import os
import ssl
import subprocess
import shutil
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.data_access.audit import delete_audit_entry, list_audit_entries, list_consents
from omnisystem.packages.core.data_access.data_core import (
    get_memory_entry,
    get_record,
    list_features,
    list_memory_entries,
    list_records,
    append_memory_entry,
)
from omnisystem.packages.core.crypto.crypto import load_required_key
from omnisystem.packages.core.data_access.guard import load_core_access_token
from omnisystem.packages.core.experiments.frankenstein import log_experiment_flags
from omnisystem.packages.core.airlock.engine import (
    approve_action_plan,
    cancel_action_plan,
    create_action_plan,
    execute_action_plan,
    list_action_plans,
    preview_action_plan,
)
from omnisystem.packages.core.airlock.store import get_plan
from omnisystem.packages.core.connectors.http import redact_body, redact_headers
from omnisystem.packages.core.consent_audit import (
    create_consent,
    get_consent,
    is_consent_valid,
    log_audit,
    revoke_consent,
)
from omnisystem.packages.core.dsar.store import get_case, list_cases
from omnisystem.packages.core.policy.allowlist import is_allowed
from omnisystem.packages.core.identity.session_vault import (
    get_preferences as get_session_preferences,
    list_sessions,
    revoke_session,
    set_preferences as set_session_preferences,
)
from omnisystem.packages.core.policy.packs.loader import (
    diff_from_default,
    load_active_pack,
    set_active_pack,
)
from omnisystem.packages.core.reputation.store import delete_site, get_site, list_sites, upsert_site
from omnisystem.packages.core.modes.state import get_mode, set_mode
from omnisystem.packages.core.kernel.action_gate import evaluate_action
from omnisystem.packages.core.kernel.state_machine import StateMachine
from omnisystem.packages.core.kernel.names import (
    CORE,
    PRODUCT,
    STORAGE,
    add_system_component,
    component_from_payload,
)
from omnisystem.packages.core.policy.recommendations import generate_recommendations
from omnisystem.packages.jarvos.twin.builder import build_twin
from omnisystem.packages.jarvos.actions import (
    export_audit_log,
    export_data_core_manifest,
    generate_dsar_template_file,
)
from omnisystem.packages.core.immune.countermeasures import propose_countermeasures
from omnisystem.packages.core.immune.state import load_state
from omnisystem.packages.core.immune.store import (
    add_intervention,
    get_intervention,
    list_interventions,
    update_intervention,
)
from omnisystem.packages.core.immune.triggers import evaluate_triggers
from omnisystem.packages.jarvos.memory.analysis import analyze_timeline, reconstruct_memory
from omnisystem.packages.jarvos.config import jarvos_mode
from omnisystem.packages.jarvos.contracts import ActionRequest, QueryRequest
from omnisystem.packages.jarvos.engine import respond


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _list_audit() -> list:
    return list_audit_entries(caller="core_api")


def _list_consents() -> list:
    return list_consents(caller="core_api")


def _list_items(filters: dict) -> list:
    records = list_records(filters, caller="core_api")
    items = []
    for record in records:
        items.append(
            {
                "record_id": record.get("record_id"),
                "event_type": record.get("event_type"),
                "source": record.get("source"),
                "timestamp": record.get("timestamp"),
                "provenance": record.get("provenance"),
                "owner_claim": record.get("owner_claim"),
            }
        )
    return items


def _search_items(query: str) -> list:
    items = _list_items({"type": None, "source": None})
    if not query:
        return items
    out = []
    for item in items:
        blob = json.dumps(item).lower()
        if query.lower() in blob:
            out.append(item)
    return out


def _get_item(record_id: str) -> dict:
    return get_record(record_id, caller="core_api")


def _static_root() -> str:
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    candidates = [
        os.path.join(base, "ui", "dashboard"),
        os.path.join(base, "packages", "ui", "dashboard"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return candidates[-1]


def _ollama_command() -> str:
    return os.environ.get("OMNISYSTEM_OLLAMA_COMMAND", "ollama")


def _ollama_available() -> bool:
    return shutil.which(_ollama_command()) is not None


def _ollama_process_running() -> bool:
    try:
        result = subprocess.run(
            ["pgrep", "-f", "ollama"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return result.returncode == 0
    except Exception:
        return False


def _ollama_list_models() -> list:
    if not _ollama_available():
        return []
    try:
        result = subprocess.run(
            [_ollama_command(), "list"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if result.returncode != 0:
            return []
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if len(lines) <= 1:
            return []
        # Skip header row.
        models = []
        for line in lines[1:]:
            parts = line.split()
            if parts:
                models.append(parts[0])
        return models
    except Exception:
        return []


def _version() -> str:
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    path = os.path.join(root, "VERSION")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return "unknown"


def _state_message(state: str) -> str:
    messages = {
        "INIT": "System initialized, awaiting authority confirmation.",
        "AUTHORITY_CONFIRMED": "Authority confirmed; limits pending.",
        "LIMITS_DEFINED": "Limits defined; awaiting relation mode.",
        "RELATION_MODE_SET": "Relation mode set; minimal core available.",
        "MINIMAL_CORE_ACTIVE": "Minimal core active.",
        "OPERATIONAL": "Operational within agreed limits.",
        "PAUSED": "System paused by human decision.",
        "REVOKED": "Consent revoked; system locked.",
        "ERROR_SAFE": "Safety mode active due to inconsistency.",
    }
    return messages.get(state, "State unavailable.")


def _status_payload(machine: StateMachine) -> dict:
    try:
        status = machine.get_system_status()
    except PermissionError:
        return {
            "state": "RESTRICTED",
            "message": "Access restricted by policy.",
            "safety": "ATTENTION",
            "pending_effects_count": 0,
            "pending_effects_sample": [],
            "operational_truth": {"doing": [], "not_doing": [], "cannot_do": []},
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "version": _version(),
            "policy": {"memory": "restricted", "automation": "restricted", "external_models": "restricted"},
        }
    state = status.get("current_state", "UNKNOWN")
    pending = status.get("pending_effects", [])
    safety = "ATTENTION" if state in ("ERROR_SAFE", "REVOKED") else "OK"
    policy = {"memory": "unknown", "automation": "unknown", "external_models": "unknown"}
    try:
        machine.policy_gate.enforce_read(state, "limits_policy")
        limits = (machine.snapshot.get("context") or {}).get("limits") or {}
        policy["memory"] = str(limits.get("memory_policy", "unknown"))
        policy["automation"] = str(limits.get("automation_policy", "unknown"))
        policy["external_models"] = str(limits.get("external_models_policy", "unknown"))
    except PermissionError:
        policy = {"memory": "restricted", "automation": "restricted", "external_models": "restricted"}
    definition = (machine.policy_gate.state_definitions or {}).get(state, {})
    operational_truth = {
        "doing": sorted(definition.get("allowed_actions") or []),
        "not_doing": sorted(definition.get("denied_actions") or []),
        "cannot_do": [],
    }
    return {
        "state": state,
        "message": _state_message(state),
        "safety": safety,
        "pending_effects_count": len(pending),
        "pending_effects_sample": pending[:5],
        "operational_truth": operational_truth,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": _version(),
        "policy": policy,
    }


def _audit_payload(machine: StateMachine, limit: int) -> list:
    try:
        entries = machine.get_audit_tail(limit)
    except PermissionError:
        return []
    out = []
    for entry in entries:
        data_used = entry.get("data_used") or {}
        actor = data_used.get("actor") or {}
        payload = {
                "event_id": data_used.get("event_id") or entry.get("entry_id"),
                "type": entry.get("what"),
                "decision": entry.get("decision"),
                "actor_type": actor.get("actor_type") or data_used.get("actor_type") or "unknown",
                "actor_id": actor.get("actor_id") or data_used.get("actor_id") or "unknown",
                "state_from": data_used.get("previous_state") or "",
                "state_to": data_used.get("next_state") or "",
                "reason": entry.get("why") or "",
                "timestamp": entry.get("timestamp") or entry.get("metadata", {}).get("timestamp") or "",
        }
        component = entry.get("component") or component_from_payload(entry.get("metadata")) or component_from_payload(data_used)
        payload["system"] = PRODUCT
        if component:
            payload["component"] = component
        out.append(payload)
    return out


def _effects_payload(machine: StateMachine, limit: int) -> dict:
    try:
        effects = machine.get_pending_effects()
    except PermissionError:
        return {"pending": [], "committed": [], "failed": []}
    pending = [effect for effect in effects if effect.get("status") == "pending"]
    committed = [effect for effect in effects if effect.get("status") == "success"]
    failed = [effect for effect in effects if effect.get("status") == "failed"]
    return {
        "pending": pending[:limit],
        "committed": committed[:limit],
        "failed": failed[:limit],
    }


class DashboardHandler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict, component: str = STORAGE):
        if isinstance(obj, dict):
            add_system_component(obj, component)
        body = json.dumps(obj, ensure_ascii=True).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _text(self, code: int, body: str, content_type: str = "text/plain"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _require_local(self) -> bool:
        host = self.client_address[0]
        if host not in ("127.0.0.1", "::1"):
            log_audit(
                what="API_ACCESS",
                why="Rejected non-localhost connection",
                data_used={"host": host, "path": self.path},
                decision="REFUSE",
                confidence=1.0,
            )
            self._json(403, {"error": "Localhost only"})
            return False
        if not isinstance(self.request, ssl.SSLSocket):
            log_audit(
                what="API_ACCESS",
                why="Rejected non-TLS connection",
                data_used={"host": host, "path": self.path},
                decision="REFUSE",
                confidence=1.0,
            )
            self._json(403, {"error": "TLS required"})
            return False
        return True

    def _serve_static(self, rel_path: str):
        root = _static_root()
        path = os.path.join(root, rel_path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if not os.path.exists(path):
            return self._text(404, "Not found")
        if path.endswith(".html"):
            content_type = "text/html"
        elif path.endswith(".css"):
            content_type = "text/css"
        elif path.endswith(".js"):
            content_type = "application/javascript"
        else:
            content_type = "application/octet-stream"
        with open(path, "r", encoding="utf-8") as f:
            body = f.read()
        return self._text(200, body, content_type)

    def do_GET(self):
        if not self._require_local():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/" or parsed.path.startswith("/ui"):
            rel = parsed.path.lstrip("/") or "index.html"
            return self._serve_static(rel)
        if parsed.path == "/status":
            return self._serve_static("status.html")

        if parsed.path == "/health":
            return self._json(200, {"ok": True})

        if parsed.path == "/api/status":
            machine = StateMachine(access_token=load_core_access_token(), caller="core_api")
            return self._json(200, _status_payload(machine))

        if parsed.path == "/api/audit":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", ["20"])[0])
            machine = StateMachine(access_token=load_core_access_token(), caller="core_api")
            return self._json(200, _audit_payload(machine, limit))

        if parsed.path == "/api/effects":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", ["20"])[0])
            machine = StateMachine(access_token=load_core_access_token(), caller="core_api")
            return self._json(200, _effects_payload(machine, limit))

        if parsed.path == "/audit":
            return self._json(200, {"entries": _list_audit()})

        if parsed.path == "/consents":
            try:
                return self._json(200, {"ok": True, "consents": _list_consents()})
            except Exception as exc:
                return self._json(
                    200, {"ok": False, "error": str(exc), "where": "consents.list"}
                )

        if parsed.path == "/jarvos/status":
            return self._json(
                200,
                {
                    "mode": jarvos_mode(),
                    "last_activity": getattr(self.server, "jarvos_last_activity", None),
                    "runtime": _runtime_dir(),
                },
                component=CORE,
            )

        if parsed.path == "/models/status":
            try:
                available = _ollama_available()
                running = _ollama_process_running() if available else False
                models = _ollama_list_models() if running else []
                return self._json(
                    200,
                    {
                        "ok": True,
                        "ollama": {
                            "available": available,
                            "running": running,
                            "command": _ollama_command(),
                            "models": models,
                        },
                    },
                )
            except Exception as exc:
                return self._json(
                    200,
                    {
                        "ok": False,
                        "ollama": {
                            "available": _ollama_available(),
                            "running": False,
                            "command": _ollama_command(),
                        },
                        "error": str(exc),
                    },
                )

        if parsed.path == "/agent/decisions":
            entries = _list_audit()
            decisions = []
            for entry in entries[-200:]:
                what = str(entry.get("what", ""))
                if any(
                    token in what
                    for token in (
                        "COOKIE_BANNER_PRESENTED",
                        "TOS_PRESENTED",
                        "PRIVACY_PRESENTED",
                        "COOKIE_ACCEPTED",
                    )
                ):
                    decisions.append(entry)
            return self._json(200, {"decisions": decisions[-50:]})

        if parsed.path == "/data-core/items":
            qs = parse_qs(parsed.query)
            filters = {
                "type": qs.get("type", [None])[0],
                "source": qs.get("source", [None])[0],
            }
            return self._json(200, {"items": _list_items(filters)})

        if parsed.path == "/data-core/search":
            qs = parse_qs(parsed.query)
            query = qs.get("q", [""])[0]
            return self._json(200, {"items": _search_items(query)})

        if parsed.path.startswith("/data-core/items/"):
            record_id = parsed.path.split("/")[-1]
            item = _get_item(record_id)
            if not item:
                return self._json(404, {"error": "Not found"})
            return self._json(200, {"item": item})

        if parsed.path == "/dsar/cases":
            return self._json(200, {"cases": list_cases()})

        if parsed.path.startswith("/dsar/cases/"):
            case_id = parsed.path.split("/")[-1]
            case = get_case(case_id)
            if not case:
                return self._json(404, {"error": "Not found"})
            return self._json(200, {"case": case})

        if parsed.path == "/sessions":
            return self._json(
                200, {"sessions": list_sessions(), "preferences": get_session_preferences()}
            )

        if parsed.path == "/policy/active":
            pack = load_active_pack()
            return self._json(200, {"pack": pack, "diff": diff_from_default(pack)})

        if parsed.path == "/reputation/sites":
            return self._json(200, {"sites": list_sites()})

        if parsed.path.startswith("/reputation/sites/"):
            domain = parsed.path.split("/")[-1]
            site = get_site(domain)
            if not site:
                return self._json(404, {"error": "Not found"})
            return self._json(200, {"site": site})

        if parsed.path == "/twin/status":
            features = list_features(caller="core_api")
            last = features[-1]["computed_at"] if features else None
            return self._json(200, {"last_built_at": last, "feature_count": len(features)})

        if parsed.path == "/twin/features":
            qs = parse_qs(parsed.query)
            consent_id = qs.get("consent_id", [""])[0]
            if consent_id and not is_consent_valid(consent_id):
                return self._json(403, {"error": "Invalid consent"})
            if consent_id:
                consent = get_consent(consent_id)
                if "twin.view" not in str(consent.get("scope", "")).lower():
                    return self._json(403, {"error": "Missing twin.view scope"})
            subject_id = qs.get("subject_id", [""])[0]
            features = list_features(subject_id, caller="core_api")
            audit_id = log_audit(
                what="twin_view",
                why="Twin features viewed",
                data_used={"feature_count": len(features)},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"features": features, "audit_id": audit_id})

        if parsed.path == "/twin/insights":
            qs = parse_qs(parsed.query)
            consent_id = qs.get("consent_id", [""])[0]
            if consent_id and not is_consent_valid(consent_id):
                return self._json(403, {"error": "Invalid consent"})
            if consent_id:
                consent = get_consent(consent_id)
                if "twin.view" not in str(consent.get("scope", "")).lower():
                    return self._json(403, {"error": "Missing twin.view scope"})
            subject_id = qs.get("subject_id", [""])[0]
            features = list_features(subject_id, caller="core_api")
            insights = []
            sources = []
            for feature in features:
                if feature.get("feature_type") == "ROUTINE":
                    insights.append(
                        {
                            "message": f"Top domains: {feature['value'].get('top_domains')}",
                            "sources": feature.get("sources") or [],
                        }
                    )
                if feature.get("feature_type") == "TRACKING_SPIKE":
                    insights.append(
                        {
                            "message": "Tracking spike detected in recent activity.",
                            "sources": feature.get("sources") or [],
                        }
                    )
                if feature.get("feature_type") == "RETENTION_RISK":
                    insights.append(
                        {
                            "message": "Retention risk detected (long retention claims).",
                            "sources": feature.get("sources") or [],
                        }
                    )
                sources.extend(feature.get("sources") or [])
            audit_id = log_audit(
                what="twin_view",
                why="Twin insights viewed",
                data_used={"sources": list(set(sources))},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"insights": insights, "audit_id": audit_id})

        if parsed.path == "/memory/log":
            qs = parse_qs(parsed.query)
            consent_id = qs.get("consent_id", [""])[0]
            if consent_id and not is_consent_valid(consent_id):
                return self._json(403, {"error": "Invalid consent"})
            if consent_id:
                consent = get_consent(consent_id)
                if "memory.view" not in str(consent.get("scope", "")).lower():
                    return self._json(403, {"error": "Missing memory.view scope"})
            limit = int(qs.get("limit", ["100"])[0])
            entries = list_memory_entries(limit=limit, caller="core_api")
            audit_id = log_audit(
                what="memory_view",
                why="Memory log viewed",
                data_used={"count": len(entries)},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"entries": entries, "audit_id": audit_id})

        if parsed.path.startswith("/memory/log/"):
            memory_id = parsed.path.split("/")[-1]
            entry = get_memory_entry(memory_id, caller="core_api")
            if not entry:
                return self._json(404, {"error": "Not found"})
            audit_id = log_audit(
                what="memory_view",
                why="Memory entry viewed",
                data_used={"memory_id": memory_id},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"entry": entry, "audit_id": audit_id})

        if parsed.path == "/twin/recommendations":
            qs = parse_qs(parsed.query)
            consent_id = qs.get("consent_id", [""])[0]
            if consent_id and not is_consent_valid(consent_id):
                return self._json(403, {"error": "Invalid consent"})
            if consent_id:
                consent = get_consent(consent_id)
                if "twin.view" not in str(consent.get("scope", "")).lower():
                    return self._json(403, {"error": "Missing twin.view scope"})
            subject_id = qs.get("subject_id", [""])[0]
            features = list_features(subject_id, caller="core_api")
            recs = generate_recommendations(features)
            audit_id = log_audit(
                what="twin_view",
                why="Twin recommendations viewed",
                data_used={"recommendations": [r.get("type") for r in recs]},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"recommendations": recs, "audit_id": audit_id})

        if parsed.path == "/mode":
            return self._json(200, {"mode": get_mode()})

        if parsed.path == "/immune/interventions":
            qs = parse_qs(parsed.query)
            subject_id = qs.get("subject_id", [""])[0]
            return self._json(200, {"interventions": list_interventions(subject_id)})

        if parsed.path == "/immune/state":
            return self._json(200, {"state": load_state()})

        if parsed.path == "/airlock/plans":
            try:
                qs = parse_qs(parsed.query)
                status = qs.get("status", [""])[0]
                payload = list_action_plans()
                plans = payload.get("plans", [])
                if status:
                    plans = [plan for plan in plans if plan.get("status") == status]
                return self._json(200, {"ok": True, "plans": plans})
            except Exception as exc:
                return self._json(
                    200, {"ok": False, "error": str(exc), "where": "airlock.plans"}
                )

        if parsed.path.startswith("/airlock/plan/"):
            plan_id = parsed.path.split("/")[-1]
            plan = get_plan(plan_id)
            if not plan:
                return self._json(404, {"error": "Not found"})
            preview = {}
            target = plan.get("target") or {}
            if str(target.get("kind", "")).lower() == "http":
                method = str(target.get("method", "POST"))
                url = str(target.get("url", ""))
                payload = plan.get("payload") or {}
                headers = payload.get("headers") or {}
                body = payload.get("body")
                preview = {
                    "allowlisted": is_allowed(method, url),
                    "request": {
                        "method": method,
                        "url": url,
                        "headers": redact_headers(headers),
                        "body": redact_body(body),
                    },
                }
            if str(target.get("kind", "")).lower() == "automation":
                payload = plan.get("payload") or {}
                flow_spec = payload.get("flow_spec") or {}
                start_url = str(flow_spec.get("start_url", ""))
                blocked = []
                if start_url and not is_allowed("GET", start_url):
                    blocked.append(start_url)
                for step in flow_spec.get("steps") or []:
                    if str(step.get("type", "")).upper() == "NAVIGATE":
                        url = str(step.get("url") or "")
                        if url and not is_allowed("GET", url):
                            blocked.append(url)
                preview = {
                    "allowlisted": len(blocked) == 0,
                    "blocked_urls": blocked,
                    "flow_id": flow_spec.get("flow_id"),
                    "mode": flow_spec.get("mode"),
                    "steps": flow_spec.get("steps"),
                }
            return self._json(200, {"plan": plan, "preview": preview})

        return self._json(404, {"error": "Not found"})

    def do_POST(self):
        if not self._require_local():
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self._json(405, {"error": "Method not allowed"})

        if parsed.path == "/agent/submit-event":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            result = handle_event(data)
            return self._json(200, result)

        if parsed.path == "/memory/log":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            if not isinstance(data, dict):
                return self._json(400, {"error": "Invalid payload"})
            try:
                memory_id = append_memory_entry(data, caller="core_api")
            except Exception as exc:
                audit_id = log_audit(
                    what="memory_log_write_failed",
                    why="Failed to append memory entry",
                    data_used={"error": str(exc)},
                    decision="REFUSE",
                    confidence=0.0,
                )
                return self._json(
                    500,
                    {"ok": False, "error": str(exc), "where": "/memory/log", "audit_id": audit_id},
                )
            return self._json(200, {"ok": True, "memory_id": memory_id, "entry_id": memory_id})

        if parsed.path == "/jarvos/query":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            query_text = str(data.get("text", ""))
            source = str(data.get("source", ""))
            response = respond(QueryRequest(query=query_text, context={"source": source}))
            self.server.jarvos_last_activity = response.audit_id
            return self._json(
                200,
                {
                    "answer": response.answer,
                    "used_item_ids": response.item_ids,
                    "audit_id": response.audit_id,
                    "confidence": response.confidence,
                    "uncertainty": response.uncertainty,
                },
                component=CORE,
            )

        if parsed.path == "/jarvos/action":
            if jarvos_mode() != "ACTIONS_ENABLED":
                return self._json(403, {"error": "JarvOS actions disabled"})
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            action = ActionRequest(
                action_type=str(data.get("action_type", "")),
                params=data.get("params") or {},
                purpose=str(data.get("purpose", "")),
                scope=str(data.get("scope", "")),
                retention=str(data.get("retention", "")),
                confidence=float(data.get("confidence") or 0.0),
                consent_id=str(data.get("consent_id", "")),
            )
            action_type = action.action_type
            if action_type == "EXPORT_AUDIT_LOG":
                result = export_audit_log(action, action.params.get("out", ""))
            elif action_type == "EXPORT_DATA_CORE_MANIFEST":
                result = export_data_core_manifest(action, action.params.get("out", ""))
            elif action_type == "GENERATE_DSAR_TEMPLATE":
                result = generate_dsar_template_file(
                    action, action.params.get("case_id", ""), action.params.get("out", "")
                )
            else:
                return self._json(400, {"error": "Unknown action_type"})
            self.server.jarvos_last_activity = result.audit_id
            return self._json(
                200,
                {
                    "decision": result.decision,
                    "explanation": result.explanation,
                    "audit_id": result.audit_id,
                },
                component=CORE,
            )

        if parsed.path == "/airlock/plan":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            created_by = str(data.get("created_by", "agent_smith"))
            action_type = str(data.get("action_type", ""))
            result = create_action_plan(
                created_by=created_by,
                action_type=action_type,
                purpose=str(data.get("purpose", "")),
                scopes=data.get("scopes") or [],
                retention=str(data.get("retention", "")),
                confidence=float(data.get("confidence") or 0.0),
                target=data.get("target") or {},
                payload=data.get("payload") or {},
                consent_id=str(data.get("consent_id", "")),
                capability_id=data.get("capability_id"),
            )
            return self._json(200, result)

        if parsed.path == "/consents":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            purpose = str(data.get("purpose", ""))
            scope = str(data.get("scope", ""))
            retention = str(data.get("retention", ""))
            source = str(data.get("source", "ui"))
            if not purpose or not scope or not retention:
                return self._json(400, {"error": "Missing purpose/scope/retention"})
            try:
                consent_id = create_consent(purpose, scope, retention, source)
                audit_id = log_audit(
                    what="consent_create",
                    why="Consent created via API",
                    data_used={"scope": scope, "purpose": purpose, "retention": retention},
                    decision="ALLOW",
                    confidence=1.0,
                )
                return self._json(200, {"ok": True, "consent_id": consent_id, "audit_id": audit_id})
            except Exception as exc:
                audit_id = log_audit(
                    what="consent_create_failed",
                    why="Consent create failed",
                    data_used={"error": str(exc)},
                    decision="REFUSE",
                    confidence=0.0,
                )
                return self._json(
                    500, {"ok": False, "error": str(exc), "audit_id": audit_id}
                )

        if parsed.path.startswith("/airlock/plan/") and parsed.path.endswith("/preview"):
            plan_id = parsed.path.split("/")[-2]
            result = preview_action_plan(plan_id)
            return self._json(200, result)

        if parsed.path.startswith("/airlock/plan/") and parsed.path.endswith("/approve"):
            plan_id = parsed.path.split("/")[-2]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            result = approve_action_plan(
                plan_id=plan_id,
                approval_token=str(data.get("approval_token", "")),
                actor_role="user",
                consent_id=str(data.get("consent_id", "")),
            )
            return self._json(200, result)

        if parsed.path.startswith("/airlock/plan/") and parsed.path.endswith("/execute"):
            plan_id = parsed.path.split("/")[-2]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            result = execute_action_plan(plan_id=plan_id, actor_role=str(data.get("actor_role", "user")))
            return self._json(200, result)

        if parsed.path.startswith("/airlock/plan/") and parsed.path.endswith("/cancel"):
            plan_id = parsed.path.split("/")[-2]
            result = cancel_action_plan(plan_id)
            return self._json(200, result)

        if parsed.path == "/models/ollama/start":
            try:
                if not _ollama_available():
                    return self._json(200, {"ok": False, "error": "Ollama command not found"})
                proc = subprocess.Popen(
                    [_ollama_command(), "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return self._json(200, {"ok": True, "pid": proc.pid})
            except Exception as exc:
                return self._json(200, {"ok": False, "error": str(exc)})

        if parsed.path == "/models/ollama/stop":
            try:
                if not _ollama_available():
                    return self._json(200, {"ok": False, "error": "Ollama command not found"})
                result = subprocess.run(
                    [_ollama_command(), "stop"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                return self._json(
                    200,
                    {
                        "ok": result.returncode == 0,
                        "output": (result.stdout or "").strip(),
                        "error": (result.stderr or "").strip(),
                    },
                )
            except Exception as exc:
                return self._json(200, {"ok": False, "error": str(exc)})

        if parsed.path == "/models/ollama/restart":
            try:
                if not _ollama_available():
                    return self._json(200, {"ok": False, "error": "Ollama command not found"})
                subprocess.run(
                    [_ollama_command(), "stop"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                proc = subprocess.Popen(
                    [_ollama_command(), "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return self._json(200, {"ok": True, "pid": proc.pid})
            except Exception as exc:
                return self._json(200, {"ok": False, "error": str(exc)})

        if parsed.path == "/models/ollama/pull":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            model = str(data.get("model", "")).strip()
            if not model:
                return self._json(400, {"error": "Missing model"})
            try:
                if not _ollama_available():
                    return self._json(200, {"ok": False, "error": "Ollama command not found"})
                result = subprocess.run(
                    [_ollama_command(), "pull", model],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                return self._json(
                    200,
                    {
                        "ok": result.returncode == 0,
                        "output": (result.stdout or "").strip(),
                        "error": (result.stderr or "").strip(),
                    },
                )
            except Exception as exc:
                return self._json(200, {"ok": False, "error": str(exc)})

        if parsed.path.startswith("/consents/") and parsed.path.endswith("/revoke"):
            consent_id = parsed.path.split("/")[-2]
            ok = revoke_consent(consent_id)
            if not ok:
                return self._json(404, {"error": "Consent not found"})
            return self._json(200, {"ok": True, "consent_id": consent_id})

        if parsed.path == "/sessions/preferences":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            prefs = set_session_preferences(int(data.get("allow_reuse_minutes") or 0))
            return self._json(200, {"preferences": prefs})

        if parsed.path == "/policy/active":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            name = str(data.get("name") or "")
            if not name:
                return self._json(400, {"error": "Missing name"})
            pack = set_active_pack(name)
            return self._json(200, {"pack": pack, "diff": diff_from_default(pack)})

        if parsed.path == "/twin/build":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            consent_id = str(data.get("consent_id", ""))
            if not consent_id or not is_consent_valid(consent_id):
                audit_id = log_audit(
                    what="twin_build",
                    why="Missing or invalid consent",
                    data_used={"consent_id": consent_id},
                    decision="REFUSE",
                    confidence=1.0,
                )
                return self._json(403, {"error": "Invalid consent", "audit_id": audit_id})
            consent = get_consent(consent_id)
            if "twin.build" not in str(consent.get("scope", "")).lower():
                audit_id = log_audit(
                    what="twin_build",
                    why="Missing twin.build scope",
                    data_used={"consent_id": consent_id},
                    decision="REFUSE",
                    confidence=1.0,
                )
                return self._json(403, {"error": "Missing twin.build scope", "audit_id": audit_id})
            subject_id = str(data.get("subject_id", "miami"))
            window_days = int(data.get("window_days") or 30)
            exclusions = data.get("exclusions") or None
            report = build_twin(subject_id, window_days, exclusions)
            audit_id = log_audit(
                what="twin_build",
                why="Twin build completed",
                data_used={"sources": report.get("sources") or [], "features": [f.get("feature_type") for f in report.get("features") or []]},
                decision="ALLOW",
                confidence=1.0,
            )
            report["audit_id"] = audit_id
            return self._json(200, report)

        if parsed.path == "/memory/analyze":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            consent_id = str(data.get("consent_id") or "")
            if not consent_id or not is_consent_valid(consent_id):
                return self._json(403, {"error": "Invalid consent"})
            consent = get_consent(consent_id)
            if "memory.analyze" not in str(consent.get("scope", "")).lower():
                return self._json(403, {"error": "Missing memory.analyze scope"})
            window_days = int(data.get("window_days") or 30)
            result = analyze_timeline(window_days)
            audit_id = log_audit(
                what="memory_analyze",
                why="Memory timeline analyzed",
                data_used={"window_days": window_days},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"analysis": result, "audit_id": audit_id})

        if parsed.path == "/memory/reconstruct":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            consent_id = str(data.get("consent_id") or "")
            if not consent_id or not is_consent_valid(consent_id):
                return self._json(403, {"error": "Invalid consent"})
            consent = get_consent(consent_id)
            if "memory.reconstruct" not in str(consent.get("scope", "")).lower():
                return self._json(403, {"error": "Missing memory.reconstruct scope"})
            memory_id = str(data.get("memory_id") or "")
            result = reconstruct_memory(memory_id)
            audit_id = log_audit(
                what="memory_reconstruct",
                why="Memory reconstructed",
                data_used={"memory_id": memory_id, "supporting": result.get("supporting_memories")},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"reconstruction": result, "audit_id": audit_id})

        if parsed.path == "/mode":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            mode = str(data.get("mode") or "")
            consent_id = str(data.get("consent_id") or "")
            action = {
                "action_type": "SET_MODE",
                "params": {"mode": mode},
                "purpose": "set operating mode",
                "scope": "system.mode.set",
                "retention": "1d",
                "confidence": float(data.get("confidence") or 1.0),
                "consent_id": consent_id,
            }
            gate = evaluate_action(action_request=action, actor_role="user")
            if gate["decision"] != "ALLOW":
                return self._json(403, {"error": gate["reason"], "audit_id": gate["audit_id"]})
            set_mode(mode, actor="user")
            return self._json(200, {"ok": True, "mode": mode})

        if parsed.path == "/immune/evaluate":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            try:
                os.makedirs(_runtime_dir(), exist_ok=True)
                subject_id = str(data.get("subject_id") or "miami")
                features = list_features(subject_id, caller="core_api")
                interventions = evaluate_triggers(features, list_sites(), load_active_pack(), subject_id)
                created = []
                for item in interventions:
                    item["suggested_actions"] = propose_countermeasures(item)
                    try:
                        saved = add_intervention(item)
                    except Exception:
                        continue
                    created.append(saved)
                    record = {
                        "record_id": "",
                        "event_id": f"immune_{saved.get('intervention_id')}",
                        "event_type": "IMMUNE_INTERVENTION",
                        "timestamp": saved.get("created_at"),
                        "source": "immune_engine",
                        "purpose": "attention immune intervention",
                        "scope": "immune",
                        "retention": "30d",
                        "confidence": 0.7,
                        "payload": {
                            "trigger_type": saved.get("trigger_type"),
                            "domain": saved.get("domain"),
                            "evidence": saved.get("evidence"),
                            "suggested_actions": saved.get("suggested_actions"),
                        },
                    }
                    try:
                        store_record(record)
                        log_audit(
                            what="immune_intervention_suggested",
                            why=saved.get("trigger_type"),
                            data_used={
                                "feature_ids": saved.get("evidence", {}).get("feature_ids"),
                                "item_ids": saved.get("evidence", {}).get("item_ids"),
                            },
                            decision="ALLOW",
                            confidence=0.7,
                        )
                    except Exception:
                        pass
                return self._json(200, {"interventions": created})
            except Exception as exc:
                audit_id = log_audit(
                    what="immune_evaluate_failed",
                    why="Exception during immune evaluate",
                    data_used={"error": str(exc)},
                    decision="REFUSE",
                    confidence=0.0,
                )
                return self._json(
                    500,
                    {"ok": False, "error": str(exc), "where": "/immune/evaluate", "audit_id": audit_id},
                )

        if parsed.path.startswith("/immune/interventions/") and parsed.path.endswith("/override"):
            intervention_id = parsed.path.split("/")[-2]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            note = str(data.get("acknowledgement") or "")
            updated = update_intervention(
                intervention_id, {"status": "OVERRIDDEN", "override_note": note}
            )
            log_audit(
                what="immune_intervention_overridden",
                why="User override",
                data_used={"intervention_id": intervention_id},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"intervention": updated})

        if parsed.path.startswith("/immune/interventions/") and parsed.path.endswith("/snooze"):
            intervention_id = parsed.path.split("/")[-2]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            expires_at = str(data.get("expires_at") or "")
            updated = update_intervention(
                intervention_id, {"status": "EXPIRED", "expires_at": expires_at}
            )
            log_audit(
                what="immune_intervention_snoozed",
                why="User snoozed",
                data_used={"intervention_id": intervention_id, "expires_at": expires_at},
                decision="ALLOW",
                confidence=1.0,
            )
            return self._json(200, {"intervention": updated})

        if parsed.path.startswith("/immune/interventions/") and parsed.path.endswith("/apply"):
            intervention_id = parsed.path.split("/")[-2]
            intervention = get_intervention(intervention_id)
            if not intervention:
                return self._json(404, {"error": "Not found"})
            action = (intervention.get("suggested_actions") or [{}])[0]
            result = create_action_plan(
                created_by="agent_smith",
                action_type="APPLY_COUNTERMEASURE",
                purpose="apply immune countermeasure",
                scopes=["immune.apply"],
                retention="1d",
                confidence=0.9,
                target={"kind": "immune"},
                payload={
                    "intervention_id": intervention_id,
                    "action": action,
                    "domain": intervention.get("domain"),
                },
                capability_id="immune.apply",
            )
            return self._json(200, result)

        if parsed.path.startswith("/reputation/sites/"):
            domain = parsed.path.split("/")[-1]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
            updates = {}
            if "trust_tier" in data:
                updates["trust_tier"] = str(data.get("trust_tier", "UNKNOWN")).upper()
            if "notes" in data:
                updates["notes"] = str(data.get("notes", ""))
            site = upsert_site(domain, updates)
            return self._json(200, {"site": site})

        return self._json(404, {"error": "Not found"})

    def do_PUT(self):
        if not self._require_local():
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self._json(405, {"error": "Method not allowed"})
        return self._json(404, {"error": "Not found"})

    def do_DELETE(self):
        if not self._require_local():
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self._json(405, {"error": "Method not allowed"})
        if parsed.path.startswith("/audit/"):
            entry_id = parsed.path.split("/")[-1]
            entries = _list_audit()
            target = next((e for e in entries if e.get("entry_id") == entry_id), None)
            if not target:
                return self._json(404, {"error": "Not found"})
            if not target.get("deletable", False):
                return self._json(403, {"error": "Not deletable"})
            if not delete_audit_entry(entry_id, caller="core_api"):
                return self._json(404, {"error": "Not found"})
            return self._json(200, {"ok": True, "entry_id": entry_id})
        if parsed.path.startswith("/sessions/"):
            domain = parsed.path.split("/")[-1]
            revoke_session(domain)
            return self._json(200, {"ok": True, "domain": domain})
        if parsed.path.startswith("/reputation/sites/"):
            domain = parsed.path.split("/")[-1]
            delete_site(domain)
            return self._json(200, {"ok": True, "domain": domain})
        return self._json(404, {"error": "Not found"})


def main():
    host = "127.0.0.1"
    port = int(os.environ.get("OMNISYSTEM_PORT", "7788"))
    log_experiment_flags(source="data_core_api")
    load_core_access_token()
    load_required_key(os.path.join(_runtime_dir(), "keys", "data_core.key"))
    cert_path = os.path.join(_runtime_dir(), "keys", "omnisystem_tls.crt")
    key_path = os.path.join(_runtime_dir(), "keys", "omnisystem_tls.key")
    if not (os.path.exists(cert_path) and os.path.exists(key_path)):
        raise RuntimeError("TLS cert/key missing in runtime/keys")
    httpd = ThreadingHTTPServer((host, port), DashboardHandler)
    httpd.socket = ssl.wrap_socket(
        httpd.socket,
        keyfile=key_path,
        certfile=cert_path,
        server_side=True,
    )
    print(f"OmniSystem dashboard API listening on https://{host}:{port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
