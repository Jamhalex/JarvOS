import json
import os
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer


def _request(method: str, url: str, payload: dict = None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=2) as resp:
        return json.loads(resp.read().decode("utf-8"))


class _EchoHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        data = {"ok": True, "received": body}
        payload = json.dumps(data).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        return


class AirlockHttpIntegrationTest(unittest.TestCase):
    def test_http_allowlist_and_redaction(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_airlock_http_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        allowlist_path = os.path.join(runtime_dir, "allowlist.json")
        os.makedirs(os.path.dirname(allowlist_path), exist_ok=True)
        with open(allowlist_path, "w", encoding="utf-8") as f:
            json.dump({"domains": ["127.0.0.1"], "urls": [], "methods": ["POST"]}, f)

        httpd = HTTPServer(("127.0.0.1", 0), _EchoHandler)
        http_port = httpd.server_port
        server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        server_thread.start()

        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7812"
        api_server = None
        try:
            from omnisystem.packages.core.reputation.store import upsert_site

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            upsert_site("127.0.0.1", {"trust_tier": "HIGH"})
            api_server = __import__("subprocess").Popen(
                ["python3", "-m", "omnisystem.packages.data_core.api.http"],
                env=env,
                stdout=__import__("subprocess").DEVNULL,
                stderr=__import__("subprocess").DEVNULL,
            )
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "http://127.0.0.1:7812/health")
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            plan_payload = {
                "created_by": "agent_smith",
                "action_type": "SEND_HTTP",
                "purpose": "negotiation reply",
                "scopes": ["external.send.http"],
                "retention": "1d",
                "confidence": 0.95,
                "target": {
                    "kind": "http",
                    "url": f"http://127.0.0.1:{http_port}/submit",
                    "method": "POST",
                },
                "payload": {
                    "headers": {
                        "Authorization": "Bearer secret",
                        "Cookie": "session=secret",
                        "X-Test": "ok",
                    },
                    "body": {"token": "secret", "value": "ok"},
                },
                "capability_id": "http.allowlist",
            }
            created = _request("POST", "http://127.0.0.1:7812/airlock/plan", plan_payload)
            plan_id = created.get("plan", {}).get("plan_id")

            from omnisystem.packages.core.consent_audit import create_consent

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            consent_id = create_consent("http send", "external.send.http", "1d", "cli")
            approve = _request(
                "POST",
                f"http://127.0.0.1:7812/airlock/plan/{plan_id}/approve",
                {"approval_token": "APPROVE"},
            )
            self.assertEqual(approve.get("decision"), "REFUSE")

            blocked_plan = _request(
                "POST",
                "http://127.0.0.1:7812/airlock/plan",
                {
                    "created_by": "agent_smith",
                    "action_type": "SEND_HTTP",
                    "purpose": "negotiation reply",
                    "scopes": ["external.send.http"],
                    "retention": "1d",
                    "confidence": 0.95,
                    "target": {
                        "kind": "http",
                        "url": "http://blocked.local/submit",
                        "method": "POST",
                    },
                    "payload": {"headers": {}, "body": {"value": "ok"}},
                    "capability_id": "http.allowlist",
                    "consent_id": consent_id,
                },
            )
            blocked_id = blocked_plan.get("plan", {}).get("plan_id")
            blocked_approve = _request(
                "POST",
                f"http://127.0.0.1:7812/airlock/plan/{blocked_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
            )
            self.assertEqual(blocked_approve.get("decision"), "REFUSE")

            approve_ok = _request(
                "POST",
                f"http://127.0.0.1:7812/airlock/plan/{plan_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
            )
            self.assertEqual(approve_ok.get("decision"), "ALLOW")
            executed = _request(
                "POST",
                f"http://127.0.0.1:7812/airlock/plan/{plan_id}/execute",
                {"actor_role": "user"},
            )
            self.assertEqual(executed.get("decision"), "ALLOW")

            plan_detail = _request("GET", f"http://127.0.0.1:7812/airlock/plan/{plan_id}")
            linked = plan_detail.get("plan", {}).get("linked", {})
            record_id = (linked.get("data_core_item_ids") or [None])[0]
            self.assertTrue(record_id)

            item_path = os.path.join(runtime_dir, "data_core", "items", f"{record_id}.json")
            with open(item_path, "r", encoding="utf-8") as f:
                item = json.load(f)
            artifact = item.get("payload", {}).get("artifact", {})
            request_headers = artifact.get("request", {}).get("headers", {})
            request_body = artifact.get("request", {}).get("body", {})
            self.assertEqual(request_headers.get("Authorization"), "<redacted>")
            self.assertEqual(request_headers.get("Cookie"), "<redacted>")
            self.assertEqual(request_body.get("token"), "<redacted>")
        finally:
            httpd.shutdown()
            if api_server:
                api_server.terminate()
                api_server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
