"""Native owner enrollment and session maintenance."""

import argparse
import getpass
import json
from uuid import uuid4
import sqlite3
import sys

from jarvos.application.heartbeat import verified_echo_input
from jarvos.application.lifecycle import lifecycle_binding, submit_owner_transition
from jarvos.application.owner_privacy import delete_session, lifecycle_state, owner_privacy_store
from jarvos.application.local_reads import resource_binding
from jarvos.application.local_settings import SETTINGS, approve_setting, setting_binding
from jarvos.governance.enforcement import ONBOARDING
from jarvos.infrastructure.storage.lifecycle import writer_lock
from jarvos.infrastructure.storage.runtime_root import start_runtime
from jarvos.infrastructure.auth.local_owner import owner_principal, verify_owner_presence


def main(argv=None):
    parser = argparse.ArgumentParser(prog="jarvos-owner")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("enroll", "session", "revoke-session"):
        commands.add_parser(command)
    commands.add_parser("consent-heartbeat")
    for command in ("consent-item", "consent-memory", "consent-case"):
        consent = commands.add_parser(command)
        consent.add_argument("record_id")
    settings = commands.add_parser("authorize-setting")
    settings.add_argument("setting", choices=SETTINGS)
    settings.add_argument("value")
    commands.add_parser("reconcile-claims")
    deletion = commands.add_parser("delete-session")
    deletion.add_argument("domain")
    withdrawal = commands.add_parser("withdraw")
    withdrawal.add_argument("receipt")
    transition = commands.add_parser("transition")
    transition.add_argument("event", choices=(*ONBOARDING, "pause_system", "resume_system", "revoke_consent"))
    transition.add_argument("--context", default="{}")
    args = parser.parse_args(argv)
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty() or not sys.stderr.isatty():
            raise PermissionError("Run owner commands in an interactive local terminal")
        start_runtime(enrolling=args.command == "enroll")
        store = owner_privacy_store()
        if args.command in {"revoke-session", "withdraw", "transition", "consent-heartbeat", "consent-item", "consent-memory", "consent-case", "delete-session", "authorize-setting", "reconcile-claims"}:
            token = getpass.getpass("Session token: ")
            if args.command == "consent-heartbeat":
                text = verified_echo_input(input("Exact local echo text: "))
                if input('Type "I consent" to bind consent to this exact text: ') != "I consent":
                    raise PermissionError("Explicit declaration required")
                with writer_lock():
                    receipt = store.grant(
                        token, lifecycle_state(), operation="heartbeat", phase="read",
                        resource=text, purpose="echo", scopes=["local.echo"],
                        expires=store.clock() + 120, declared=True,
                    )
                print(receipt)
            elif args.command in {"consent-item", "consent-memory", "consent-case"}:
                prefix = {
                    "consent-item": "/data-core/items/",
                    "consent-memory": "/memory/log/",
                    "consent-case": "/dsar/cases/",
                }[args.command]
                binding = resource_binding(prefix, args.record_id)
                print(f"Allow inspection of {binding['resource']} for up to 120 seconds?")
                if input('Type "I consent" to grant access: ') != "I consent":
                    raise PermissionError("Explicit declaration required")
                with writer_lock():
                    state = lifecycle_state()
                    store.authorize_session(token, "data", "read", state)
                    receipt = store.grant(token, state, expires=store.clock() + 120, declared=True, **binding)
                print(receipt)
            elif args.command == "authorize-setting":
                value = int(args.value) if args.setting == "session_preferences" else args.value
                setting_binding(args.setting, value)
                print(f"Authorize the local setting {args.setting} = {json.dumps(value)}?")
                declared = input('Type "I consent": ') == "I consent"
                confirmed = declared and input('Type "Confirm" to approve this exact change: ') == "Confirm"
                print(approve_setting(token, args.setting, value, declared=declared, confirmed=confirmed))
            elif args.command == "reconcile-claims":
                confirmed = input('Type "Reconcile" to mark interrupted claims without dispatch: ') == "Reconcile"
                with writer_lock():
                    print(json.dumps(store.reconcile_owner(token, lifecycle_state(), confirmed=confirmed)))
            elif args.command == "delete-session":
                confirmation = input(f"Type {args.domain} to delete this local vault entry: ")
                audit_id = delete_session(token, args.domain, confirmation)
                if audit_id is None:
                    raise PermissionError("Session not found")
                print(audit_id)
            elif args.command == "transition":
                context = json.loads(args.context)
                if not isinstance(context, dict):
                    raise ValueError("Transition context must be an object")
                print(f"Authorize transition {args.event} with context {json.dumps(context, ensure_ascii=True)}?")
                if input('Type "I consent" to authorize this exact transition: ') != "I consent":
                    raise PermissionError("Explicit declaration required")
                event_id = uuid4().hex
                with writer_lock():
                    receipt = store.grant(
                        token, lifecycle_state(), operation="lifecycle", phase="transition",
                        resource=lifecycle_binding(event_id, args.event, context), purpose=args.event,
                        scopes=["lifecycle.transition"], expires=store.clock() + 60, declared=True,
                    )
                snapshot = submit_owner_transition(token, event_id, args.event, context, receipt)
                print(snapshot["current_state"])
            else:
                with writer_lock():
                    if args.command == "revoke-session":
                        store.revoke_session(token)
                    elif not store.withdraw(token, lifecycle_state(allow_pending=True), args.receipt):
                        raise PermissionError("Receipt not found or already withdrawn")
        else:
            store.verify_presence = verify_owner_presence
            token = store.issue_owner_session(owner_principal(), enroll=args.command == "enroll")
            print(token)
    except (PermissionError, OSError, sqlite3.Error, KeyError, ValueError, RuntimeError, EOFError) as exc:
        print(f"Owner operation refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
