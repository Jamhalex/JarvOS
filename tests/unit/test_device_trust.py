import json
from collections import deque
from dataclasses import FrozenInstanceError, replace
from uuid import UUID

import pytest

from jarvos.domain.interoperability.contracts import (
    AuthorityIdentity, CleanupAcknowledgment, CleanupDirective, CleanupStatus, DeviceIdentity,
    DeviceRef, DeviceSession, PairingOffer, PairingResponse, PairingStatus, Projection,
    ReadGrant, ReadRequest, ReplicaScope, SnapshotIdentity, SnapshotOrder, SnapshotResponse,
    TrustRefusal, Validity, snapshot_order,
)
from jarvos.domain.interoperability.messages import MAX_FRAME, decode, encode
from jarvos.domain.interoperability.model import TrustModel
from jarvos.domain.interoperability.ports import OwnerAction, Transport


def ref(number):
    return UUID(int=number)


class Clock:
    now = 100

    def __call__(self):
        return self.now


class Owner:
    def __init__(self):
        self.approvals = {}

    def approves(self, proof, authority, action, target):
        return self.approvals.get(proof) == (authority, action, target)


class Custody:
    def __init__(self):
        self.pairings = set()
        self.live_requests = set()
        self.cleanup = set()

    def verifies_pairing(self, offer, response):
        return (offer, response) in self.pairings

    def verifies_session(self, session, request):
        return (session, request) in self.live_requests

    def verifies_cleanup(self, device, acknowledgment):
        return (device, acknowledgment) in self.cleanup


class InMemoryTransport(Transport):
    def __init__(self):
        self.frames = deque()

    def send(self, frame):
        self.frames.append(frame)

    def receive(self):
        return self.frames.popleft()


class Fixture:
    def __init__(self):
        self.clock = Clock()
        self.owner = Owner()
        self.custody = Custody()
        self.authority = AuthorityIdentity(ref(1), 1, b"a" * 32)
        self.projection = Projection(ref(2), 1, ref(3), ref(4))
        self.model = TrustModel(self.authority, self.projection, 1, self.clock, self.owner, self.custody)
        self.state = self.model.initial()
        self.device = DeviceIdentity(DeviceRef(self.authority, ref(5), 1), b"d" * 32, "fixture")
        self.scope = ReplicaScope(self.device.ref, ref(6), ref(7), self.projection)
        self.session = DeviceSession(self.device, ref(8), Validity(100, 150))
        self.request = ReadRequest(self.scope, self.session.session_id, ref(9))
        self.offer = PairingOffer(self.device, ref(10), b"t" * 32, Validity(100, 120))
        self.response = PairingResponse(self.device, self.offer.challenge, self.offer.transcript, b"fixture-proof")
        self.grant = ReadGrant(self.scope, Validity(100, 130), 125, 1, 0)
        self.custody.pairings.add((self.offer, self.response))
        self.custody.live_requests.add((self.session, self.request))

    def approval(self, action, target):
        proof = str(len(self.owner.approvals)).encode()
        self.owner.approvals[proof] = (self.authority, action, target)
        return proof

    def open(self, offer):
        self.state = self.model.open_pairing(self.state, offer, self.approval(OwnerAction.OPEN_PAIRING, offer))

    def complete(self, response):
        self.state = self.model.complete_pairing(
            self.state, response, self.approval(OwnerAction.COMPLETE_PAIRING, response),
        )

    def enroll(self):
        self.open(self.offer)
        self.complete(self.response)

    def issue(self, grant):
        self.state = self.model.issue_grant(self.state, grant, self.approval(OwnerAction.ISSUE_GRANT, grant))


@pytest.fixture
def fixture():
    return Fixture()


