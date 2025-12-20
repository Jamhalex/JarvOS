import json
import os
import subprocess
import time
import unittest
import urllib.request

from omnisystem.packages.core.consent_audit import create_consent


def _request(method: str, url: str, payload: dict = None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=2) as resp:
        return json.loads(resp.read().decode("utf-8"))


class AirlockIntegrationTest(unittest.TestCase):
    def test_airlock_flow(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_airlock_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7811"
        server = subprocess.Popen(
            ["python3", "-m", "omnisystem.packages.data_core.api.http"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        original_runtime = os.environ.get("OMNISYSTEM_RUNTIME_DIR", "")
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        try:
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "http://127.0.0.1:7811/health")
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            consent_id = create_consent(
                purpose="external send",
                scope="external.send.email",
                retention="30d",
                source="cli",
            )

            plan_payload = {
                "created_by": "agent_smith",
                "action_type": "SEND_EMAIL",
                "purpose": "dsar request",
                "scopes": ["external.send.email"],
                "retention": "30d",
                "confidence": 0.95,
                "target": {"kind": "email", "to": "privacy@example.com", "subject": "DSAR"},
                "payload": {"body_text": "Requesting access."},
                "consent_id": consent_id,
                "capability_id": "email.filesystem_outbox",
            }
            created = _request("POST", "http://127.0.0.1:7811/airlock/plan", plan_payload)
            plan = created.get("plan") or {}
            plan_id = plan.get("plan_id")
            self.assertEqual(plan.get("status"), "DRAFT")

            denied = _request(
                "POST",
                f"http://127.0.0.1:7811/airlock/plan/{plan_id}/execute",
                {},
            )
            self.assertEqual(denied.get("decision"), "REFUSE")

            approved = _request(
                "POST",
                f"http://127.0.0.1:7811/airlock/plan/{plan_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
            )
            self.assertEqual(approved.get("decision"), "ALLOW")

            executed = _request(
                "POST",
                f"http://127.0.0.1:7811/airlock/plan/{plan_id}/execute",
                {"actor_role": "user"},
            )
            self.assertEqual(executed.get("decision"), "ALLOW")

            outbox_dir = os.path.join(runtime_dir, "outbox")
            self.assertTrue(
                any(name.endswith(".eml") for name in os.listdir(outbox_dir)),
                "Outbox file not created",
            )
            plan_after = _request("GET", f"http://127.0.0.1:7811/airlock/plan/{plan_id}")
            linked = plan_after.get("plan", {}).get("linked", {})
            self.assertTrue(linked.get("data_core_item_ids"))

            audit = _request("GET", "http://127.0.0.1:7811/audit")
            entries = audit.get("entries") or []
            self.assertTrue(any("AIRLOCK:execute" in str(e.get("what", "")) for e in entries))

            plan2 = _request("POST", "http://127.0.0.1:7811/airlock/plan", {
                "created_by": "agent_smith",
                "action_type": "SEND_EMAIL",
                "purpose": "test missing scope",
                "scopes": [],
                "retention": "1d",
                "confidence": 0.95,
                "target": {"kind": "email", "to": "privacy@example.com", "subject": "DSAR"},
                "payload": {"body_text": "Requesting access."},
                "consent_id": consent_id,
                "capability_id": "email.filesystem_outbox",
            })
            plan2_id = plan2.get("plan", {}).get("plan_id", "")
            denied_scope = _request(
                "POST",
                f"http://127.0.0.1:7811/airlock/plan/{plan2_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
            )
            self.assertEqual(denied_scope.get("decision"), "REFUSE")
        finally:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = original_runtime
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
