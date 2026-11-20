import argparse
import json

from jarvos.application.heartbeat import HeartbeatRequest


EXIT_OK = 0
EXIT_POLICY = 2


def main(argv=None):
    import getpass
    import sqlite3
    import sys

    from jarvos.application.heartbeat import run_verified_echo
    from jarvos.infrastructure.storage.runtime_root import start_runtime
    from jarvos.interfaces.cli.owner import main as owner_main

    parser = argparse.ArgumentParser(description="Verified local Heartbeat")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--consent-id", default="")
    run.add_argument("--format", choices=("text", "json"), default="text")
    revoke = commands.add_parser("revoke")
    revoke.add_argument("receipt")
    args = parser.parse_args(argv)
    if args.command == "revoke":
        return owner_main(["withdraw", args.receipt])
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise PermissionError("Run from an interactive local terminal")
        start_runtime()
        token = getpass.getpass("Session token: ")
        text = input("Local echo text: ")
        result = run_verified_echo(token, HeartbeatRequest(text=text, consent_id=args.consent_id))
        print(json.dumps(result) if args.format == "json" else result["output"])
        return EXIT_OK
    except (OSError, ValueError, EOFError, sqlite3.Error) as exc:
        print(f"Heartbeat refused: {exc}", file=sys.stderr)
        return EXIT_POLICY


if __name__ == "__main__":
    raise SystemExit(main())