def test_pairing_only_enrolls_and_read_requires_separate_exact_approval(fixture):
    initial = fixture.state
    fixture.enroll()
    assert initial.devices == initial.attempts == ()
    assert fixture.state.devices == (fixture.device,)
    assert fixture.state.grants == ()
    with pytest.raises(TrustRefusal, match="exact live read grant"):
        fixture.model.check_read(fixture.state, fixture.request, fixture.session)
    fixture.issue(fixture.grant)
    state, grant = fixture.model.check_read(fixture.state, fixture.request, fixture.session)
    assert grant == fixture.grant
    assert fixture.state.used_challenges == frozenset()
    with pytest.raises(TrustRefusal, match="live request"):
        fixture.model.check_read(state, fixture.request, fixture.session)


@pytest.mark.parametrize("operation", ["open", "complete", "grant", "withdraw", "retire", "close"])
def test_device_evidence_cannot_approve_owner_transitions(fixture, operation):
    if operation != "open":
        fixture.enroll()
    device_proof = fixture.response.proof
    calls = {
        "open": (fixture.model.open_pairing, fixture.offer),
        "complete": (fixture.model.complete_pairing, fixture.response),
        "grant": (fixture.model.issue_grant, fixture.grant),
        "withdraw": (fixture.model.withdraw, fixture.scope.receipt),
        "retire": (fixture.model.retire, fixture.device.ref),
        "close": (fixture.model.close, None),
    }
    method, target = calls[operation]
    args = () if target is None else (target,)
    with pytest.raises(TrustRefusal, match="verified local owner"):
        method(fixture.state, *args, device_proof)


@pytest.mark.parametrize("change", ["proof", "transcript", "challenge", "candidate", "epoch"])
def test_pairing_refuses_substitution_even_with_fixture_owner_approval(fixture, change):
    fixture.open(fixture.offer)
    response = fixture.response
    changes = {
        "proof": {"proof": b"wrong"},
        "transcript": {"transcript": b"z" * 32},
        "challenge": {"challenge": ref(11)},
        "candidate": {"candidate": replace(fixture.device, key_fingerprint=b"z" * 32)},
        "epoch": {"candidate": replace(fixture.device, ref=replace(
            fixture.device.ref, authority=replace(fixture.authority, epoch=2),
        ))},
    }
    with pytest.raises(TrustRefusal):
        fixture.complete(replace(response, **changes[change]))
    assert fixture.state.devices == ()


def test_pairing_completion_replay_is_same_outcome_and_open_replay_refuses(fixture):
    fixture.enroll()
    enrolled = fixture.state
    fixture.complete(fixture.response)
    assert fixture.state == enrolled
    with pytest.raises(TrustRefusal, match="ambiguous"):
        fixture.open(fixture.offer)


@pytest.mark.parametrize("field", ["id", "key"])
def test_parallel_attempts_cannot_reserve_ambiguous_identities(fixture, field):
    fixture.open(fixture.offer)
    candidate = (replace(fixture.device, key_fingerprint=b"z" * 32) if field == "id"
                 else replace(fixture.device, ref=replace(fixture.device.ref, device_id=ref(12))))
    with pytest.raises(TrustRefusal, match="ambiguous"):
        fixture.open(replace(fixture.offer, candidate=candidate, challenge=ref(13)))


def test_cancel_expire_and_clock_rollback_remain_closed(fixture):
    fixture.open(fixture.offer)
    cancelled = fixture.model.cancel_pairing(
        fixture.state, fixture.offer.challenge, fixture.approval(OwnerAction.CANCEL_PAIRING, fixture.offer.challenge),
    )
    assert cancelled.attempts[0].status is PairingStatus.CANCELLED
    proof = fixture.approval(OwnerAction.COMPLETE_PAIRING, fixture.response)
    with pytest.raises(TrustRefusal):
        fixture.model.complete_pairing(cancelled, fixture.response, proof)
    fixture.clock.now = 120
    expired = fixture.model.observe(fixture.state)
    assert expired.attempts[0].status is PairingStatus.EXPIRED
    with pytest.raises(TrustRefusal):
        fixture.model.complete_pairing(expired, fixture.response, proof)
    fixture.clock.now = 119
    with pytest.raises(TrustRefusal, match="continuity"):
        fixture.model.complete_pairing(expired, fixture.response, proof)


