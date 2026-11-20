"""Exercise the Pass 6E projection through the closed Pass 7E profile."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, fields, replace
from threading import Event

import pytest

from jarvos.application import lifecycle as lifecycle_app
from jarvos.application.lifecycle_history_read import LIFECYCLE_HISTORY_READ, HistoryPage, HistoryRequest
from jarvos.application.microkernel.lifecycle import Failure, ServiceUnavailable
from jarvos.domain.events.facts import LifecycleState
from jarvos.infrastructure.storage import lifecycle, session_vault
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.event_coordination import SyntheticLifecycleHistory, SyntheticLifecyclePublisher
from jarvos.infrastructure.storage.event_replay import SyntheticReplay
from jarvos.infrastructure.storage.event_sqlite import EventUnavailable, SyntheticEventStore
from jarvos.interfaces.api.dashboard import DashboardHandler
from tests.helpers.microkernel_event_projection import CONSUMER, PROVIDER, projection_kernel, read_through
from tests.unit.test_event_coordination import Fixture, sql


def claims(fixture):
    return sql(fixture.canonical_path, "SELECT COUNT(*) FROM claims")[0][0]


def read_audits(fixture):
    return sql(fixture.canonical_path, "SELECT reference FROM journal WHERE kind='audit.read' ORDER BY rowid")


@pytest.fixture
def history_runtime(tmp_path, monkeypatch):
    fixture = Fixture(tmp_path, monkeypatch)
    fixture.onboard()
    fixture.publish()
    history = fixture.history()
    receipt = fixture.receipt(history)
    fixture.build(history, receipt)
    return fixture, history, HistoryRequest(fixture.token, receipt)


def test_authorized_projection_releases_only_audited_minimized_pages(history_runtime):
    fixture, history, request = history_runtime
    kernel = projection_kernel(history.read_page)
    kernel.start()
    try:
        handle = kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        with handle.admit() as port:
            assert {name for name in dir(port) if not name.startswith("_")} == {"read_page"}
        assert read_audits(fixture) == []
        page = read_through(handle, replace(request, limit=2))
        assert type(page) is HistoryPage
        assert {field.name for field in fields(page)} == {"count", "entries", "has_more"}
        assert {field.name for field in fields(page.entries[0])} == {"previous", "current"}
        assert [(item.previous, item.current) for item in page.entries] == [
            (LifecycleState.INIT, LifecycleState.AUTHORITY_CONFIRMED),
            (LifecycleState.AUTHORITY_CONFIRMED, LifecycleState.LIMITS_DEFINED),
        ]
        assert page.count == 5 and page.has_more
        assert read_audits(fixture) == [("",)]
        with pytest.raises(FrozenInstanceError):
            page.count = 0
        with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
            read_through(handle, replace(request, receipt=fixture.receipt(history, resource="other")))
        tail = read_through(handle, replace(request, offset=4))
        assert tail.count == 5 and not tail.has_more
        assert [item.current for item in tail.entries] == [LifecycleState.OPERATIONAL]
        assert read_audits(fixture) == [("",), ("",)]
        assert claims(fixture) == 0
    finally:
        assert kernel.shutdown().complete


def test_concurrent_withdrawal_serializes_through_audit_commit_and_denies_continuation(history_runtime, monkeypatch):
    fixture, history, request = history_runtime
    reading, release, withdrawing = Event(), Event(), Event()
    original = SyntheticReplay.read_page

    def held_read(*args, **kwargs):
        page = original(*args, **kwargs)
        reading.set()
        assert release.wait(5)
        return page

    def withdraw():
        withdrawing.set()
        with lifecycle.writer_lock():
            return fixture.canonical.withdraw(fixture.token, "OPERATIONAL", request.receipt)

    monkeypatch.setattr(SyntheticReplay, "read_page", held_read)
    kernel = projection_kernel(history.read_page)
    kernel.start()
    try:
        handle = kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        with ThreadPoolExecutor(max_workers=2) as pool:
            reader = pool.submit(read_through, handle, replace(request, limit=1))
            try:
                assert reading.wait(5)
                revocation = pool.submit(withdraw)
                assert withdrawing.wait(5)
                assert not revocation.done()
                assert read_audits(fixture) == []
            finally:
                release.set()
            assert reader.result(5).has_more
            assert revocation.result(5)
        with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
            read_through(handle, replace(request, offset=1))
        assert sql(fixture.canonical_path, "SELECT kind FROM journal WHERE kind IN "
                   "('audit.read','consent.withdraw') ORDER BY rowid") == [
                       ("audit.read",), ("consent.withdraw",),
                   ]
    finally:
        assert kernel.shutdown().complete


def test_expiration_during_release_discards_page_and_pending_audit(history_runtime, monkeypatch):
    fixture, history, request = history_runtime
    original = SyntheticReplay.read_page

    def expiring_read(*args, **kwargs):
        page = original(*args, **kwargs)
        fixture.time = 1060.0
        return page

    monkeypatch.setattr(SyntheticReplay, "read_page", expiring_read)
    kernel = projection_kernel(history.read_page)
    kernel.start()
    try:
        with pytest.raises(PermissionError, match="CONSENT_EXPIRED"):
            read_through(kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ), request)
        assert read_audits(fixture) == []
    finally:
        assert kernel.shutdown().complete


def test_mandatory_audit_failure_withholds_page(history_runtime):
    fixture, history, request = history_runtime
    sql(fixture.canonical_path, """
        CREATE TRIGGER refuse_projection_audit BEFORE INSERT ON journal WHEN NEW.kind='audit.read'
        BEGIN SELECT RAISE(ABORT, 'synthetic mandatory read audit fault'); END
    """)
    kernel = projection_kernel(history.read_page)
    kernel.start()
    try:
        handle = kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        with pytest.raises(sqlite3.IntegrityError, match="mandatory read audit fault"):
            read_through(handle, request)
        assert read_audits(fixture) == []
    finally:
        assert kernel.shutdown().complete


def test_old_checkpoint_and_old_handle_cannot_release(history_runtime):
    fixture, history, request = history_runtime
    first = projection_kernel(history.read_page)
    first.start()
    stale = first.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
    assert first.shutdown().complete
    (checkpoint,), = sql(fixture.path, "SELECT payload FROM synthetic_replay_v1")
    fixture.build(history, request.receipt)
    sql(fixture.path, "UPDATE synthetic_replay_v1 SET payload=?", (checkpoint,))
    replacement = projection_kernel(history.read_page)
    replacement.start()
    try:
        fresh = replacement.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        assert stale.generation != fresh.generation
        with pytest.raises(ServiceUnavailable):
            read_through(stale, request)
        with pytest.raises(EventUnavailable, match="withheld"):
            read_through(fresh, request)
        assert read_audits(fixture) == []
    finally:
        assert replacement.shutdown().complete


@pytest.mark.parametrize("transition", ["pause_system", "revoke_consent"])
def test_published_history_rechecks_live_lifecycle(history_runtime, transition):
    fixture, history, request = history_runtime
    kernel = projection_kernel(history.read_page)
    kernel.start()
    try:
        handle = kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        assert read_through(handle, request).count == 5
        lifecycle_app.submit_owner_transition(*fixture.prepare(transition, {}))
        with pytest.raises(EventUnavailable, match="withheld"):
            read_through(handle, request)
        assert read_audits(fixture) == [("",)]
    finally:
        assert kernel.shutdown().complete


@pytest.mark.parametrize("fault", ["event_store", "witness", "disabled"])
def test_projection_failure_preserves_independent_canonical_protections(history_runtime, monkeypatch, fault):
    fixture, history, request = history_runtime
    kernel = projection_kernel(
        history.read_page,
        disabled=(PROVIDER,) if fault == "disabled" else (),
        health=lambda _: fixture.path.is_file(),
    )
    kernel.start()
    try:
        if fault == "disabled":
            with pytest.raises(ServiceUnavailable):
                kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        else:
            handle = kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
            if fault == "event_store":
                fixture.path.rename(fixture.path.with_suffix(".offline"))
                with pytest.raises(sqlite3.OperationalError, match="unable to open database file"):
                    read_through(handle, request)
                assert kernel.check_health(PROVIDER).failure is Failure.HEALTH_FAILED
                with pytest.raises(ServiceUnavailable):
                    read_through(handle, request)
            else:
                def offline(_profile):
                    raise EventUnavailable("synthetic witness unavailable")

                monkeypatch.setattr(fixture.witness, "guard", offline)
                with pytest.raises(EventUnavailable, match="withheld"):
                    read_through(handle, request)
        assert read_audits(fixture) == []
        extra_receipt = fixture.receipt(history)
        revoke = fixture.prepare("revoke_consent", {})
        session_vault.store_session("fixture.test", {"cookies": []}, 10)
        with lifecycle.writer_lock():
            assert fixture.canonical.withdraw(fixture.token, "OPERATIONAL", request.receipt)
        assert lifecycle_app.submit_owner_transition(*revoke)["current_state"] == "REVOKED"
        snapshot = lifecycle.load_snapshot()
        handler = object.__new__(DashboardHandler)
        handler.headers = {
            "Authorization": f"Bearer {fixture.token}", "X-JarvOS-Confirm-Delete": "fixture.test",
        }
        assert handler._dispatch_protected("GET", "/audit")[0] == 200
        with lifecycle.writer_lock():
            status, body = handler._dispatch_protected("GET", "/consents")
            assert status == 200 and any(row["id"] == extra_receipt for row in body["consents"])
            assert handler._dispatch_protected("POST", f"/consents/{extra_receipt}/revoke")[0] == 200
            assert handler._dispatch_protected("DELETE", "/sessions/fixture.test")[0] == 200
        assert not session_vault.get_session_metadata("fixture.test")
        assert lifecycle.load_snapshot() == snapshot
        assert claims(fixture) == 0
    finally:
        assert kernel.shutdown().complete


def test_startup_and_shutdown_leave_event_store_witness_and_canonical_state_untouched(tmp_path, monkeypatch):
    fixture = Fixture(tmp_path, monkeypatch)
    fixture.onboard()
    history = fixture.history()
    before = fixture.path.read_bytes()
    canonical = sql(fixture.canonical_path, "SELECT * FROM journal ORDER BY rowid")
    snapshot = lifecycle.load_snapshot()

    def forbidden(*_args, **_kwargs):
        pytest.fail("startup or shutdown touched projection, publication, or execution")

    with monkeypatch.context() as patch:
        for cls, method in (
            (SyntheticLifecyclePublisher, "reconcile"), (SyntheticEventStore, "_connection"),
            (SyntheticLifecycleHistory, "read_page"), (SyntheticReplay, "start"),
            (SyntheticReplay, "step"), (LocalEnforcementStore, "authorize_transition"),
            (LocalEnforcementStore, "reserve"), (LocalEnforcementStore, "start"),
        ):
            patch.setattr(cls, method, forbidden)
        patch.setattr(fixture.witness, "guard", forbidden)
        kernel = projection_kernel(history.read_page)
        kernel.start()
        kernel.handle(CONSUMER, LIFECYCLE_HISTORY_READ)
        assert kernel.shutdown().complete
    assert fixture.path.read_bytes() == before
    assert fixture.outbox_count() == 0
    assert fixture.witness.heads == {}
    assert sql(fixture.canonical_path, "SELECT * FROM journal ORDER BY rowid") == canonical
    assert lifecycle.load_snapshot() == snapshot
    assert claims(fixture) == 0
