#!/usr/bin/env python3
import json
import sys
import urllib.request
import urllib.error

API = "http://127.0.0.1:7331"


def post_command(command, confirm=False):
    payload = {"command": command, "confirm": confirm}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{API}/command",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {body}") from e
    except Exception as e:
        raise RuntimeError(f"Request failed: {e}") from e


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 omnishell.py <command>")
        sys.exit(1)

    command = " ".join(sys.argv[1:]).strip()
    confirm = False

    if command == "delete all":
        answer = input("Confirm delete all events and audit? (yes/no): ").strip().lower()
        if answer != "yes":
            print("Aborted.")
            sys.exit(1)
        confirm = True

    try:
        resp = post_command(command, confirm=confirm)
    except RuntimeError as err:
        print(err)
        sys.exit(1)

    result = resp.get("result")
    if not result:
        print(json.dumps(resp, indent=2))
        return

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
