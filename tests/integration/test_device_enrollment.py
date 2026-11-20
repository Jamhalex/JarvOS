import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest

from jarvos.application import lifecycle as lifecycle_app, owner_privacy
from jarvos.domain.interoperability.contracts import TrustRefusal
from jarvos.domain.interoperability.messages import decode, encode
from jarvos.domain.interoperability.model import TrustModel
from jarvos.domain.interoperability.ports import OwnerAction
from jarvos.governance.kernel.state import STATE
from jarvos.infrastructure.storage import lifecycle, session_vault
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.interfaces.api.dashboard import DashboardHandler
from tests.helpers.device_enrollment import Sample, Swatch, SyntheticEnrollment
from tests.helpers.runtime import init_runtime_security
from tests.integration.test_microkernel_item_read import OPERATIONAL
from tests.unit.test_device_trust import Fixture, InMemoryTransport, ref


class Runtime(Fixture):
    def __init__(self, root, monkeypatch, *, installation=1):
        super().__init__()
        if installation != 1:
            self.authority = replace(self.authority, installation=ref(installation))
            self.model = TrustModel(self.authority, self.projection, 1, self.clock, self.owner, self.custody)
            self.device = replace(self.device, ref=replace(self.device.ref, authority=self.authority))
            self.offer = replace(self.offer, candidate=self.device)
            self.response = replace(self.response, candidate=self.device)
            self.session = replace(self.session, identity=self.device)
            self.scope = replace(self.scope, device=self.device.ref)
            self.grant = replace(self.grant, scope=self.scope)
            self.request = replace(self.request, scope=self.scope)
            self.custody.pairings.add((self.offer, self.response))
            self.custody.live_requests.add((self.session, self.request))
        monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(root))
        monkeypatch.setattr(STATE, "sanctuary_enabled", False)
        init_runtime_security(str(root))
        lifecycle.persist_snapshot(OPERATIONAL)
        self.canonical = LocalEnforcementStore(
            lifecycle.enforcement_directory(), clock=self.clock, enrolled_only=True,
            verify_presence=lambda principal, role, channel: (principal, role, channel) == ("owner", "owner", "native"),
        )
        monkeypatch.setattr(owner_privacy, "owner_privacy_store", lambda: self.canonical)
        self.token = self.canonical.issue_owner_session("owner", enroll=True)
        self.path = self.canonical.directory / "enforcement.sqlite3"
        self.rows = (
            Sample(self.scope.context, Swatch.GREEN, 120),
            Sample(ref(99), Swatch.GREEN, 120),
            Sample(self.scope.context, Swatch.GREEN, 120, visible=False),
            Sample(self.scope.context, Swatch.BLUE, 120, suppressed=True),
            Sample(self.scope.context, Swatch.BLUE, 100),
            Sample(self.scope.context, Swatch.BLUE, 120),
        )
        self.source = lambda: self.rows
        self.adapter = self.reopen()
        self.adapter.initialize()

    def reopen(self):
        return SyntheticEnrollment(
            self.canonical, self.model, self.token, lambda: self.source(), lambda payload: b"fixture:" + payload,
        )

    def sql(self, statement, args=()):
        with sqlite3.connect(self.path) as db:
            return db.execute(statement, args).fetchall()

    def enrollment(self):
        self.adapter.open_pairing(self.token, self.offer, self.approval(OwnerAction.OPEN_PAIRING, self.offer))
        return self.finish()

    def finish(self):
        return self.adapter.complete_pairing(
            self.token, self.response, self.approval(OwnerAction.COMPLETE_PAIRING, self.response),
        )

    def authorize(self):
        return self.adapter.grant(self.token, self.grant, self.approval(OwnerAction.ISSUE_GRANT, self.grant))

    def withdraw(self):
        self.adapter.withdraw(
            self.token, self.scope.receipt, self.approval(OwnerAction.WITHDRAW, self.scope.receipt),
        )

    def kinds(self, kind):
        return self.sql("SELECT reference FROM journal WHERE kind=? ORDER BY rowid", (kind,))

    def assert_no_release(self):
        assert self.kinds("fixture.device.release") == []
        assert self.sql("SELECT * FROM fixture_device_releases") == []


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    return Runtime(tmp_path, monkeypatch)


