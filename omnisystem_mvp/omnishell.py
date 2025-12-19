#!/usr/bin/env python3
"""
Omnisystem MVP CLI.
"""

import json
import urllib.request
import urllib.error


API = "http://127.0.0.1:7331"


def _post_json(path, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{API}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return f"Error: HTTP {e.code} {body}"
    except Exception as e:
        return f"Error: {e}"


def main():
    print("Buenos días.")
    print("¿Qué quieres traer hoy?")

    while True:
        try:
            user_input = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            break

        if not user_input:
            continue

        response_text = _post_json("/interact", {"input": user_input})
        print(response_text)

        if user_input.lower() not in ("why", "today", "export"):
            _post_json("/journal", {"entry": user_input})


if __name__ == "__main__":
    main()
