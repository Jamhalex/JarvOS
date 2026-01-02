import json
import os
import ssl
import subprocess
import tempfile
import time
import unittest
import urllib.request

from omnisystem.packages.core.consent_audit import create_consent
from omnisystem.packages.core.kernel.action_gate import evaluate_action
from omnisystem.packages.jarvos.contracts import ActionRequest, QueryRequest
from omnisystem.packages.jarvos.engine import respond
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


class JarvosWakeIntegrationTest(unittest.TestCase):
    def _start_api(self, runtime_dir: str, port: str):
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = port
        init_runtime_security(runtime_dir, with_tls=True)
        return subprocess.Popen(
            ["python3", "-m", "omnisystem.packages.data_core.api.http"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def test_read_query_audit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            server = self._start_api(tmpdir, "7811")
            context = ssl._create_unverified_context()
            try:
                ready = False
                for _ in range(20):
                    try:
                        _request("GET", "https://127.0.0.1:7811/health", context=context)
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
                    "https://127.0.0.1:7811/agent/submit-event",
                    event,
                    context=context,
                )

                os.environ["OMNISYSTEM_API_URL"] = "https://127.0.0.1:7811"
                response = respond(QueryRequest(query="COOKIE_ACCEPTED", context={"source": "agent_smith"}))
                audit = _request("GET", "https://127.0.0.1:7811/audit", context=context)
                entries = audit.get("entries") or []
                self.assertTrue(any(e.get("entry_id") == response.audit_id for e in entries))
            finally:
                os.environ.pop("OMNISYSTEM_API_URL", None)
                server.terminate()
                server.wait(timeout=3)

    def test_export_audit_allowed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            consent_id = create_consent("export audit", "audit_export", "1d", "jarvos")
            action = ActionRequest(
                action_type="EXPORT_AUDIT_LOG",
                params={"out": os.path.join(tmpdir, "audit.json")},
                purpose="export audit log",
                scope="audit_export",
                retention="1d",
                confidence=0.9,
                consent_id=consent_id,
            )
            result = evaluate_action(action.__dict__)
            self.assertEqual(result["decision"], "ALLOW")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_action_refused_high_stakes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            consent_id = create_consent("delete all", "delete_all", "1d", "jarvos")
            action = ActionRequest(
                action_type="DELETE_ALL",
                params={},
                purpose="delete all",
                scope="delete_all",
                retention="1d",
                confidence=0.9,
                consent_id=consent_id,
            )
            result = evaluate_action(action.__dict__)
            self.assertEqual(result["decision"], "REFUSE")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
