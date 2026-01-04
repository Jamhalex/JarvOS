import http.client
import json
import threading
from http.server import ThreadingHTTPServer

from omnisystem.tools.lab_server import LabHandler


def _start_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), LabHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _get_json(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    conn.request("GET", path)
    res = conn.getresponse()
    data = res.read().decode("utf-8")
    conn.close()
    payload = json.loads(data) if data else {}
    return res.status, payload


def test_health_and_status_ok():
    server = _start_server()
    port = server.server_address[1]
    try:
        status, payload = _get_json(port, "/health")
        assert status == 200
        assert payload.get("ok") is True
        assert payload.get("system") == "OmniSystem"
        assert payload.get("component") == "JarvOS"
        assert payload.get("lab_runtime") == "Frankenstein"

        status, payload = _get_json(port, "/api/status")
        assert status == 200
        assert payload.get("state")
        assert payload.get("system") == "OmniSystem"
        assert payload.get("component") == "JarvOS"
        assert payload.get("lab_runtime") == "Frankenstein"
    finally:
        server.shutdown()
        server.server_close()
