import sqlite3
from dataclasses import replace
from hashlib import sha256
from os import urandom

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from jarvos.application import lifecycle as lifecycle_app
from jarvos.domain.interoperability.contracts import CleanupStatus, TrustRefusal
from jarvos.domain.interoperability.messages import decode, encode
from jarvos.domain.interoperability.ports import OwnerAction
from jarvos.infrastructure.storage import lifecycle
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from tests.helpers.encrypted_replica import CompanionReplica, ReplicaAuthority, Witness, _aad
from tests.integration.test_device_enrollment import Runtime
from tests.unit.test_device_trust import ref


class ReplicaFixture:
    def __init__(self, root, monkeypatch):
        self.runtime = Runtime(root / "authority", monkeypatch)
        self.signer = Ed25519PrivateKey.generate()
        self.device_keys = {self.runtime.device.ref: Ed25519PrivateKey.generate()}
        self.authority = self.reopen_authority()
        self.authority.initialize_privacy()
        self.runtime.adapter = self.authority
        self.runtime.enrollment()
        self.canonical_receipt = self.runtime.authorize()
        self.path = root / "companion.sqlite"
        self.scope = self.runtime.scope
        self.witness = Witness(self.scope)
        self.replica = self.reopen_replica()
        self.replica.initialize()
        self.sequence = 200

    def reopen_authority(self):
        runtime = self.runtime
        return ReplicaAuthority(
            runtime.canonical, runtime.model, runtime.token, lambda: runtime.source(), self.signer,
            lambda device: self.device_keys[device].public_key(),
            lambda scope, directive: scope == self.scope and self.reopen_replica().proves_empty(directive),
        )

    def reopen_replica(self):
        return CompanionReplica(
            self.path, self.scope, self.witness, self.signer.public_key(),
            self.device_keys[self.scope.device], self.runtime.clock,
        )

    def request(self, *, scope=None, session=None):
        self.sequence += 1
        session = self.runtime.session if session is None else session
        request = replace(
            self.runtime.request, scope=self.scope if scope is None else scope,
            challenge=ref(self.sequence), session_id=session.session_id,
        )
        self.runtime.custody.live_requests.add((session, request))
        return request

    def present(self, **kwargs):
        return self.replica.present(self.authority, self.request(), self.runtime.session, **kwargs)

    def notice(self):
        return self.authority.notice(self.request(), self.runtime.session)

    def slot(self):
        with sqlite3.connect(self.path) as db:
            return db.execute("SELECT floor, terminal, frame FROM replica").fetchone()

    def audit(self, category):
        return self.runtime.kinds("fixture.replica." + category)


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    return ReplicaFixture(tmp_path, monkeypatch)


def test_encrypted_snapshot_and_fresh_online_authorization_only(fixture, monkeypatch):
    def forbidden(*_args, **_kwargs):
        pytest.fail("replica reached execution or a lifecycle command")

    for name in ("reserve", "start", "authorize_transition"):
        monkeypatch.setattr(LocalEnforcementStore, name, forbidden)
    monkeypatch.setattr(lifecycle_app, "submit_owner_transition", forbidden)
    baseline = lifecycle.load_snapshot()
    assert fixture.present() == ("blue", "green")
    first = decode(fixture.slot()[2])
    assert b'"swatches"' not in fixture.path.read_bytes()
    assert b'["blue","green"]' not in first.ciphertext
    with pytest.raises(TrustRefusal, match="online authority"):
        fixture.replica.present(None, fixture.request(), fixture.runtime.session)
    fixture.replica = fixture.reopen_replica()
    assert fixture.present() == ("blue", "green")
    second = decode(fixture.slot()[2])
    assert first.snapshot.revision < second.snapshot.revision
    assert first.ciphertext != second.ciphertext
    assert fixture.runtime.sql("SELECT count(*) FROM claims") == [(0,)]
    assert lifecycle.load_snapshot() == baseline


