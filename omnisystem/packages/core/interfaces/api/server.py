"""
JarvOS Local API (v0.2) — with /events

Exposes the EventBus over HTTP so multiple devices/interfaces can talk to JarvOS.

Endpoints:
- POST /event   -> publish an event into the bus
- GET  /state   -> read kernel state
- GET  /audit   -> tail audit log (read-only)
- GET  /events  -> get last N emitted events (in-memory)
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
import json
import time

from omnisystem.packages.core.kernel.bus import EventBus
from omnisystem.packages.core.kernel.gate import ActionGate
from omnisystem.packages.core.kernel.state import STATE


# ----------------------------
# Kernel boot
# ----------------------------

bus = EventBus()
gate = ActionGate(bus)


# ----------------------------
# Utilities
# ----------------------------

def tail_file(path: str, n: int = 50) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        return "".join(lines[-n:])
    except FileNotFoundError:
        return ""


# ----------------------------
# Event recorder (in-memory)
# ----------------------------

class EventRecorder:
    """
    Records last N bus events so HTTP clients can read results immediately.
    """
    def __init__(self, max_events: int = 50):
        self.max_events = max_events
        self.events = []
        self._next_id = 1

    def record(self, event_type: str, payload: dict):
        entry = {
            "id": self._next_id,
            "ts": time.time(),
            "type": event_type,
            "payload": payload,
        }
        self._next_id += 1

        self.events.append(entry)
        if len(self.events) > self.max_events:
            self.events = self.events[-self.max_events :]

    def last(self, n: int = 50):
        n = max(1, min(n, self.max_events))
        return self.events[-n:]

    def since(self, last_id: int):
        return [e for e in self.events if e["id"] > last_id]

    def latest_id(self) -> int:
        if not self.events:
            return 0
        return self.events[-1]["id"]

recorder = EventRecorder(max_events=50)

# Subscribe recorder to the outcomes we care about.
# (You can add more later.)
bus.subscribe("ACTION_EXECUTED", lambda p: recorder.record("ACTION_EXECUTED", p))
bus.subscribe("ACTION_REFUSED", lambda p: recorder.record("ACTION_REFUSED", p))
bus.subscribe("CONFIRMATION_REQUIRED", lambda p: recorder.record("CONFIRMATION_REQUIRED", p))
bus.subscribe("CONSENT_REQUIRED", lambda p: recorder.record("CONSENT_REQUIRED", p))
bus.subscribe("CONSENT_RECORDED", lambda p: recorder.record("CONSENT_RECORDED", p))
bus.subscribe("DATA_CONSENT_REQUIRED", lambda p: recorder.record("DATA_CONSENT_REQUIRED", p))
bus.subscribe("CONSENT_RECEIPT_RECORDED", lambda p: recorder.record("CONSENT_RECEIPT_RECORDED", p))
bus.subscribe("CONSENT_REVOKED", lambda p: recorder.record("CONSENT_REVOKED", p))
bus.subscribe("SANCTUARY_TOGGLED", lambda p: recorder.record("SANCTUARY_TOGGLED", p))


# ----------------------------
# HTTP handler
# ----------------------------

class JarvOSHandler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/state":
            return self._json(200, {"sanctuary_enabled": STATE.sanctuary_enabled})

        if parsed.path == "/audit":
            return self._json(200, {"audit_tail": tail_file("logs/audit.log", 50)})

        if parsed.path == "/events":
            qs = parse_qs(parsed.query)
            n = 50
            if "n" in qs:
                try:
                    n = int(qs["n"][0])
                except Exception:
                    n = 50

            if "since" in qs:
                try:
                    last_id = int(qs["since"][0])
                except Exception:
                    last_id = 0
                return self._json(200, {"events": recorder.since(last_id)})

            return self._json(200, {"events": recorder.last(n)})

        return self._json(404, {"error": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path != "/event":
            return self._json(404, {"error": "Not found"})

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)

        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._json(400, {"error": "Invalid JSON"})

        event_type = data.get("type")
        payload = data.get("payload")

        if not isinstance(event_type, str) or not isinstance(payload, dict):
            return self._json(400, {"error": "Expected {type: str, payload: dict}"})

                # Snapshot last event id before publishing
        before_id = recorder.latest_id()

        bus.publish(event_type, payload)

        # Optional: return new events produced by this publish
        qs = parse_qs(parsed.query)
        include = qs.get("include", ["0"])[0]  # include=1
        wait = qs.get("wait", ["0"])[0]        # wait=0.2 seconds

        try:
            wait_s = float(wait)
        except Exception:
            wait_s = 0.0

        if include == "1":
            if wait_s > 0:
                time.sleep(min(wait_s, 1.0))  # cap wait at 1s
            new_events = recorder.since(before_id)
            return self._json(200, {"ok": True, "published": event_type, "new_events": new_events})

        return self._json(200, {"ok": True, "published": event_type})



def main():
    host = "127.0.0.1"
    port = 7777
    print(f"JarvOS API listening on http://{host}:{port}")
    HTTPServer((host, port), JarvOSHandler).serve_forever()


if __name__ == "__main__":
    main()
