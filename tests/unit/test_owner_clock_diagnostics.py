"""Deterministic examples for interpreting native owner time failures."""

import pytest

from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore


@pytest.fixture
def clock_owner(tmp_path):
    tick = [1000.0]
    store = LocalEnforcementStore(
        tmp_path / "governance",
        clock=lambda: tick[0],
        verify_presence=lambda principal, role, channel: (principal, role, channel) == (
            "fixture-owner", "owner", "native",
        ),
        enrolled_only=True,
    )
    return tick, store, store.issue_owner_session("fixture-owner", enroll=True)


def test_session_time_window_refuses_before_issuance_and_at_expiry(clock_owner):
    tick, store, token = clock_owner
    for now in (999.999, 1300.0):
        tick[0] = now
        with pytest.raises(PermissionError, match="^ACTOR_UNVERIFIED$"):
            store.verify_lifecycle_owner(token)
    for now in (1000.0, 1299.999):
        tick[0] = now
        store.verify_lifecycle_owner(token)


def test_receipt_time_boundary_is_distinct_from_owner_session_failure(clock_owner):
    tick, store, token = clock_owner
    binding = dict(operation="data", phase="read", resource="fixture:item",
                   purpose="fixture inspection", scopes=["fixture.item.read"])
    receipt = store.grant(token, "OPERATIONAL", expires=1060.0, declared=True, **binding)
    tick[0] = 1059.999
    assert store.authorize_bound_read(token, "OPERATIONAL", receipt, **binding)
    tick[0] = 1060.0
    store.verify_lifecycle_owner(token)
    with pytest.raises(PermissionError, match="^CONSENT_EXPIRED$"):
        store.authorize_bound_read(token, "OPERATIONAL", receipt, **binding)
    tick[0] = 999.999
    with pytest.raises(PermissionError, match="^ACTOR_UNVERIFIED$"):
        store.authorize_bound_read(token, "OPERATIONAL", receipt, **binding)


def test_revocation_still_wins_when_clock_moves_within_session_window(clock_owner):
    tick, store, token = clock_owner
    tick[0] = 1020.0
    store.revoke_session(token)
    tick[0] = 1001.0
    with pytest.raises(PermissionError, match="^ACTOR_UNVERIFIED$"):
        store.verify_lifecycle_owner(token)