def test_native_owner_and_separate_approval_enroll_but_do_not_grant(runtime):
    offer_approval = runtime.approval(OwnerAction.OPEN_PAIRING, runtime.offer)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        runtime.adapter.open_pairing("companion", runtime.offer, offer_approval)
    runtime.adapter.open_pairing(runtime.token, runtime.offer, offer_approval)
    with pytest.raises(TrustRefusal, match="approval"):
        runtime.adapter.complete_pairing(runtime.token, runtime.response, offer_approval)
    assert runtime.finish() == runtime.device
    runtime.adapter = runtime.reopen()
    assert runtime.finish() == runtime.device
    assert len(runtime.kinds("fixture.device.enroll")) == 1
    assert runtime.sql("SELECT * FROM fixture_device_receipts") == []
    with pytest.raises(TrustRefusal, match="read grant"):
        runtime.adapter.release(runtime.request, runtime.session)
    with pytest.raises(TrustRefusal, match="approval"):
        runtime.adapter.grant(runtime.token, runtime.grant, offer_approval)
    runtime.assert_no_release()


def test_exact_snapshot_is_filtered_before_count_and_audited_before_inert_transport(runtime, monkeypatch):
    runtime.enrollment()
    canonical_ref = runtime.authorize()

    def forbidden(*_args, **_kwargs):
        pytest.fail("read path invoked execution or a canonical command")

    for method in ("reserve", "start", "authorize_transition"):
        monkeypatch.setattr(LocalEnforcementStore, method, forbidden)
    monkeypatch.setattr(lifecycle_app, "submit_owner_transition", forbidden)
    snapshot = lifecycle.load_snapshot()

    class AuditCheckingTransport(InMemoryTransport):
        def send(self, frame):
            rows = runtime.sql("SELECT release.revision, journal.kind FROM fixture_device_releases AS release "
                               "JOIN journal ON journal.id=release.audit_id")
            assert rows == [(1, "fixture.device.release")]
            super().send(frame)

    transport = AuditCheckingTransport()
    transport.frames.append(encode(runtime.request))
    runtime.adapter.exchange(transport, runtime.session)
    response = decode(transport.receive())
    assert response.snapshot.scope == runtime.scope
    assert response.expires == 105
    assert json.loads(response.ciphertext[len(b"fixture:"):]) == {"count": 2, "swatches": ["blue", "green"]}
    assert runtime.sql("SELECT revoked FROM receipts WHERE id=?", (canonical_ref,)) == [(0,)]
    assert runtime.sql("SELECT count(*) FROM claims") == [(0,)]
    assert lifecycle.load_snapshot() == snapshot
    audit_ref, = runtime.kinds("fixture.device.release")[0]
    assert len(audit_ref) == 64 and runtime.scope.receipt.hex not in audit_ref


@pytest.mark.parametrize("fault", ["expired", "canonical_withdrawal", "adapter_withdrawal", "owner_session",
                                  "sanctuary", "paused", "context", "generation"])
def test_current_canonical_and_exact_device_checks_withhold(runtime, fault):
    runtime.enrollment()
    canonical_ref = runtime.authorize()
    request = runtime.request
    if fault == "expired":
        runtime.clock.now = 130
    elif fault == "canonical_withdrawal":
        assert runtime.canonical.withdraw(runtime.token, "OPERATIONAL", canonical_ref)
    elif fault == "adapter_withdrawal":
        runtime.withdraw()
    elif fault == "owner_session":
        runtime.canonical.revoke_session(runtime.token)
    elif fault == "sanctuary":
        STATE.sanctuary_enabled = True
    elif fault == "paused":
        lifecycle.persist_snapshot({**OPERATIONAL, "current_state": "PAUSED"})
    else:
        scope = (replace(runtime.scope, context=ref(88)) if fault == "context" else
                 replace(runtime.scope, device=replace(runtime.device.ref, generation=2)))
        request = replace(request, scope=scope)
        runtime.custody.live_requests.add((runtime.session, request))
    with pytest.raises((PermissionError, TrustRefusal)):
        runtime.reopen().release(request, runtime.session)
    runtime.assert_no_release()


