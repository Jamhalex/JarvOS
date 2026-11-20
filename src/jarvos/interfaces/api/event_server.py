"""Fail-closed listener for legacy cleartext event clients."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class JarvOSHandler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        return self._json(403, {"error": "Protected event API unavailable"})

    def do_POST(self):
        return self._json(403, {"error": "Protected event API unavailable"})


def main():
    host = "127.0.0.1"
    port = 7777
    print(f"JarvOS API listening on http://{host}:{port}")
    HTTPServer((host, port), JarvOSHandler).serve_forever()


if __name__ == "__main__":
    main()