@pytest.mark.parametrize("point", ["before_commit", "after_commit"])
def test_interrupted_replacement_recovers_without_partial_slot_or_replay(fixture, point):
    assert fixture.present() == ("blue", "green")
    old = fixture.slot()
    request = fixture.request()

    def interrupt(where):
        if where == point:
            raise OSError("fixture interrupted")

    with pytest.raises(OSError, match="interrupted"):
        fixture.replica.present(fixture.authority, request, fixture.runtime.session, fault=interrupt)
    if point == "before_commit":
        assert fixture.slot() == old
        assert fixture.witness.prepared is None
    else:
        assert decode(fixture.slot()[2]).snapshot.revision == 2
        assert fixture.witness.prepared is not None
    fixture.replica = fixture.reopen_replica()
    with pytest.raises(TrustRefusal, match="live request"):
        fixture.replica.present(fixture.reopen_authority(), request, fixture.runtime.session)
    assert fixture.present() == ("blue", "green")
    assert fixture.witness.prepared is None
    assert decode(fixture.slot()[2]).snapshot.revision == 3


@pytest.mark.parametrize("damage", ["ciphertext", "incomplete", "metadata"])
def test_incomplete_or_corrupt_authorized_content_is_never_installed(fixture, monkeypatch, damage):
    fixture.present()
    old_slot = fixture.slot()
    original = fixture.authority.fresh

    def tamper(request, session):
        frame, key = original(request, session)
        if damage == "incomplete":
            return frame[:-7], key
        response = decode(frame)
        if damage == "metadata":
            return encode(replace(response, expires=response.expires - 1)), key
        changed = response.ciphertext[:-1] + bytes([response.ciphertext[-1] ^ 1])
        return encode(replace(response, ciphertext=changed)), key

    monkeypatch.setattr(fixture.authority, "fresh", tamper)
    with pytest.raises(TrustRefusal):
        fixture.present()
    assert fixture.slot() == old_slot


def test_corrupted_disk_content_and_stale_restore_fail_closed(fixture):
    fixture.present()
    backup = fixture.path.read_bytes()
    fixture.present()
    live = fixture.path.read_bytes()
    fixture.path.write_bytes(backup)
    with pytest.raises(TrustRefusal, match="continuity"):
        fixture.reopen_replica().present(fixture.authority, fixture.request(), fixture.runtime.session)
    fixture.path.write_bytes(live)
    with sqlite3.connect(fixture.path) as db:
        db.execute("UPDATE replica SET frame=?", (fixture.slot()[2][:-1],))
    with pytest.raises(TrustRefusal, match="continuity"):
        fixture.reopen_replica().present(fixture.authority, fixture.request(), fixture.runtime.session)
    assert len(fixture.runtime.kinds("fixture.device.release")) == 2


def test_transport_replay_of_installed_response_refuses(fixture, monkeypatch):
    request = fixture.request()
    delivery = fixture.authority.fresh(request, fixture.runtime.session)
    monkeypatch.setattr(fixture.authority, "fresh", lambda *_: delivery)
    assert fixture.replica.present(fixture.authority, request, fixture.runtime.session) == ("blue", "green")
    with pytest.raises(TrustRefusal, match="already installed"):
        fixture.replica.present(fixture.authority, request, fixture.runtime.session)
    assert len(fixture.runtime.kinds("fixture.device.release")) == 1


@pytest.mark.parametrize("variant", ["stale", "conflict"])
def test_authenticated_but_stale_or_conflicting_snapshot_refuses(fixture, monkeypatch, variant):
    fixture.present()
    fixture.present()
    current = fixture.slot()
    current_snapshot = decode(current[2]).snapshot
    original = fixture.authority.fresh

    def conflicting_release(request, session):
        frame, key = original(request, session)
        response = decode(frame)
        payload = b'{"count":1,"swatches":["green"]}'
        snapshot = replace(
            current_snapshot, revision=current_snapshot.revision - (variant == "stale"),
            digest=sha256(payload).digest(),
        )
        nonce = urandom(12)
        aad = _aad(snapshot, response.session_id, response.challenge, response.expires)
        ciphertext = nonce + AESGCM(key).encrypt(nonce, payload, aad)
        return encode(replace(response, snapshot=snapshot, ciphertext=ciphertext)), key

    monkeypatch.setattr(fixture.authority, "fresh", conflicting_release)
    with pytest.raises(TrustRefusal, match="stale or conflicting"):
        fixture.present()
    assert fixture.slot() == current


