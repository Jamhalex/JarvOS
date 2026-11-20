import json
import os
import sqlite3
import ssl
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from jarvos.application.lifecycle import build_state_machine
from jarvos.application.local_reads import RESOURCE_READS, _read_collection, _read_configuration, _read_resource
from jarvos.application.local_settings import SETTINGS, _apply_setting, setting_binding
from jarvos.application.owner_privacy import _owner_privacy, lifecycle_state, owner_privacy_store, owner_token
from jarvos.governance.kernel.state_machine import StateMachine
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.infrastructure.storage.lifecycle import writer_lock
from jarvos.infrastructure.storage.runtime_root import load_data_core_key, start_runtime
from jarvos.paths import installed_resource, runtime_directory


def _runtime_dir() -> str:
    return runtime_directory('omnisystem/.runtime')


def _static_root() -> str:
    return os.path.join(os.path.dirname(__file__), "static")


def _version() -> str:
    path = installed_resource("VERSION", "VERSION")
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
        status = machine.get_status_projection()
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
    limits = status["limits"]
    if limits is None:
        policy = {"memory": "restricted", "automation": "restricted", "external_models": "restricted"}
    else:
        policy = {
            "memory": str(limits.get("memory_policy", "unknown")),
            "automation": str(limits.get("automation_policy", "unknown")),
            "external_models": str(limits.get("external_models_policy", "unknown")),
        }
    operational_truth = {
        "doing": status["allowed_actions"],
        "not_doing": status["denied_actions"],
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


class _DashboardResponseHandler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict):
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
            self._json(403, {"error": "Localhost only"})
            return False
        if not isinstance(self.request, ssl.SSLSocket):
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

class DashboardHandler(_DashboardResponseHandler):
    """Production handlers use the closed registry and never fall back to legacy dispatch."""

    _ASSETS = {
        "/": "index.html", "/ui": "index.html", "/ui/": "index.html",
        "/status": "status.html", "/styles.css": "styles.css",
        "/app.js": "app.js", "/status.js": "status.js",
        "/ui/index.html": "index.html", "/ui/styles.css": "styles.css", "/ui/app.js": "app.js",
    }

    def _dispatch(self, method):
        if not self._require_local():
            return
        path = urlparse(self.path).path
        if method == "GET" and path in self._ASSETS:
            return self._serve_static(self._ASSETS[path])
        if method == "GET" and path == "/health":
            return self._json(200, {"ok": True})
        if self.headers.get("Origin"):
            return self._json(403, {"error": "Native owner session required"})
        try:
            if method == "GET" and path in {"/audit", "/api/audit"}:
                status, response = self._dispatch_protected(method, path)
            else:
                with writer_lock():
                    status, response = self._dispatch_protected(method, path)
        except PermissionError:
            status, response = 403, {"error": "Operation restricted"}
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError, sqlite3.Error):
            status, response = 503, {"error": "Lifecycle or authorization unavailable"}
        return self._json(status, response)

    def _dispatch_protected(self, method, path):
        auth = self.headers.get("Authorization")
        if method == "GET" and path in {"/api/status", "/api/effects"}:
            state = lifecycle_state()
            if auth is None or not auth.startswith("Bearer "):
                raise PermissionError("ACTOR_UNVERIFIED")
            token = auth[len("Bearer "):]
            owner_privacy_store().authorize_session(token, "status", "read", state)
            machine = build_state_machine(caller="core_api")
            payload = _status_payload(machine) if path == "/api/status" else _effects_payload(machine, 20)
            return 200, payload
        configuration = {
            "/mode": "mode",
            "/policy/active": "policy",
            "/sessions": "session_preferences",
        }
        if method == "GET" and path in configuration:
            return 200, _read_configuration(owner_token(auth), lifecycle_state(), configuration[path])
        mutations = {"/mode": "mode", "/policy/active": "policy", "/sessions/preferences": "session_preferences"}
        if method == "POST" and path in mutations:
            state = lifecycle_state()
            token = owner_token(auth)
            owner_privacy_store().authorize_session(token, "settings", "administer", state)
            name = mutations[path]
            value_key = SETTINGS[name][0]
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                return 400, {"error": "Invalid settings request"}
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict) or set(body) != {value_key, "challenge"}:
                    return 400, {"error": "Exact setting and challenge required"}
                setting_binding(name, body[value_key])
            except (UnicodeError, ValueError):
                return 400, {"error": "Invalid settings request"}
            return 200, _apply_setting(token, state, name, body[value_key], body["challenge"])
        if method == "GET":
            for prefix in RESOURCE_READS:
                if path == prefix.rstrip("/"):
                    query = parse_qs(urlparse(getattr(self, "path", path)).query, keep_blank_values=True, max_num_fields=25)
                    if set(query) != {"id"}:
                        raise PermissionError("Exact record IDs and receipts required")
                    receipts = self.headers.get("X-JarvOS-Consent", "").split(",")
                    return 200, _read_collection(owner_token(auth), lifecycle_state(), prefix, query["id"], receipts)
                if path.startswith(prefix):
                    return _read_resource(
                        owner_token(auth), lifecycle_state(), prefix, path[len(prefix):], self.headers.get("X-JarvOS-Consent"),
                    )
        return _owner_privacy(method, path, auth, confirmation=self.headers.get("X-JarvOS-Confirm-Delete"))

    def do_GET(self):
        return self._dispatch("GET")

    def do_POST(self):
        return self._dispatch("POST")

    def do_PUT(self):
        return self._dispatch("PUT")

    def do_DELETE(self):
        return self._dispatch("DELETE")

    def do_HEAD(self):
        return self._dispatch("HEAD")

    def do_PATCH(self):
        return self._dispatch("PATCH")


def main():
    return _serve(DashboardHandler)


def _serve(handler):
    start_runtime(dashboard=True)
    host = "127.0.0.1"
    port = int(os.environ.get("OMNISYSTEM_PORT", "7788"))
    load_core_access_token()
    load_data_core_key(os.path.join(_runtime_dir(), "keys", "data_core.key"))
    cert_path = os.path.join(_runtime_dir(), "keys", "omnisystem_tls.crt")
    key_path = os.path.join(_runtime_dir(), "keys", "omnisystem_tls.key")
    if not (os.path.exists(cert_path) and os.path.exists(key_path)):
        raise RuntimeError("TLS cert/key missing in runtime/keys")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=cert_path, keyfile=key_path)
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    print(f"Omnisystem dashboard API listening on https://{host}:{port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