def test_owner_approval_is_exact_and_operation_bound(fixture):
    approval = fixture.approval(OwnerAction.OPEN_PAIRING, fixture.offer)
    with pytest.raises(TrustRefusal, match="owner"):
        fixture.model.open_pairing(fixture.state, replace(fixture.offer, challenge=ref(11)), approval)
    fixture.open(fixture.offer)
    with pytest.raises(TrustRefusal, match="owner"):
        fixture.model.complete_pairing(fixture.state, fixture.response, approval)


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 100, True, 1 << 64])
def test_grant_time_requires_finite_bounded_integer_interval(value):
    with pytest.raises(TrustRefusal):
        Validity(100, value)


@pytest.mark.parametrize("expiry", ["grant", "retention", "session"])
def test_read_refuses_at_earliest_exact_deadline(fixture, expiry):
    fixture.enroll()
    grant, session = fixture.grant, fixture.session
    if expiry == "grant":
        grant = replace(grant, retain_until=150)
        deadline = grant.validity.expires
    elif expiry == "session":
        session = replace(session, validity=Validity(100, 110))
        deadline = session.validity.expires
        fixture.custody.live_requests.add((session, fixture.request))
    else:
        deadline = grant.retain_until
    fixture.issue(grant)
    fixture.clock.now = deadline - 1
    fixture.model.check_read(fixture.state, fixture.request, session)
    fixture.clock.now = deadline
    observed = fixture.model.observe(fixture.state)
    with pytest.raises(TrustRefusal):
        fixture.model.check_read(observed, fixture.request, session)
    fixture.clock.now = deadline - 1
    with pytest.raises(TrustRefusal, match="continuity"):
        fixture.model.check_read(observed, fixture.request, session)


@pytest.mark.parametrize("field", ["context", "receipt", "purpose", "version", "device", "session", "challenge"])
def test_read_evidence_is_exact_and_context_isolated(fixture, field):
    fixture.enroll()
    fixture.issue(fixture.grant)
    request = fixture.request
    projection = fixture.projection
    if field in {"purpose", "version"}:
        projection = replace(projection, **{field: ref(20) if field == "purpose" else 2})
        request = replace(request, scope=replace(request.scope, projection=projection))
    elif field == "device":
        request = replace(request, scope=replace(request.scope, device=replace(
            fixture.device.ref, authority=replace(fixture.authority, key_fingerprint=b"x" * 32),
        )))
    elif field == "session":
        request = replace(request, session_id=ref(20))
    elif field == "challenge":
        request = replace(request, challenge=ref(20))
    else:
        request = replace(request, scope=replace(request.scope, **{field: ref(20)}))
    if field != "challenge":
        fixture.custody.live_requests.add((fixture.session, request))
    with pytest.raises(TrustRefusal):
        fixture.model.check_read(fixture.state, request, fixture.session)


def test_grant_rejects_unapproved_context_and_version(fixture):
    fixture.enroll()
    fixture.issue(fixture.grant)
    with pytest.raises(TrustRefusal, match="different device context"):
        fixture.issue(replace(fixture.grant, scope=replace(fixture.scope, receipt=ref(20), context=ref(21))))
    with pytest.raises(TrustRefusal, match="binding"):
        fixture.issue(replace(fixture.grant, scope=replace(
            fixture.scope, receipt=ref(20), projection=replace(fixture.projection, version=2),
        )))


def test_updated_policy_cannot_reuse_old_grant(fixture):
    fixture.enroll()
    fixture.issue(fixture.grant)
    updated = TrustModel(
        fixture.authority, fixture.projection, 2, fixture.clock, fixture.owner, fixture.custody,
    )
    with pytest.raises(TrustRefusal, match="exact live read grant"):
        updated.check_read(fixture.state, fixture.request, fixture.session)


