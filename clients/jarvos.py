#!/usr/bin/env python3
"""
JarvOS CLI Client (v0.1)

Talks to the local JarvOS API:
- Sends ACTION_REQUESTED with include=1 so we immediately receive outcomes/tokens.
- Provides basic commands: focus start

Usage:
  python3 clients/jarvos.py focus start --from headset
  python3 clients/jarvos.py confirm TOKEN --from watch
"""

import argparse
import json
import sys
import urllib.request
import urllib.error


API = "http://127.0.0.1:7777"


def post_event(event_type: str, payload: dict, include: bool = True, wait: float = 0.1) -> dict:
    url = f"{API}/event"
    if include:
        url += f"?include=1&wait={wait}"

    data = json.dumps({"type": event_type, "payload": payload}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {body}") from e
    except Exception as e:
        raise RuntimeError(f"Request failed: {e}") from e


def print_new_events(resp: dict):
    new_events = resp.get("new_events", [])
    if not new_events:
        print("(no emitted events)")
        return

    for ev in new_events:
        et = ev.get("type")
        payload = ev.get("payload", {})
        print(f"- {et}")

        if et in ("CONFIRMATION_REQUIRED", "CONSENT_REQUIRED"):
            token = payload.get("token")
            reason = payload.get("reason")
            print(f"  token: {token}")
            if reason:
                print(f"  reason: {reason}")

        if et in ("ACTION_EXECUTED", "ACTION_REFUSED"):
            print(f"  reason: {payload.get('reason')}")


def cmd_focus_start(args):
    payload = {
        "name": "FOCUS_START",
        "privilege_level": args.level,
        "channel": args.from_channel,
    }
    resp = post_event("ACTION_REQUESTED", payload, include=True)
    print_new_events(resp)


def cmd_confirm(args):
    payload = {
        "token": args.token,
        "reason": args.reason,
        "channel": args.from_channel,
    }
    resp = post_event("CONFIRMATION_GRANTED", payload, include=True)
    print_new_events(resp)


def main():
    p = argparse.ArgumentParser(prog="jarvos", description="JarvOS CLI Client")
    sub = p.add_subparsers(dest="cmd", required=True)

    focus = sub.add_parser("focus")
    focus_sub = focus.add_subparsers(dest="focus_cmd", required=True)

    focus_start = focus_sub.add_parser("start")
    focus_start.add_argument("--level", type=int, default=2, help="Privilege level (default: 2)")
    focus_start.add_argument("--from", dest="from_channel", default="headset", help="Source channel")
    focus_start.set_defaults(func=cmd_focus_start)

    confirm = sub.add_parser("confirm")
    confirm.add_argument("token", help="Confirmation token")
    confirm.add_argument("--from", dest="from_channel", default="watch", help="Confirming channel")
    confirm.add_argument("--reason", default="CLI confirm", help="Audit reason")
    confirm.set_defaults(func=cmd_confirm)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

