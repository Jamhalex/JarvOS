import json
import os
import ssl
import threading
import time
import unittest
import urllib.request
from http.server import SimpleHTTPRequestHandler, HTTPServer

from tests.helpers.legacy.consent_audit import create_consent
from jarvos.infrastructure.storage.data_access.data_core import get_record
from tests.helpers.runtime import init_runtime_security


def _request(method: str, url: str, payload: dict = None, context=None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=2, context=context) as resp:
        return json.loads(resp.read().decode("utf-8"))


class AirlockAutomationIntegrationTest(unittest.TestCase):
    def test_run_flow_against_mock_site(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_airlock_auto_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        allowlist_path = os.path.join(runtime_dir, "allowlist.json")
        os.makedirs(os.path.dirname(allowlist_path), exist_ok=True)
        with open(allowlist_path, "w", encoding="utf-8") as f:
            json.dump({"domains": ["127.0.0.1"], "urls": [], "methods": ["GET"]}, f)

        mock_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "fixtures", "mock_site")
        )
        handler = SimpleHTTPRequestHandler
        httpd = HTTPServer(("127.0.0.1", 0), handler)
        http_port = httpd.server_port
        cwd = os.getcwd()
        os.chdir(mock_root)
        server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        server_thread.start()

        env = os.environ.copy()
        env["PYTHONPATH"] = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7813"
        init_runtime_security(runtime_dir, with_tls=True)
        context = ssl._create_unverified_context()
        api_server = None
        try:
            from jarvos.infrastructure.storage.reputation import upsert_site

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            upsert_site("127.0.0.1", {"trust_tier": "HIGH"})
            api_server = __import__("subprocess").Popen(
                ["python3", "-m", "tests.helpers.airlock_dashboard"],
                env=env,
                stdout=__import__("subprocess").DEVNULL,
                stderr=__import__("subprocess").DEVNULL,
            )
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "https://127.0.0.1:7813/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            consent_id = create_consent(
                "automation run",
                "external.automation.run external.session.save external.session.use",
                "1d",
                "cli",
            )
            start_url = f"http://127.0.0.1:{http_port}/index.html"
            flow_spec = {
                "flow_id": "MOCK_LOGIN_REQUIRED",
                "name": "Mock login required flow",
                "domain": "127.0.0.1",
                "start_url": start_url,
                "steps": [
                    {"type": "NAVIGATE", "url": start_url},
                    {"type": "SNAPSHOT", "note": "capture"},
                    {"type": "SCREENSHOT", "note": "capture"},
                ],
                "mode": "READ_ONLY",
                "stop_conditions": ["LOGIN_REQUIRED"],
                "redaction_rules": ["password"],
            }
            created = _request(
                "POST",
                "https://127.0.0.1:7813/airlock/plan",
                {
                    "created_by": "agent_smith",
                    "action_type": "RUN_AUTOMATION_FLOW",
                    "purpose": "mock automation",
                    "scopes": [
                        "external.automation.run",
                        "external.session.save",
                        "external.session.use",
                    ],
                    "retention": "1d",
                    "confidence": 0.96,
                    "target": {"kind": "automation", "start_url": start_url},
                    "payload": {"flow_spec": flow_spec, "manual_confirm": True, "ttl_minutes": 30},
                    "capability_id": "automation.dom_airlock",
                    "consent_id": consent_id,
                },
                context=context,
            )
            plan_id = created.get("plan", {}).get("plan_id")
            approved = _request(
                "POST",
                f"https://127.0.0.1:7813/airlock/plan/{plan_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
                context=context,
            )
            self.assertEqual(approved.get("decision"), "ALLOW")
            executed = _request(
                "POST",
                f"https://127.0.0.1:7813/airlock/plan/{plan_id}/execute",
                {"actor_role": "agent_smith"},
                context=context,
            )
            self.assertEqual(executed.get("decision"), "ALLOW")
            plan = _request(
                "GET",
                f"https://127.0.0.1:7813/airlock/plan/{plan_id}",
                context=context,
            )
            linked = plan.get("plan", {}).get("linked", {})
            record_id = (linked.get("data_core_item_ids") or [None])[0]
            self.assertTrue(record_id)
            item = get_record(record_id, caller="test")
            artifact = item.get("payload", {}).get("artifact", {})
            # manual_confirm=True acknowledges LOGIN_REQUIRED and the mock runner continues to completion.
            self.assertEqual(artifact.get("status"), "COMPLETED")
            actions_log_path = artifact.get("actions_log_path")
            self.assertTrue(actions_log_path)
            with open(actions_log_path, "r", encoding="utf-8") as f:
                actions_log = [json.loads(line) for line in f if line.strip()]
            self.assertTrue(
                any(entry.get("type") == "LOGIN_COMPLETED_BY_USER" for entry in actions_log)
            )
            self.assertTrue(artifact.get("snapshots"))
            self.assertTrue(artifact.get("screenshots"))
            self.assertTrue(artifact.get("session_saved"))

            _request(
                "POST",
                "https://127.0.0.1:7813/sessions/preferences",
                {"allow_reuse_minutes": 30},
                context=context,
            )

            created2 = _request(
                "POST",
                "https://127.0.0.1:7813/airlock/plan",
                {
                    "created_by": "agent_smith",
                    "action_type": "RUN_AUTOMATION_FLOW",
                    "purpose": "mock automation reuse",
                    "scopes": ["external.automation.run"],
                    "retention": "1d",
                    "confidence": 0.96,
                    "target": {"kind": "automation", "start_url": start_url},
                    "payload": {"flow_spec": flow_spec, "manual_confirm": False},
                    "capability_id": "automation.dom_airlock",
                    "consent_id": consent_id,
                },
                context=context,
            )
            plan_id2 = created2.get("plan", {}).get("plan_id")
            _request(
                "POST",
                f"https://127.0.0.1:7813/airlock/plan/{plan_id2}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
                context=context,
            )
            executed2 = _request(
                "POST",
                f"https://127.0.0.1:7813/airlock/plan/{plan_id2}/execute",
                {"actor_role": "agent_smith"},
                context=context,
            )
            self.assertEqual(executed2.get("decision"), "ALLOW")
            plan2 = _request(
                "GET",
                f"https://127.0.0.1:7813/airlock/plan/{plan_id2}",
                context=context,
            )
            linked2 = plan2.get("plan", {}).get("linked", {})
            record_id2 = (linked2.get("data_core_item_ids") or [None])[0]
            item2 = get_record(record_id2, caller="test")
            artifact2 = item2.get("payload", {}).get("artifact", {})
            self.assertTrue(artifact2.get("session_used"))
        finally:
            httpd.shutdown()
            os.chdir(cwd)
            if api_server:
                api_server.terminate()
                api_server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