def test_projection_request_requires_live_custody_and_correct_message_role(fixture):
    fixture.enroll()
    fixture.issue(fixture.grant)
    with pytest.raises(TrustRefusal, match="invalid record type"):
        fixture.model.check_read(fixture.state, fixture.response, fixture.session)
    fixture.custody.live_requests.clear()
    with pytest.raises(TrustRefusal, match="live request"):
        fixture.model.check_read(fixture.state, fixture.request, fixture.session)


def test_retired_grants_and_identities_cannot_be_reused_by_replacement(fixture):
    fixture.enroll()
    fixture.issue(fixture.grant)
    receipt, old_ref = fixture.scope.receipt, fixture.device.ref
    retired = fixture.model.retire(fixture.state, old_ref, fixture.approval(OwnerAction.RETIRE, old_ref))
    assert retired.evidence_revision == 1 and old_ref in retired.retired and receipt in retired.withdrawn
    assert fixture.model.retire(retired, old_ref, fixture.approval(OwnerAction.RETIRE, old_ref)) == retired
    fixture.state = retired
    with pytest.raises(TrustRefusal, match="ambiguous"):
        fixture.open(replace(fixture.offer, challenge=ref(20)))
    replacement = DeviceIdentity(replace(old_ref, device_id=ref(21)), b"r" * 32, "fixture")
    offer = replace(fixture.offer, candidate=replacement, challenge=ref(22))
    response = replace(fixture.response, candidate=replacement, challenge=offer.challenge)
    fixture.custody.pairings.add((offer, response))
    fixture.open(offer)
    fixture.complete(response)
    request = replace(fixture.request, scope=replace(fixture.scope, device=replacement.ref))
    session = replace(fixture.session, identity=replacement)
    fixture.custody.live_requests.add((session, request))
    with pytest.raises(TrustRefusal, match="exact live read grant"):
        fixture.model.check_read(fixture.state, request, session)
    with pytest.raises(TrustRefusal, match="binding"):
        fixture.issue(replace(fixture.grant, scope=request.scope, evidence_revision=1))
    assert fixture.state.retired == retired.retired


def test_unknown_withdrawal_is_monotonic_and_cannot_be_regranted(fixture):
    fixture.enroll()
    receipt = fixture.scope.receipt
    proof = fixture.approval(OwnerAction.WITHDRAW, receipt)
    fixture.state = fixture.model.withdraw(fixture.state, receipt, proof)
    assert fixture.state.evidence_revision == 1
    assert fixture.model.withdraw(fixture.state, receipt, proof) == fixture.state
    with pytest.raises(TrustRefusal, match="binding"):
        fixture.issue(replace(fixture.grant, evidence_revision=1))


def test_cleanup_acknowledgment_changes_disposition_only_and_is_idempotent(fixture):
    fixture.enroll()
    fixture.issue(fixture.grant)
    old_ref = fixture.device.ref
    retired = fixture.model.retire(fixture.state, old_ref, fixture.approval(OwnerAction.RETIRE, old_ref))
    record, = retired.cleanup
    ack = CleanupAcknowledgment(record.directive, b"fixture-cleanup")
    with pytest.raises(TrustRefusal, match="invalid cleanup proof"):
        fixture.model.acknowledge(retired, ack)
    stale = replace(ack, directive=replace(ack.directive, revision=2))
    fixture.custody.cleanup.update({(fixture.device, ack), (fixture.device, stale)})
    with pytest.raises(TrustRefusal, match="stale cleanup"):
        fixture.model.acknowledge(retired, stale)
    current = fixture.model.acknowledge(retired, ack)
    assert current == replace(retired, cleanup=(replace(record, status=CleanupStatus.ACKNOWLEDGED),))
    assert fixture.model.acknowledge(current, ack) == current
    with pytest.raises(TrustRefusal):
        fixture.model.check_read(current, fixture.request, fixture.session)


