import json
from datetime import datetime, timezone
import os
import ssl
import subprocess
import time
import unittest
import urllib.request

from jarvos.application.agent_smith.intake import handle_event
from jarvos.governance.consent_audit import create_consent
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


class TwinBuilderIntegrationTest(unittest.TestCase):
    def test_build_twin_via_api(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_twin_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7814"
        init_runtime_security(runtime_dir, with_tls=True)
        context = ssl._create_unverified_context()
        server = subprocess.Popen(
            ["python3", "-m", "jarvos.interfaces.api.dashboard"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "https://127.0.0.1:7814/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            event = {
                "event_id": "evt_twin_1",
                "event_type": "COOKIE_BANNER_PRESENTED",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "browser",
                "purpose": "cookie consent",
                "scope": "cookies",
                "retention": "365d",
                "confidence": 0.9,
                "payload": {"domain": "example.com", "categories": ["necessary"]},
            }
            handle_event(event)
            consent_id = create_consent("twin", "twin.build twin.view", "1d", "cli")
            report = _request(
                "POST",
                "https://127.0.0.1:7814/twin/build",
                {
                    "consent_id": consent_id,
                    "subject_id": "miami",
                    "window_days": 30,
                    "exclusions": ["health"],
                },
                context=context,
            )
            self.assertTrue(report.get("features"))
            features = _request(
                "GET",
                f"https://127.0.0.1:7814/twin/features?consent_id={consent_id}",
                context=context,
            )
            self.assertTrue(features.get("features"))
        finally:
            server.terminate()
            server.wait(timeout=3)

    def test_recommendations_require_approval(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_twin_rec_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7815"
        init_runtime_security(runtime_dir, with_tls=True)
        context = ssl._create_unverified_context()
        server = subprocess.Popen(
            ["python3", "-m", "jarvos.interfaces.api.dashboard"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "https://127.0.0.1:7815/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            for idx in range(6):
                event = {
                    "event_id": f"evt_twin_spike_{idx}",
                    "event_type": "COOKIE_BANNER_PRESENTED",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "source": "browser",
                    "purpose": "cookie consent",
                    "scope": "cookies",
                    "retention": "365d",
                    "confidence": 0.9,
                    "payload": {"domain": "example.com", "categories": ["tracking"]},
                }
                handle_event(event)
            consent_id = create_consent("twin", "twin.build twin.view policy.apply", "1d", "cli")
            _request(
                "POST",
                "https://127.0.0.1:7815/twin/build",
                {
                    "consent_id": consent_id,
                    "subject_id": "miami",
                    "window_days": 30,
                    "exclusions": [],
                },
                context=context,
            )
            recs = _request(
                "GET",
                "https://127.0.0.1:7815/twin/recommendations",
                context=context,
            )
            self.assertTrue(recs.get("recommendations"))
            rec = recs["recommendations"][0]
            plan = _request(
                "POST",
                "https://127.0.0.1:7815/airlock/plan",
                {
                    "created_by": "agent_smith",
                    "action_type": "APPLY_RECOMMENDATION",
                    "purpose": "apply twin recommendation",
                    "scopes": ["policy.apply"],
                    "retention": "1d",
                    "confidence": 0.9,
                    "target": {"kind": "policy"},
                    "payload": {"recommendation_id": rec["id"], "changes": rec["changes"]},
                    "capability_id": "policy.apply",
                    "consent_id": consent_id,
                },
                context=context,
            )
            plan_id = plan.get("plan", {}).get("plan_id")
            denied = _request(
                "POST",
                f"https://127.0.0.1:7815/airlock/plan/{plan_id}/approve",
                {"approval_token": "", "consent_id": consent_id},
                context=context,
            )
            self.assertEqual(denied.get("decision"), "REFUSE")
            approved = _request(
                "POST",
                f"https://127.0.0.1:7815/airlock/plan/{plan_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
                context=context,
            )
            self.assertEqual(approved.get("decision"), "ALLOW")
        finally:
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