@pytest.mark.parametrize("deny", ["canonical_withdrawal", "retirement"])
def test_terminal_privacy_directive_survives_restart_and_backup_restore(fixture, deny):
    runtime = fixture.runtime
    fixture.present()
    before_deny = fixture.path.read_bytes()
    if deny == "canonical_withdrawal":
        assert runtime.canonical.withdraw(runtime.token, "OPERATIONAL", fixture.canonical_receipt)
    else:
        device = runtime.device.ref
        fixture.authority.retire(runtime.token, device, runtime.approval(OwnerAction.RETIRE, device))
    notice = fixture.notice()
    assert notice.terminal
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.PENDING
    with pytest.raises(TrustRefusal, match="cleanup evidence"):
        fixture.authority.verify_cleanup(runtime.token, fixture.scope)
    proof = fixture.replica.purge(notice)
    assert fixture.slot() == (notice.directive.revision, 1, b"")
    assert fixture.replica.purge(notice) == proof
    fixture.authority.acknowledge(fixture.scope, notice, proof)
    fixture.authority.acknowledge(fixture.scope, notice, proof)
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.ACKNOWLEDGED
    assert len(fixture.audit("acknowledged")) == 1
    fixture.reopen_authority().verify_cleanup(runtime.token, fixture.scope)
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.VERIFIED
    assert len(fixture.audit("verified")) == 1
    with pytest.raises(TrustRefusal, match="withdrawn"):
        fixture.present()
    fixture.path.write_bytes(before_deny)
    with pytest.raises(TrustRefusal, match="continuity"):
        fixture.reopen_replica().present(fixture.authority, fixture.request(), runtime.session)
    assert len(runtime.kinds("fixture.device.release")) == 1


def test_source_deletion_purges_then_releases_a_fresh_filtered_snapshot(fixture):
    fixture.present()
    context = fixture.scope.context
    fixture.authority.delete_fixture_context(fixture.runtime.token, context, context)
    fixture.authority.delete_fixture_context(fixture.runtime.token, context, context)
    assert len(fixture.audit("suppress")) == 1
    notice = fixture.notice()
    assert not notice.terminal
    proof = fixture.replica.purge(notice)
    fixture.authority.acknowledge(fixture.scope, notice, proof)
    fixture.authority.verify_cleanup(fixture.runtime.token, fixture.scope)
    assert fixture.present() == ()
    floor, terminal, fresh = fixture.slot()
    assert floor == notice.directive.revision and not terminal
    assert decode(fresh).snapshot.privacy_revision == floor
    assert fixture.replica.purge(notice) == proof
    assert fixture.slot()[2] == fresh


def test_older_authentic_deletion_notice_cannot_reopen_terminal_floor(fixture):
    fixture.present()
    context = fixture.scope.context
    fixture.authority.delete_fixture_context(fixture.runtime.token, context, context)
    deletion = fixture.notice()
    fixture.runtime.withdraw()
    withdrawal = fixture.notice()
    fixture.replica.purge(withdrawal)
    with pytest.raises(TrustRefusal, match="stale cleanup"):
        fixture.replica.purge(deletion)
    assert fixture.slot() == (withdrawal.directive.revision, 1, b"")