def test_foreign_installation_refuses_even_with_matching_local_ids(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        local = Runtime(tmp_path / "local", patch)
        local.enrollment()
        local.authorize()
        first_request, first_session = local.request, local.session
    with monkeypatch.context() as patch:
        other = Runtime(tmp_path / "other", patch, installation=55)
        other.enrollment()
        other.authorize()
        assert first_request.scope.receipt == other.scope.receipt
        other.custody.live_requests.add((first_session, first_request))
        with pytest.raises(TrustRefusal, match="not enrolled"):
            other.adapter.release(first_request, first_session)
        with pytest.raises(PermissionError, match="installation"):
            local.adapter.release(first_request, first_session)
        other.assert_no_release()


def test_retirement_and_replacement_survive_adapter_reconstruction(runtime):
    runtime.enrollment()
    canonical_ref = runtime.authorize()
    retired = runtime.device.ref
    approval = runtime.approval(OwnerAction.RETIRE, retired)
    runtime.adapter.retire(runtime.token, retired, approval)
    runtime.adapter = runtime.reopen()
    runtime.adapter.retire(runtime.token, retired, approval)
    assert len(runtime.kinds("fixture.device.retire")) == 1
    assert runtime.sql("SELECT revoked FROM receipts WHERE id=?", (canonical_ref,)) == [(1,)]
    with pytest.raises(TrustRefusal, match="device session unavailable"):
        runtime.adapter.release(runtime.request, runtime.session)
    replacement = replace(runtime.device, ref=replace(retired, device_id=ref(91)), key_fingerprint=b"r" * 32)
    offer = replace(runtime.offer, candidate=replacement, challenge=ref(92))
    response = replace(runtime.response, candidate=replacement, challenge=offer.challenge)
    runtime.custody.pairings.add((offer, response))
    runtime.adapter.open_pairing(runtime.token, offer, runtime.approval(OwnerAction.OPEN_PAIRING, offer))
    runtime.adapter.complete_pairing(runtime.token, response, runtime.approval(OwnerAction.COMPLETE_PAIRING, response))
    scope = replace(runtime.scope, device=replacement.ref)
    request = replace(runtime.request, scope=scope)
    session = replace(runtime.session, identity=replacement)
    runtime.custody.live_requests.add((session, request))
    with pytest.raises(TrustRefusal, match="read grant"):
        runtime.adapter.release(request, session)
    inherited = replace(runtime.grant, scope=scope, evidence_revision=1)
    with pytest.raises(TrustRefusal, match="grant binding"):
        runtime.adapter.grant(runtime.token, inherited, runtime.approval(OwnerAction.ISSUE_GRANT, inherited))
    new_grant = replace(inherited, scope=replace(scope, receipt=ref(93)))
    runtime.adapter.grant(runtime.token, new_grant, runtime.approval(OwnerAction.ISSUE_GRANT, new_grant))
    request = replace(request, scope=new_grant.scope)
    runtime.custody.live_requests.add((session, request))
    assert runtime.adapter.release(request, session).snapshot.scope == new_grant.scope


def test_concurrent_withdrawal_serializes_with_release(runtime):
    runtime.enrollment()
    canonical_ref = runtime.authorize()
    building, resume, withdrawing = Event(), Event(), Event()

    def blocked_source():
        building.set()
        assert resume.wait(5)
        return runtime.rows

    def withdraw():
        withdrawing.set()
        with lifecycle.writer_lock():
            return runtime.canonical.withdraw(runtime.token, "OPERATIONAL", canonical_ref)

    runtime.source = blocked_source
    with ThreadPoolExecutor(max_workers=2) as pool:
        read = pool.submit(runtime.adapter.release, runtime.request, runtime.session)
        try:
            assert building.wait(5)
            denial = pool.submit(withdraw)
            assert withdrawing.wait(5)
            assert not denial.done()
            runtime.assert_no_release()
        finally:
            resume.set()
        assert read.result(5).snapshot.revision == 1
        assert denial.result(5)
    assert runtime.sql("SELECT kind FROM journal WHERE kind IN "
                       "('fixture.device.release','consent.withdraw') ORDER BY rowid") == [
                           ("fixture.device.release",), ("consent.withdraw",),
                       ]
    next_read = replace(runtime.request, challenge=ref(95))
    runtime.custody.live_requests.add((runtime.session, next_read))
    with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
        runtime.reopen().release(next_read, runtime.session)


def test_sanctuary_is_rechecked_after_source_before_audit(runtime):
    runtime.enrollment()
    runtime.authorize()

    def changing_source():
        STATE.sanctuary_enabled = True
        return runtime.rows

    runtime.source = changing_source
    with pytest.raises(PermissionError, match="Sanctuary"):
        runtime.adapter.release(runtime.request, runtime.session)
    runtime.assert_no_release()


def test_expiry_during_snapshot_build_withholds_and_records_clock_floor(runtime):
    runtime.enrollment()
    runtime.authorize()

    def expiring_source():
        runtime.clock.now = 130
        return runtime.rows

    runtime.source = expiring_source
    with pytest.raises(TrustRefusal, match="read grant"):
        runtime.adapter.release(runtime.request, runtime.session)
    runtime.assert_no_release()
    runtime.clock.now = 100
    with pytest.raises(TrustRefusal, match="continuity"):
        runtime.reopen().release(runtime.request, runtime.session)


@pytest.mark.parametrize("fault", ["mandatory_audit", "release_bookkeeping"])
def test_release_transaction_rolls_back_on_interruption_and_retries_once(runtime, fault):
    runtime.enrollment()
    runtime.authorize()
    if fault == "mandatory_audit":
        runtime.sql("CREATE TRIGGER fixture_fail BEFORE INSERT ON journal WHEN NEW.kind='fixture.device.release' "
                    "BEGIN SELECT RAISE(ABORT, 'fixture interruption'); END")
    else:
        runtime.sql("CREATE TRIGGER fixture_fail BEFORE INSERT ON fixture_device_releases "
                    "BEGIN SELECT RAISE(ABORT, 'fixture interruption'); END")
    with pytest.raises(sqlite3.IntegrityError, match="fixture interruption"):
        runtime.adapter.release(runtime.request, runtime.session)
    runtime.assert_no_release()
    runtime.sql("DROP TRIGGER fixture_fail")
    assert runtime.reopen().release(runtime.request, runtime.session).snapshot.revision == 1
    with pytest.raises(TrustRefusal, match="live request"):
        runtime.reopen().release(runtime.request, runtime.session)
    assert len(runtime.kinds("fixture.device.release")) == 1


def test_interrupted_enrollment_preserves_pending_and_retries_idempotently(runtime):
    runtime.adapter.open_pairing(runtime.token, runtime.offer, runtime.approval(OwnerAction.OPEN_PAIRING, runtime.offer))
    runtime.sql("CREATE TRIGGER fixture_fail BEFORE INSERT ON journal WHEN NEW.kind='fixture.device.enroll' "
                "BEGIN SELECT RAISE(ABORT, 'fixture enrollment interruption'); END")
    with pytest.raises(sqlite3.IntegrityError, match="enrollment interruption"):
        runtime.finish()
    assert runtime.kinds("fixture.device.enroll") == []
    with pytest.raises(TrustRefusal, match="not enrolled"):
        runtime.authorize()
    runtime.sql("DROP TRIGGER fixture_fail")
    runtime.adapter = runtime.reopen()
    assert runtime.finish() == runtime.finish() == runtime.device
    assert len(runtime.kinds("fixture.device.enroll")) == 1


def test_retirement_and_canonical_withdrawal_commit_together(runtime):
    runtime.enrollment()
    canonical_ref = runtime.authorize()
    device = runtime.device.ref
    proof = runtime.approval(OwnerAction.RETIRE, device)
    runtime.sql("CREATE TRIGGER fixture_fail BEFORE INSERT ON journal WHEN NEW.kind='fixture.device.retire' "
                "BEGIN SELECT RAISE(ABORT, 'fixture retirement interruption'); END")
    with pytest.raises(sqlite3.IntegrityError, match="retirement interruption"):
        runtime.adapter.retire(runtime.token, device, proof)
    assert runtime.sql("SELECT revoked FROM receipts WHERE id=?", (canonical_ref,)) == [(0,)]
    assert runtime.kinds("consent.withdraw") == []
    runtime.sql("DROP TRIGGER fixture_fail")
    runtime.reopen().retire(runtime.token, device, proof)
    assert runtime.sql("SELECT revoked FROM receipts WHERE id=?", (canonical_ref,)) == [(1,)]
    assert len(runtime.kinds("fixture.device.retire")) == 1
    assert len(runtime.kinds("consent.withdraw")) == 1


def test_lost_handoff_does_not_replay_release_and_protective_paths_remain_local(runtime):
    runtime.enrollment()
    canonical_ref = runtime.authorize()

    class OfflineTransport(InMemoryTransport):
        def send(self, _frame):
            raise OSError("fixture disconnected")

    transport = OfflineTransport()
    transport.frames.append(encode(runtime.request))
    with pytest.raises(OSError, match="disconnected"):
        runtime.adapter.exchange(transport, runtime.session)
    with pytest.raises(TrustRefusal, match="live request"):
        runtime.reopen().release(runtime.request, runtime.session)
    assert len(runtime.kinds("fixture.device.release")) == 1

    command, event_id = "revoke_consent", "fixture-revoke-without-companion"
    transition = runtime.canonical.grant(
        runtime.token, "OPERATIONAL", operation="lifecycle", phase="transition",
        resource=lifecycle_app.lifecycle_binding(event_id, command, {}), purpose=command,
        scopes=["lifecycle.transition"], expires=150, declared=True,
    )
    session_vault.store_session("fixture.test", {"cookies": []}, 10)
    assert lifecycle_app.submit_owner_transition(runtime.token, event_id, command, {}, transition) == {
        "current_state": "REVOKED",
    }
    before = lifecycle.load_snapshot()
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {runtime.token}", "X-JarvOS-Confirm-Delete": "fixture.test"}
    assert handler._dispatch_protected("GET", "/audit")[0] == 200
    with lifecycle.writer_lock():
        assert handler._dispatch_protected("GET", "/consents")[0] == 200
        assert handler._dispatch_protected("POST", f"/consents/{canonical_ref}/revoke")[0] == 200
        assert handler._dispatch_protected("DELETE", "/sessions/fixture.test")[0] == 200
    assert not session_vault.get_session_metadata("fixture.test")
    assert lifecycle.load_snapshot() == before
    assert runtime.sql("SELECT count(*) FROM claims") == [(0,)]
