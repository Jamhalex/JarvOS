"""Route owner privacy independently of operational dispatch."""

import sqlite3

from jarvos.governance.enforcement import MINIMAL, OPERATIONAL, STATES
from jarvos.governance.kernel.state_machine import _is_state_valid
from jarvos.infrastructure.storage import lifecycle, session_vault
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.runtime_root import preflight_runtime
from jarvos.paths import installed_runtime


def lifecycle_state(*, allow_pending=False):
    snapshot = lifecycle.load_snapshot()
    lifecycle.snapshot_revision(snapshot, allow_pending=allow_pending)
    state = snapshot.get("current_state", "INIT")
    if state not in STATES:
        raise PermissionError("Lifecycle state unavailable")
    if not allow_pending and state in {MINIMAL, OPERATIONAL}:
        if not isinstance(snapshot.get("context"), dict) or not _is_state_valid(snapshot)[0]:
            raise PermissionError("Lifecycle context unavailable")
    return state


def owner_privacy_store():
    preflight_runtime()
    return LocalEnforcementStore(
        lifecycle.enforcement_directory(), enrolled_only=True, require_initialized=installed_runtime(),
    )


def owner_token(authorization):
    if authorization is None or not authorization.startswith("Bearer "):
        raise PermissionError("ACTOR_UNVERIFIED")
    return authorization[len("Bearer "):]


def _owner_privacy(method, path, authorization, *, confirmation=None):
    token = owner_token(authorization)
    store = owner_privacy_store()
    if method == "GET" and path in {"/audit", "/api/audit"}:
        store.verify_lifecycle_owner(token)
        try:
            lifecycle.reconcile_canonical_audit(store)
        except (OSError, ValueError, AttributeError, TypeError, KeyError, sqlite3.Error):
            # The canonical journal can still report durable entries and pending dispositions.
            pass
        entries = store.audit(token)
        return 200, entries if path == "/api/audit" else {"entries": entries}
    state = lifecycle_state(allow_pending=True)
    if method == "GET" and path == "/consents":
        return 200, {"ok": True, "consents": store.inspect(token, state)}
    parts = path.split("/")
    if method == "POST" and len(parts) == 4 and parts[1] == "consents" and parts[3] == "revoke":
        if not store.withdraw(token, state, parts[2]):
            return 404, {"error": "Consent not found"}
        return 200, {"ok": True, "consent_id": parts[2]}
    if method == "DELETE" and len(parts) == 3 and parts[1] == "sessions" and parts[2]:
        audit_id = _delete_session(token, state, parts[2], confirmation)
        return (200, {"ok": True, "audit_id": audit_id}) if audit_id else (404, {"error": "Session not found"})
    raise PermissionError("STATE_FORBIDS_OPERATION")


def _delete_session(token, state, domain, confirmation):
    if confirmation != domain:
        raise PermissionError("Exact deletion confirmation required")
    return owner_privacy_store().delete_private_data(
        token, state, f"session-vault:{domain}", lambda: session_vault.prepare_privacy_deletion(domain),
    )


def delete_session(token, domain, confirmation):
    with lifecycle.writer_lock():
        return _delete_session(token, lifecycle_state(allow_pending=True), domain, confirmation)