def test_deadline_rechecked_after_disk_commit(fixture):
    def expire(point):
        if point == "after_commit":
            fixture.runtime.clock.now += 5

    with pytest.raises(TrustRefusal, match="expired before presentation"):
        fixture.present(fault=expire)
    assert len(fixture.runtime.kinds("fixture.device.release")) == 1
    assert fixture.slot()[2]
    with pytest.raises(TrustRefusal, match="online authority"):
        fixture.replica.present(None, fixture.request(), fixture.runtime.session)


def test_cleanup_authentication_and_context_scope_are_enforced(fixture):
    fixture.present()
    fixture.runtime.withdraw()
    notice = fixture.notice()
    before = fixture.slot()
    with pytest.raises(TrustRefusal, match="signature"):
        fixture.replica.purge(replace(notice, terminal=not notice.terminal))
    with pytest.raises(TrustRefusal, match="scope"):
        fixture.replica.purge(replace(notice, directive=replace(notice.directive, cache_ref=ref(700))))
    with pytest.raises(TrustRefusal, match="signature"):
        fixture.authority.acknowledge(fixture.scope, notice, b"forged")
    foreign_scope = replace(fixture.scope, context=ref(701))
    with pytest.raises(TrustRefusal, match="scope"):
        fixture.replica.present(
            fixture.authority, fixture.request(scope=foreign_scope), fixture.runtime.session,
        )
    assert fixture.slot() == before
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.PENDING


def test_purge_interrupted_after_commit_recovers_before_acknowledgment(fixture):
    fixture.present()
    fixture.runtime.withdraw()
    notice = fixture.notice()

    def interrupt(point):
        if point == "after_commit":
            raise OSError("fixture interrupted purge")

    with pytest.raises(OSError, match="interrupted purge"):
        fixture.replica.purge(notice, fault=interrupt)
    assert fixture.witness.prepared is not None
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.PENDING
    proof = fixture.reopen_replica().purge(notice)
    fixture.authority.acknowledge(fixture.scope, notice, proof)
    assert fixture.witness.prepared is None
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.ACKNOWLEDGED


def test_lost_device_and_reenrollment_leave_old_scope_unknown_and_denied(fixture, tmp_path):
    fixture.present()
    runtime = fixture.runtime
    old = runtime.device.ref
    fixture.authority.retire(runtime.token, old, runtime.approval(OwnerAction.RETIRE, old))
    fixture.authority.mark_lost(runtime.token, fixture.scope)
    assert fixture.reopen_authority().disposition(fixture.scope).status is CleanupStatus.UNKNOWN
    assert fixture.audit("verified") == []
    replacement = replace(runtime.device, ref=replace(old, device_id=ref(801)), key_fingerprint=b"n" * 32)
    fixture.device_keys[replacement.ref] = Ed25519PrivateKey.generate()
    offer = replace(runtime.offer, candidate=replacement, challenge=ref(802))
    response = replace(runtime.response, candidate=replacement, challenge=offer.challenge)
    runtime.custody.pairings.add((offer, response))
    fixture.authority.open_pairing(runtime.token, offer, runtime.approval(OwnerAction.OPEN_PAIRING, offer))
    fixture.authority.complete_pairing(runtime.token, response, runtime.approval(OwnerAction.COMPLETE_PAIRING, response))
    scope = replace(fixture.scope, device=replacement.ref)
    session = replace(runtime.session, identity=replacement, session_id=ref(803))
    request = fixture.request(scope=scope, session=session)
    companion = CompanionReplica(
        tmp_path / "replacement.sqlite", scope, Witness(scope), fixture.signer.public_key(),
        fixture.device_keys[replacement.ref], runtime.clock,
    )
    companion.initialize()
    with pytest.raises(TrustRefusal, match="read grant"):
        companion.present(fixture.authority, request, session)
    recycled = replace(runtime.grant, scope=scope, evidence_revision=1)
    with pytest.raises(TrustRefusal, match="grant binding"):
        fixture.authority.grant(runtime.token, recycled, runtime.approval(OwnerAction.ISSUE_GRANT, recycled))
    assert fixture.authority.disposition(fixture.scope).status is CleanupStatus.UNKNOWN
