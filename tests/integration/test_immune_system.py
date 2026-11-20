import json
import os
import ssl
import subprocess
import time
import unittest
import urllib.request

from tests.helpers.legacy.consent_audit import create_consent
from jarvos.infrastructure.storage.data_access.data_core import append_features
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


class ImmuneSystemIntegrationTest(unittest.TestCase):
    def test_intervention_flow(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_immune_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["PYTHONPATH"] = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7816"
        init_runtime_security(runtime_dir, with_tls=True)
        context = ssl._create_unverified_context()
        server = subprocess.Popen(
            ["python3", "-m", "tests.helpers.airlock_dashboard"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "https://127.0.0.1:7816/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            append_features(
                [
                    {
                        "feature_id": "feat_spike",
                        "subject_id": "miami",
                        "feature_type": "TRACKING_SPIKE",
                        "computed_at": "2025-12-19T12:30:00Z",
                        "window": "last_30d",
                        "value": {"spike_categories": {"tracking": 6}},
                        "sources": ["item_1", "item_2"],
                        "confidence": 0.8,
                        "deletable": True,
                    }
                ]
            )
            created = _request(
                "POST",
                "https://127.0.0.1:7816/immune/evaluate",
                {"subject_id": "miami"},
                context=context,
            )
            interventions = created.get("interventions") or []
            self.assertTrue(interventions)
            intervention_id = interventions[0]["intervention_id"]

            consent_id = create_consent("immune", "immune.apply", "1d", "cli")
            plan = _request(
                "POST",
                f"https://127.0.0.1:7816/immune/interventions/{intervention_id}/apply",
                context=context,
            )
            plan_id = plan.get("plan", {}).get("plan_id")
            approved = _request(
                "POST",
                f"https://127.0.0.1:7816/airlock/plan/{plan_id}/approve",
                {"approval_token": "APPROVE", "consent_id": consent_id},
                context=context,
            )
            self.assertEqual(approved.get("decision"), "ALLOW")
            executed = _request(
                "POST",
                f"https://127.0.0.1:7816/airlock/plan/{plan_id}/execute",
                {"actor_role": "user"},
                context=context,
            )
            self.assertEqual(executed.get("decision"), "ALLOW")

            state = _request("GET", "https://127.0.0.1:7816/immune/state", context=context)
            self.assertTrue(state.get("state") is not None)

            override = _request(
                "POST",
                f"https://127.0.0.1:7816/immune/interventions/{intervention_id}/override",
                {"acknowledgement": "user override"},
                context=context,
            )
            self.assertEqual(override.get("intervention", {}).get("status"), "OVERRIDDEN")
        finally:
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
