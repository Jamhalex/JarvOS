import json
import os
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List
from urllib.parse import parse_qs, urlparse

from omnisystem.packages.core.experiments.frankenstein import kill_switch_engaged
from omnisystem.tools.frankenstein import run_intent

HOST = "127.0.0.1"
PORT = 8000
MAX_INTENT_CHARS = 2000


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_frankenstein() -> bool:
    return os.environ.get("OMNISYSTEM_EXPERIMENT") == "frankenstein"


def build_status_payload() -> Dict[str, object]:
    frankenstein = _is_frankenstein()
    if frankenstein:
        state = "ERROR_SAFE"
        message = "Chaos mode active; safety envelope tightened."
        safety = "ATTENTION"
        doing = "Chaos sampling + edge stress tests"
        not_doing = ["Executing irreversible actions"]
        cannot_do = ["Bypassing safety gates", "Mutating core state"]
        pending_effects_count = 3
    else:
        state = "OPERATIONAL"
        message = "System idle; awaiting commands."
        safety = "SAFE"
        doing = "Monitoring status and capturing audit trail"
        not_doing = ["Executing effects"]
        cannot_do = ["Modifying core state"]
        pending_effects_count = 0

    payload = {
        "state": state,
        "message": message,
        "safety": safety,
        "doing": doing,
        "not_doing": not_doing,
        "cannot_do": cannot_do,
        "pending_effects_count": pending_effects_count,
        "frankenstein_mode": frankenstein,
        "timestamp": _now_iso(),
    }
    return payload


def build_audit_payload(limit: int = 20) -> List[Dict[str, object]]:
    frankenstein = _is_frankenstein()
    count = max(0, int(limit))
    now = datetime.now(timezone.utc)
    events = []
    for idx in range(count):
        stamp = (now - timedelta(minutes=idx * 3)).isoformat()
        if frankenstein:
            event = "CHAOS_PROBE"
            decision = "DEGRADE" if idx % 2 else "ALLOW"
            actor_id = "Frankenstein"
            reason = "Injecting turbulence to validate safeguards."
        else:
            event = "STATUS_CHECK"
            decision = "ALLOW"
            actor_id = "JarvOS"
            reason = "Routine monitoring pass."
        events.append(
            {
                "ts": stamp,
                "event": event,
                "decision": decision,
                "actor": actor_id,
                "reason": reason,
            }
        )
    return events


def build_effects_payload(limit: int = 20) -> List[Dict[str, object]]:
    frankenstein = _is_frankenstein()
    count = max(0, int(limit))
    if frankenstein:
        seed = [
            {"effect_id": "fx-chaos-01", "effect": "Reroute telemetry"},
            {"effect_id": "fx-chaos-02", "effect": "Throttle external IO"},
            {"effect_id": "fx-chaos-03", "effect": "Snapshot buffers"},
        ]
        return seed[:count]
    return []


def _validate_intent(intent: str) -> str:
    if not intent:
        return "Intent required"
    if len(intent) > MAX_INTENT_CHARS:
        return f"Intent too long (max {MAX_INTENT_CHARS} chars)"
    return ""


def _coerce_intent(payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    intent = payload.get("intent", "")
    if not isinstance(intent, str):
        return ""
    return intent.strip()


def build_intent_response(intent: str) -> Dict[str, object]:
    if kill_switch_engaged():
        return {
            "ok": False,
            "reason": "Kill switch engaged",
            "blocked_by_kill_switch": True,
        }
    error = _validate_intent(intent)
    if error:
        return {
            "ok": False,
            "reason": error,
            "blocked_by_kill_switch": False,
        }
    response = run_intent(intent)
    return {"ok": True, **response}


def _intent_status_code(payload: Dict[str, object]) -> int:
    if payload.get("blocked_by_kill_switch"):
        return 423
    if not payload.get("ok"):
        return 400
    return 200


class LabHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _json(self, code: int, payload: object) -> int:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return code

    def _text(self, code: int, body: str, content_type: str = "text/plain") -> int:
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return code

    def _log_request(self, method: str, path: str, code: int, started: float) -> None:
        latency_ms = (time.monotonic() - started) * 1000.0
        print(f"{method} {path} {code} {latency_ms:.2f}ms", flush=True)

    def do_GET(self):
        started = time.monotonic()
        code = 500
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                code = self._json(200, {"ok": True})
            elif parsed.path == "/api/status":
                code = self._json(200, build_status_payload())
            elif parsed.path == "/api/audit":
                qs = parse_qs(parsed.query)
                limit = qs.get("limit", ["20"])[0]
                try:
                    limit_int = int(limit)
                except ValueError:
                    limit_int = 20
                code = self._json(200, build_audit_payload(limit_int))
            elif parsed.path == "/api/effects":
                qs = parse_qs(parsed.query)
                limit = qs.get("limit", ["20"])[0]
                try:
                    limit_int = int(limit)
                except ValueError:
                    limit_int = 20
                code = self._json(200, build_effects_payload(limit_int))
            elif parsed.path == "/status":
                body = "<html><body><h1>Lab Server</h1><p>Status endpoint ready.</p></body></html>"
                code = self._text(200, body, "text/html")
            else:
                code = self._json(404, {"error": "Not found"})
        except Exception as exc:
            code = self._json(500, {"error": "server_error", "detail": str(exc)})
        finally:
            self._log_request("GET", self.path, code, started)

    def do_POST(self):
        started = time.monotonic()
        code = 500
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/api/intent":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(
                        400,
                        {
                            "ok": False,
                            "reason": "Invalid JSON",
                            "blocked_by_kill_switch": False,
                        },
                    )
                else:
                    intent = _coerce_intent(payload)
                    response = build_intent_response(intent)
                    code = self._json(_intent_status_code(response), response)
            else:
                code = self._json(404, {"error": "Not found"})
        except Exception as exc:
            code = self._json(500, {"error": "server_error", "detail": str(exc)})
        finally:
            self._log_request("POST", self.path, code, started)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), LabHandler)
    print(f"Lab server running on http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
