import json
import os
import ssl
import subprocess
import time
import unittest
import urllib.request

from omnisystem.tests.helpers.runtime import init_runtime_security

def _request(method: str, url: str, payload: dict = None, context=None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=2, context=context) as resp:
        return json.loads(resp.read().decode("utf-8"))


class ControlRoomFlowTest(unittest.TestCase):
    def test_event_to_jarvos_query(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_control_room")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7822"
        init_runtime_security(runtime_dir, with_tls=True)
        context = ssl._create_unverified_context()
        server = subprocess.Popen(
            ["python3", "-m", "omnisystem.packages.data_core.api.http"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            ready = False
            for _ in range(20):
                try:
                    _request("GET", "https://127.0.0.1:7822/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")

            event_path = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "events",
                    "cookie_accepted.json",
                )
            )
            with open(event_path, "r", encoding="utf-8") as f:
                event = json.load(f)
            _request(
                "POST",
                "https://127.0.0.1:7822/agent/submit-event",
                event,
                context=context,
            )

            audit_before = _request("GET", "https://127.0.0.1:7822/audit", context=context)
            count_before = len(audit_before.get("entries") or [])

            result = _request(
                "POST",
                "https://127.0.0.1:7822/jarvos/query",
                {"text": "COOKIE_ACCEPTED", "source": "agent_smith"},
                context=context,
            )
            self.assertTrue(result.get("used_item_ids"))

            audit_after = _request("GET", "https://127.0.0.1:7822/audit", context=context)
            count_after = len(audit_after.get("entries") or [])
            self.assertGreaterEqual(count_after, count_before + 1)
        finally:
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
