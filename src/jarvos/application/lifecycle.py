"""Compose verified owner transitions and read-only lifecycle projections."""

from contextlib import nullcontext
from functools import partial
import json

from jarvos.governance.enforcement import LIFECYCLE_AUDIT_REASONS, LIFECYCLE_COMMANDS, require_transition
from jarvos.governance.kernel.state_machine import GuardError, StateMachine, StateMachinePorts, TRANSITIONS, TransitionError
from jarvos.governance.ports import LifecycleStore
from jarvos.infrastructure.storage import lifecycle, records
from jarvos.infrastructure.storage.access_guard import load_core_access_token


def _refuse(*args, **kwargs):
    raise PermissionError("Verified owner authorization is required")


def _state_machine(store, source, *, authorize_event, commit):
    return StateMachine(StateMachinePorts(
        load_snapshot=store.load_legacy_snapshot,
        persist_snapshot=lambda _: None,
        record_transition=_refuse,
        store=LifecycleStore(nullcontext, commit, store.read),
        read_audit_tail=lambda _: [],
        audit_rejection=_refuse,
        authorize_event=authorize_event,
    ), source=source)


def build_state_machine(access_token=None, caller="jarvos", source="jarvos_state_machine"):
    # Status readers have no transition writer or legacy audit access.
    if not access_token:
        load_core_access_token()
    store = lifecycle.LocalLifecycleStore(_refuse)
    return _state_machine(store, source, authorize_event=_refuse, commit=_refuse)


def lifecycle_binding(event_id, command, context):
    return json.dumps([event_id, command, context], sort_keys=True, separators=(",", ":"), allow_nan=False)


def _owner_event(canonical, snapshot, token, event_id, command, context, receipt, resource, revision):
    if command not in LIFECYCLE_COMMANDS:
        raise PermissionError("UNKNOWN_OPERATION")
    state = snapshot["current_state"]
    existing = snapshot["event_dedup_index"].get(event_id)
    replay_binding = None
    if existing:
        historical = existing.get("result_snapshot") or {}
        evidence = historical.get("last_consent") or {}
        if (state in {"REVOKED", "ERROR_SAFE", "PAUSED"}
                or existing.get("status") != "processed"
                or existing.get("event_type") != command
                or evidence.get("consent_receipt_id") != receipt
                or not isinstance(existing.get("verified_binding"), str)
                or not isinstance(receipt, str) or not receipt.startswith("local:")):
            raise PermissionError("HISTORICAL_EVENT")
        state = existing.get("previous_state")
        replay_binding = existing["verified_binding"]
    transition = next(row for row in TRANSITIONS if row["event"] == command)
    destination = existing.get("next_state") if existing else transition["destination"]
    if destination == "*":
        history = snapshot.get("state_history") or []
        destination = history[-1] if history else ""
    require_transition(command, state, destination, "owner")
    principal, binding, attempt = canonical.authorize_transition(
        token, state, receipt, resource, command=command, event_id=event_id,
        revision=revision, replay_binding=replay_binding,
    )
    return {
        "event_id": event_id,
        "event_type": command,
        "context": context,
        "_verified_binding": binding,
        "actor": {
            "actor_type": "user", "actor_id": principal,
            "auth_context": {"session": "verified-local", "device": "local", "method": "pam", "auth_strength": "owner"},
        },
        "consent": {
            "consent_receipt_id": receipt, "purpose": command,
            "scope": "lifecycle.transition", "retention": "session",
        },
    }, attempt


def submit_owner_transition(token, event_id, command, context, receipt):
    from jarvos.application.owner_privacy import owner_privacy_store

    if not isinstance(event_id, str) or not event_id or not isinstance(command, str) or not isinstance(context, dict):
        raise PermissionError("A valid event ID, command and context are required")
    resource = lifecycle_binding(event_id, command, context)
    receipt = receipt if isinstance(receipt, str) else ""
    canonical = owner_privacy_store()
    canonical.verify_lifecycle_owner(token)
    write_record = partial(
        records.store_record, access_token=load_core_access_token(), caller="jarvos", reconcile=True,
    )
    store = lifecycle.LocalLifecycleStore(write_record, canonical=canonical)
    attempt = None

    def authorize(snapshot, _event):
        nonlocal attempt
        event, attempt = _owner_event(
            canonical, snapshot, token, event_id, command, context, receipt, resource, revision,
        )
        return event

    def commit(snapshot, record):
        store.commit(snapshot, record, attempt=attempt)

    with store.transaction():
        snapshot = lifecycle.load_snapshot()
        revision = lifecycle.snapshot_revision(snapshot)
        machine = _state_machine(store, "jarvos_state_machine", authorize_event=authorize, commit=commit)
        try:
            result = machine.apply_event({})
        except (GuardError, TransitionError, PermissionError) as exc:
            # A published snapshot owns its disposition even if projection failed.
            if lifecycle.snapshot_revision(lifecycle.load_snapshot(), allow_pending=True) == revision:
                reason = str(exc)
                if isinstance(exc, GuardError):
                    reason = "GUARD_DENIED"
                elif reason not in LIFECYCLE_AUDIT_REASONS:
                    reason = "TRANSITION_DENIED"
                canonical.reject_transition(
                    token, event_id, command, resource, receipt, snapshot.get("current_state", "INIT"),
                    revision, reason,
                )
            raise
    return {"current_state": result["current_state"]}
