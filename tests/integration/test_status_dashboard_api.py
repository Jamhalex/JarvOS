import json
import os
import ssl
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from tests.helpers.legacy_dashboard import CompatibilityDashboardHandler as DashboardHandler
from tests.helpers.runtime import init_runtime_security


def _request(method: str, url: str, payload: dict = None, context=None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=2, context=context) as resp:
        return resp.getcode(), json.loads(resp.read().decode("utf-8"))


def _request_raw(method: str, url: str, context=None):
    req = urllib.request.Request(url, data=b"{}", method=method)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=2, context=context) as resp:
        return resp.getcode()


def _request_text(url: str, context=None):
    with urllib.request.urlopen(url, timeout=2, context=context) as resp:
        return resp.getcode(), resp.read().decode("utf-8")


def _start_server(runtime_dir: str):
    cert_path = os.path.join(runtime_dir, "keys", "omnisystem_tls.crt")
    key_path = os.path.join(runtime_dir, "keys", "omnisystem_tls.key")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=cert_path, keyfile=key_path)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


class StatusDashboardApiIntegrationTest(unittest.TestCase):
    def test_status_endpoints_read_only(self):
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_status_api_test")
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        init_runtime_security(runtime_dir, with_tls=True)
        context = ssl._create_unverified_context()
        httpd = _start_server(runtime_dir)
        try:
            base = f"https://127.0.0.1:{httpd.server_port}"
            code, status = _request("GET", f"{base}/api/status", context=context)
            self.assertEqual(code, 200)
            for key in (
                "state",
                "message",
                "safety",
                "pending_effects_count",
                "pending_effects_sample",
                "operational_truth",
                "timestamp",
                "version",
                "policy",
            ):
                self.assertIn(key, status)

            code, audit = _request("GET", f"{base}/api/audit?limit=5", context=context)
            self.assertEqual(code, 200)
            self.assertIsInstance(audit, list)

            code, effects = _request("GET", f"{base}/api/effects?limit=5", context=context)
            self.assertEqual(code, 200)
            self.assertIn("pending", effects)
            self.assertIn("committed", effects)
            self.assertIn("failed", effects)

            with self.assertRaises(urllib.error.HTTPError) as err:
                _request_raw("POST", f"{base}/api/status", context=context)
            self.assertEqual(err.exception.code, 405)

            with self.assertRaises(urllib.error.HTTPError) as err:
                _request_raw("PUT", f"{base}/api/audit?limit=1", context=context)
            self.assertEqual(err.exception.code, 405)

            with self.assertRaises(urllib.error.HTTPError) as err:
                _request_raw("DELETE", f"{base}/api/audit?limit=1", context=context)
            self.assertEqual(err.exception.code, 405)

            code, body = _request_text(f"{base}/status", context=context)
            self.assertEqual(code, 200)
            self.assertIn("Vista solo lectura", body)
        finally:
            httpd.shutdown()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