def test_withdrawal_and_system_closure_refuse_previously_live_request(fixture):
    fixture.enroll()
    fixture.issue(fixture.grant)
    fixture.model.check_read(fixture.state, fixture.request, fixture.session)
    withdrawn = fixture.model.withdraw(
        fixture.state, fixture.scope.receipt, fixture.approval(OwnerAction.WITHDRAW, fixture.scope.receipt),
    )
    with pytest.raises(TrustRefusal, match="exact live read grant"):
        fixture.model.check_read(withdrawn, fixture.request, fixture.session)
    closed = fixture.model.close(fixture.state, fixture.approval(OwnerAction.CLOSE, fixture.authority))
    assert closed.closed and closed.evidence_revision == 1
    with pytest.raises(TrustRefusal, match="closed"):
        fixture.model.check_read(closed, fixture.request, fixture.session)


def test_snapshot_order_is_scoped_and_requires_monotonic_frontiers(fixture):
    current = SnapshotIdentity(fixture.scope, 2, 2, 2, b"s" * 32)
    cases = [
        (current, SnapshotOrder.DUPLICATE),
        (replace(current, revision=1), SnapshotOrder.STALE),
        (replace(current, digest=b"x" * 32), SnapshotOrder.CONFLICT),
        (replace(current, revision=3, privacy_revision=1), SnapshotOrder.STALE),
        (replace(current, revision=3, source_revision=1), SnapshotOrder.STALE),
        (replace(current, revision=3, source_revision=3), SnapshotOrder.NEWER),
    ]
    for incoming, expected in cases:
        assert snapshot_order(current, incoming) is expected
    for scope in (replace(fixture.scope, context=ref(90)), replace(
        fixture.scope, device=replace(fixture.device.ref, authority=replace(fixture.authority, epoch=2)),
    )):
        with pytest.raises(TrustRefusal, match="scope"):
            snapshot_order(current, replace(current, scope=scope))
    with pytest.raises(FrozenInstanceError):
        current.revision = 1


def test_codec_is_deterministic_over_inert_transport(fixture):
    transport = InMemoryTransport()
    directive = CleanupDirective(fixture.device.ref, fixture.scope.receipt, 1)
    snapshot = SnapshotIdentity(fixture.scope, 1, 1, 1, b"s" * 32)
    messages = (
        fixture.offer, fixture.response, fixture.request,
        SnapshotResponse(snapshot, fixture.session.session_id, fixture.request.challenge, 110, b"ciphertext"),
        directive, CleanupAcknowledgment(directive, b"cleanup-proof"),
    )
    for message in messages:
        frame = encode(message)
        transport.send(frame)
        assert decode(transport.receive()) == message
        assert encode(decode(frame)) == frame


@pytest.mark.parametrize("frame", [
    b'{"version":2,"type":"read-request","body":{}}',
    b'{"version":true,"type":"read-request","body":{}}',
    b'{"version":1,"type":"execute","body":{"command":"fixture"}}',
    b'{"version":1,"type":"read-request","type":"execute","body":{}}',
    b'{"version":1,"type":"read-request","body":{"scope":{},"scope":{}}}',
    b'{"version":1,"type":"read-request","body":{},"owner":true}',
    b" " * (MAX_FRAME + 1),
])
def test_unknown_ambiguous_or_command_like_messages_refuse(frame):
    with pytest.raises(TrustRefusal):
        decode(frame)


def test_nested_wire_fields_are_exact_and_cannot_add_an_owner_role(fixture):
    envelope = json.loads(encode(fixture.offer))
    envelope["body"]["candidate"]["role"] = "owner"
    with pytest.raises(TrustRefusal, match="unknown or missing"):
        decode(json.dumps(envelope).encode())
    with pytest.raises(TrustRefusal, match="unsupported message"):
        encode(fixture.grant)
