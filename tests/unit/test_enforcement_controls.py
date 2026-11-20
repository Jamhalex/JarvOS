from concurrent.futures import ThreadPoolExecutor

import pytest

from jarvos.governance.enforcement import REVOKED, require_rule, require_transition
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore


BINDING = dict(operation="action", resource="doc:1", purpose="edit", scopes=["local.write"])


@pytest.fixture
def enforcement(tmp_path):
    now = [100]
    store = LocalEnforcementStore(
        tmp_path / "privacy",
        clock=lambda: now[0],
        verify_presence=lambda principal, role, channel: (principal, role, channel) == ("owner", "owner", "native"),
    )
    token = store.issue_session("owner", "owner", "native")
    return store, token, now


def grant(store, token, **changes):
    request = dict(BINDING, phase="execute", expires=200, declared=True)
    return store.grant(token, "OPERATIONAL", **{**request, **changes})


def test_unverified_metadata_cannot_grant(enforcement):
    store, token, _ = enforcement
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        store.issue_session("owner", "owner", "self-declared")
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        grant(store, "local")
    with pytest.raises(PermissionError, match="Explicit declaration"):
        grant(store, token, declared=False)
    assert store.inspect(token, "OPERATIONAL") == []


def test_revoked_owner_privacy_has_no_operational_authority(enforcement):
    store, token, _ = enforcement
    receipt = grant(store, token)
    assert store.inspect(token, REVOKED)[0]["id"] == receipt
    assert store.withdraw(token, REVOKED, receipt)
    reloaded = LocalEnforcementStore(store.directory, clock=store.clock)
    assert reloaded.inspect(token, REVOKED)[0]["revoked"] == 1
    assert any(record["kind"] == "consent.withdraw" for record in reloaded.audit(token, REVOKED))
    with pytest.raises(PermissionError, match="STATE_FORBIDS_OPERATION"):
        store.challenge(token, REVOKED, receipt, level=2, **BINDING)
    with pytest.raises(PermissionError, match="STATE_FORBIDS_OPERATION"):
        require_transition("resume_system", REVOKED, "OPERATIONAL", "owner")
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        require_rule("personal_data", "delete", REVOKED, "agent")


def test_one_concurrent_consume_and_no_start_after_revocation(enforcement):
    store, token, _ = enforcement
    receipt = grant(store, token)
    challenge = store.challenge(token, "OPERATIONAL", receipt, level=2, **BINDING)

    def consume():
        try:
            return store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
        except PermissionError as exc:
            assert str(exc) == "CONFIRMATION_CONSUMED"
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        claims = list(executor.map(lambda _: consume(), range(2)))
    claim, = [value for value in claims if value]
    store.withdraw(token, "PAUSED", receipt)
    with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
        store.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)


def test_audit_failure_rolls_back_consumption_and_recovery_never_restarts(enforcement, monkeypatch):
    store, token, now = enforcement
    receipt = grant(store, token)
    challenge = store.challenge(token, "OPERATIONAL", receipt, level=3, **BINDING)
    store.declare(token, challenge, "I consent to the shown operation")
    with pytest.raises(PermissionError, match="CONFIRMATION_TOO_EARLY"):
        store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    now[0] += 5

    def fail(*args):
        raise OSError("journal unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_append", fail)
        with pytest.raises(OSError, match="journal unavailable"):
            store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)

    claim = store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    store.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    store.reconcile()
    with pytest.raises(PermissionError, match="STALE_REVISION"):
        store.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)


def test_legacy_receipt_does_not_authorize(enforcement):
    store, token, _ = enforcement
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        store.challenge(token, "OPERATIONAL", "legacy-receipt", level=2, **BINDING)


def test_terminal_dashboard_routes_use_verified_owner_and_preserve_state(tmp_path, monkeypatch):
    from jarvos.application.owner_privacy import owner_privacy_store
    from jarvos.infrastructure.storage import lifecycle
    from jarvos.interfaces.api.dashboard import DashboardHandler

    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    store = owner_privacy_store()
    store.verify_presence = lambda principal, role, channel: (principal, role, channel) == ("owner", "owner", "native")
    token = store.issue_owner_session("owner", enroll=True)
    receipt = grant_with_live_clock(store, token)
    lifecycle.persist_snapshot({"current_state": REVOKED, "_lifecycle_revision": 18})
    before = lifecycle.load_snapshot()

    handler = object.__new__(DashboardHandler)
    handler._require_local = lambda: True
    responses = []
    handler._json = lambda code, body: responses.append((code, body))

    def route(method, path, authorization=None):
        handler.headers = {"Authorization": authorization} if authorization else {}
        handler.path = path
        handler._dispatch(method)
        return responses[-1]

    assert route("GET", "/consents")[0] == 403
    bearer = f"Bearer {token}"
    assert route("GET", "/consents", bearer)[1]["consents"][0]["id"] == receipt
    assert route("POST", f"/consents/{receipt}/revoke", bearer)[0] == 200
    assert route("GET", "/audit", bearer)[0] == 200
    assert route("POST", "/airlock/plan/one/execute", bearer)[0] == 403
    assert lifecycle.load_snapshot() == before


def grant_with_live_clock(store, token):
    return grant(store, token, expires=store.clock() + 30)


def test_enforcement_store_refuses_linked_path(tmp_path):
    from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore

    target = tmp_path / "target"
    target.mkdir(mode=0o700)
    alias = tmp_path / "alias"
    alias.symlink_to(target, target_is_directory=True)
    with pytest.raises(PermissionError, match="owner-only"):
        with LocalEnforcementStore(alias).transaction():
            pytest.fail("linked enforcement directory was opened")
