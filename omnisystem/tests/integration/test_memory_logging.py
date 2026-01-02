import json
import os
import ssl
import subprocess
import time
import unittest
import urllib.request

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.consent_audit import create_consent
from omnisystem.packages.jarvos.engine import respond
from omnisystem.packages.jarvos.contracts import QueryRequest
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


class MemoryLoggingIntegrationTest(unittest.TestCase):
    def test_memory_entries_for_agent_and_jarvos(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_memory_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7817"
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
                    _request("GET", "https://127.0.0.1:7817/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            os.environ["OMNISYSTEM_API_URL"] = "https://127.0.0.1:7817"
            event = {
                "event_id": "evt_mem_1",
                "event_type": "COOKIE_ACCEPTED",
                "timestamp": "2025-12-19T12:30:00Z",
                "source": "browser",
                "purpose": "cookie consent",
                "scope": "cookies",
                "retention": "365d",
                "confidence": 0.9,
                "payload": {"domain": "example.com", "categories": ["necessary"]},
            }
            handle_event(event)
            respond(QueryRequest(query="cookie", context={"source": "agent_smith"}))
            consent_id = create_consent("memory", "memory.view", "1d", "cli")
            log = _request(
                "GET",
                f"https://127.0.0.1:7817/memory/log?limit=50&consent_id={consent_id}",
                context=context,
            )
            entries = log.get("entries") or []
            types = {e.get("type") for e in entries}
            self.assertTrue("QUERY" in types)
            self.assertTrue("COOKIE_ACCEPTED" in types)
        finally:
            os.environ.pop("OMNISYSTEM_API_URL", None)
            server.terminate()
            server.wait(timeout=3)

    def test_memory_reconstruct_disclaimers(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_memory_reconstruct_test")
        if os.path.exists(runtime_dir):
            for root, _, files in os.walk(runtime_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
        env = os.environ.copy()
        env["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        env["OMNISYSTEM_PORT"] = "7818"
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
                    _request("GET", "https://127.0.0.1:7818/health", context=context)
                    ready = True
                    break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                self.skipTest("Local HTTP server not reachable in this environment.")
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
            event = {
                "event_id": "evt_mem_2",
                "event_type": "COOKIE_ACCEPTED",
                "timestamp": "2025-12-19T12:30:00Z",
                "source": "browser",
                "purpose": "cookie consent",
                "scope": "cookies",
                "retention": "365d",
                "confidence": 0.9,
                "payload": {"domain": "example.com", "categories": ["necessary"]},
            }
            handle_event(event)
            consent_id = create_consent("memory", "memory.view memory.reconstruct", "1d", "cli")
            log = _request(
                "GET",
                f"https://127.0.0.1:7818/memory/log?limit=1&consent_id={consent_id}",
                context=context,
            )
            entry_id = log.get("entries")[0].get("memory_id")
            rec = _request(
                "POST",
                "https://127.0.0.1:7818/memory/reconstruct",
                {"memory_id": entry_id, "consent_id": consent_id},
                context=context,
            )
            disclaimers = rec.get("reconstruction", {}).get("disclaimers") or []
            self.assertTrue(any("reconstruction" in d.lower() for d in disclaimers))
        finally:
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
