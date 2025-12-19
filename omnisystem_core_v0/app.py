import json
import os
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import db

HOST = "127.0.0.1"
PORT = 7331
CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")
EXPORTS_DIR = os.path.join(os.path.dirname(__file__), "exports")


def load_config():
    if not os.path.exists(CONFIG_FILE):
        return {"mode": "soft"}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"mode": "soft"}


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def jarvos_decide(request):
    context = request.get("context", {})
    alerts = int(context.get("alerts", 0) or 0)
    minutes = float(context.get("minutes", 0) or 0)

    if alerts >= 3 or minutes >= 15:
        return {
            "action": "OVERLAY",
            "reasoning_summary": "High attention risk detected",
            "confidence": 0.75,
        }
    if alerts >= 1 or minutes >= 5:
        return {
            "action": "BANNER",
            "reasoning_summary": "Moderate attention risk detected",
            "confidence": 0.6,
        }
    return {
        "action": "NONE",
        "reasoning_summary": "No intervention required",
        "confidence": 0.4,
    }


def _parse_command(command_str):
    parts = command_str.strip().split()
    if not parts:
        return {"name": ""}

    if parts[0] == "why" and len(parts) > 1 and parts[1] == "last":
        return {"name": "why last"}

    if parts[0] == "export" and len(parts) > 1:
        return {"name": f"export {parts[1]}"}

    if parts[0] == "delete" and len(parts) > 1 and parts[1] == "all":
        return {"name": "delete all"}

    if parts[0] in ("allow", "block") and len(parts) > 1:
        return {"name": parts[0], "domain": parts[1]}

    if parts[0] == "mode" and len(parts) > 1:
        return {"name": "mode", "mode": parts[1]}

    if parts[0] == "import" and len(parts) > 1:
        return {"name": "import", "path": " ".join(parts[1:])}

    return {"name": parts[0]}


class OmnisystemHandler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/summary/today":
            summary = db.summary_today()
            return self._json(200, {"ok": True, "summary": summary})

        if parsed.path == "/events":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", [50])[0])
            events = db.fetch_events(limit=limit)
            return self._json(200, {"ok": True, "events": events})

        if parsed.path == "/audit":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", [50])[0])
            entries = db.fetch_audit(limit=limit)
            return self._json(200, {"ok": True, "audit": entries})

        return self._json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            return self._json(400, {"ok": False, "error": "Invalid JSON"})

        if parsed.path == "/event":
            source = payload.get("source")
            event_type = payload.get("type")
            domain = payload.get("domain")
            data = payload.get("payload") or {}

            if not source or not event_type:
                return self._json(400, {"ok": False, "error": "Missing source or type"})

            event_id = db.insert_event(source, event_type, domain, data)
            return self._json(200, {"ok": True, "event_id": event_id})

        if parsed.path == "/command":
            command = payload.get("command", "").strip()
            confirm = payload.get("confirm", False)

            if not command:
                return self._json(400, {"ok": False, "error": "Missing command"})

            parsed_command = _parse_command(command)
            result = self._handle_command(parsed_command, confirm)

            jarvos_request = {
                "command": command,
                "context": result.get("context", {}),
            }
            jarvos_response = jarvos_decide(jarvos_request)

            audit_id = db.insert_audit(command, jarvos_request, jarvos_response, result)
            result["audit_id"] = audit_id
            result["jarvos"] = jarvos_response
            return self._json(200, {"ok": True, "result": result})

        return self._json(404, {"ok": False, "error": "Not found"})

    def _handle_command(self, parsed_command, confirm):
        name = parsed_command.get("name")

        if name == "status":
            events = db.fetch_events(limit=1)
            last_event = events[0]["ts"] if events else None
            return {
                "message": "Omnisystem Core v0 ok",
                "db_ok": True,
                "last_event": last_event,
            }

        if name == "today":
            summary = db.summary_today()
            return {
                "summary": summary,
            }

        if name == "why last":
            audit = db.fetch_audit(limit=1)
            if not audit:
                return {"message": "No audit entries yet."}
            return {"last_audit": audit[0]}

        if name == "export all":
            os.makedirs(EXPORTS_DIR, exist_ok=True)
            data = db.export_all()
            stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
            path = os.path.join(EXPORTS_DIR, f"omnisystem_export_{stamp}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            return {"export_path": path}

        if name == "export today":
            os.makedirs(EXPORTS_DIR, exist_ok=True)
            data = db.export_today_events()
            stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
            path = os.path.join(EXPORTS_DIR, f"omnisystem_export_today_{stamp}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            return {"export_path": path}

        if name == "delete all":
            if not confirm:
                return {"error": "Confirmation required", "requires_confirm": True}
            db.wipe_events_and_audit()
            return {"message": "Events and audit cleared"}

        if name == "allow":
            domain = parsed_command.get("domain")
            if not domain:
                return {"error": "Missing domain"}
            db.set_policy(domain, "allow")
            return {"message": f"Allowed {domain}"}

        if name == "block":
            domain = parsed_command.get("domain")
            if not domain:
                return {"error": "Missing domain"}
            db.set_policy(domain, "block")
            return {"message": f"Blocked {domain}"}

        if name == "mode":
            mode = parsed_command.get("mode")
            if mode not in ("soft", "strict"):
                return {"error": "Mode must be soft or strict"}
            cfg = load_config()
            cfg["mode"] = mode
            save_config(cfg)
            return {"message": f"Mode set to {mode}"}

        if name == "import":
            path = parsed_command.get("path")
            if not path:
                return {"error": "Missing file path"}
            provenance_id = db.insert_provenance(
                source="import",
                description="Import stub",
                raw_ref=path,
            )
            return {"message": "Import recorded", "provenance_id": provenance_id}

        return {"error": f"Unknown command: {name}"}


def main():
    db.init_db()
    server = HTTPServer((HOST, PORT), OmnisystemHandler)
    print(f"Omnisystem Core v0 listening on http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
