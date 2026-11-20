"""Disposable Pass 8C adapter over the existing canonical transaction boundary."""

import hmac
import json
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
from uuid import UUID

from jarvos.application.owner_privacy import lifecycle_state
from jarvos.domain.interoperability.contracts import (
    AuthorityIdentity, CleanupDirective, CleanupDisposition, CleanupStatus, DeviceIdentity, DeviceRef,
    PairingAttempt, PairingOffer, PairingStatus, ReadGrant, ReadRequest, SnapshotIdentity,
    SnapshotResponse, TrustRefusal,
)
from jarvos.domain.interoperability.messages import _unwire, _wire, decode, encode
from jarvos.domain.interoperability.model import TrustState
from jarvos.governance.enforcement import OPERATIONAL, require_rule
from jarvos.governance.kernel.state import STATE
from jarvos.infrastructure.storage import lifecycle
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore, _binding


_PURPOSE = "synthetic.companion.swatches"
_SCOPES = ["fixture.swatches.read"]
_SCHEMA = (
    "CREATE TABLE fixture_device_state (id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL)",
    "CREATE TABLE fixture_device_receipts (receipt TEXT PRIMARY KEY, canonical TEXT UNIQUE NOT NULL)",
    "CREATE TABLE fixture_device_releases (revision INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL, "
    "audit_id TEXT UNIQUE NOT NULL REFERENCES journal(id))",
)
_MAX_SOURCE_ROWS = 64


class Swatch(Enum):
    BLUE = "blue"
    GREEN = "green"


@dataclass(frozen=True)
class Sample:
    context: UUID
    value: Swatch
    retain_until: int
    visible: bool = True
    suppressed: bool = False


def _state_text(state):
    return json.dumps({
        "authority": _wire(state.authority),
        "observed_at": state.observed_at,
        "revision": state.evidence_revision,
        "closed": state.closed,
        "attempts": [(_wire(item.offer), item.status.value) for item in state.attempts],
        "devices": [_wire(item) for item in state.devices],
        "grants": [_wire(item) for item in state.grants],
        "retired": [_wire(ref) for ref in sorted(state.retired, key=lambda ref: ref.device_id)],
        "withdrawn": sorted(value.hex for value in state.withdrawn),
        "requests": sorted((session.hex, challenge.hex) for session, challenge in state.used_challenges),
        "cleanup": [(_wire(item.directive), item.status.value) for item in state.cleanup],
    }, separators=(",", ":"), sort_keys=True)


def _decode_state(text):
    data = json.loads(text)
    return TrustState(
        authority=_unwire(data["authority"], AuthorityIdentity),
        observed_at=data["observed_at"],
        evidence_revision=data["revision"],
        closed=data["closed"],
        attempts=tuple(PairingAttempt(_unwire(offer, PairingOffer), PairingStatus(status))
                       for offer, status in data["attempts"]),
        devices=tuple(_unwire(item, DeviceIdentity) for item in data["devices"]),
        grants=tuple(_unwire(item, ReadGrant) for item in data["grants"]),
        retired=frozenset(_unwire(ref, DeviceRef) for ref in data["retired"]),
        withdrawn=frozenset(UUID(hex=value) for value in data["withdrawn"]),
        used_challenges=frozenset((UUID(hex=session), UUID(hex=challenge))
                                  for session, challenge in data["requests"]),
        cleanup=tuple(CleanupDisposition(_unwire(directive, CleanupDirective), CleanupStatus(status))
                      for directive, status in data["cleanup"]),
    )


def _scoped_resource(scope):
    return json.dumps(_wire(scope), separators=(",", ":"), sort_keys=True)


class SyntheticEnrollment:
    """Test-only composition. Device proof never supplies a native owner session."""

    def __init__(self, canonical, model, release_owner_token, samples, seal):
        if type(canonical) is not LocalEnforcementStore or not canonical.enrolled_only:
            raise ValueError("fixture requires enrolled-only canonical store")
        self._canonical = canonical
        self._model = model
        self._release_owner_token = release_owner_token
        self._samples = samples
        self._seal = seal

    def _guard_installation(self):
        if self._canonical.directory.resolve() != lifecycle.enforcement_directory().resolve():
            raise PermissionError("fixture installation mismatch")

    def initialize(self):
        self._guard_installation()
        with lifecycle.writer_lock(), self._canonical.transaction() as db:
            for statement in _SCHEMA:
                db.execute(statement)
            db.execute("INSERT INTO fixture_device_state VALUES (1, ?)", (_state_text(self._model.initial()),))

    @staticmethod
    def _save(db, state):
        db.execute("UPDATE fixture_device_state SET state=? WHERE id=1", (_state_text(state),))

    @contextmanager
    def _transaction(self):
        self._guard_installation()
        refusal = None
        with lifecycle.writer_lock(), self._canonical.transaction(foreign_keys=True) as db:
            row = db.execute("SELECT state FROM fixture_device_state WHERE id=1").fetchone()
            if row is None:
                raise PermissionError("fixture state unavailable")
            state = self._model.observe(_decode_state(row["state"]))
            self._save(db, state)
            db.execute("SAVEPOINT fixture_operation")
            try:
                yield db, state
            except (PermissionError, TrustRefusal) as exc:
                db.execute("ROLLBACK TO fixture_operation")
                self._save(db, self._model.observe(state))
                refusal = exc
            db.execute("RELEASE fixture_operation")
        if refusal is not None:
            raise refusal

    def _owner(self, db, token):
        actor = self._canonical._session(db, token)
        if actor["role"] != "owner" or actor["channel"] != "native":
            raise PermissionError("ACTOR_UNVERIFIED")
        return actor

    @staticmethod
    def _operational():
        state = lifecycle_state()
        if state != OPERATIONAL or lifecycle._CANONICAL_INTENT in lifecycle.load_snapshot():
            raise PermissionError("STATE_FORBIDS_OPERATION")
        return state

    def _reference(self, db, namespace, value):
        raw = json.dumps([namespace, _wire(value)], separators=(",", ":"), sort_keys=True)
        return hmac.new(self._canonical._key(db), raw.encode(), sha256).hexdigest()

    def open_pairing(self, token, offer, approval):
        with self._transaction() as (db, state):
            actor = self._owner(db, token)
            self._operational()
            self._save(db, self._model.open_pairing(state, offer, approval))
            self._canonical._append(db, actor["principal"], "fixture.device.pairing_open",
                                    self._reference(db, "pairing", offer.challenge))

    def complete_pairing(self, token, response, approval):
        with self._transaction() as (db, state):
            actor = self._owner(db, token)
            self._operational()
            updated = self._model.complete_pairing(state, response, approval)
            self._save(db, updated)
            if updated.devices != state.devices:
                self._canonical._append(db, actor["principal"], "fixture.device.enroll",
                                        self._reference(db, "pairing", response.challenge))
            return response.candidate

    def grant(self, token, grant, approval):
        with self._transaction() as (db, state):
            self._owner(db, token)
            lifecycle_phase = self._operational()
            if token != self._release_owner_token:
                raise PermissionError("fixture grant requires pinned owner session")
            updated = self._model.issue_grant(state, grant, approval)
            reference = self._canonical._grant(
                db, token, lifecycle_phase, operation="data", phase="read",
                resource=_scoped_resource(grant.scope), purpose=_PURPOSE, scopes=_SCOPES,
                expires=grant.validity.expires, session_bound=True,
            )
            db.execute("INSERT INTO fixture_device_receipts VALUES (?, ?)", (grant.scope.receipt.hex, reference))
            self._save(db, updated)
            return reference

    def _consent(self, db, scope):
        actor = self._owner(db, self._release_owner_token)
        require_rule("data", "read", self._operational(), actor["role"])
        if STATE.sanctuary_enabled is not False:
            raise PermissionError("projection withheld by Sanctuary")
        canonical = self._receipt_reference(db, scope.receipt)
        binding = _binding(self._canonical._key(db), "data", "read", _scoped_resource(scope), _PURPOSE, _SCOPES)
        self._canonical._receipt(db, actor, canonical, binding)
        return actor

    @staticmethod
    def _receipt_reference(db, receipt):
        row = db.execute("SELECT canonical FROM fixture_device_receipts WHERE receipt=?", (receipt.hex,)).fetchone()
        return row["canonical"] if row else None

    def _persist_denial(self, db, state, updated, actor, kind, target):
        if updated.evidence_revision == state.evidence_revision:
            return
        for receipt in sorted(updated.withdrawn - state.withdrawn):
            reference = self._receipt_reference(db, receipt)
            changed = db.execute(
                "UPDATE receipts SET revoked=1 WHERE id=? AND issuer=? AND revoked=0",
                (reference, actor["principal"]),
            )
            if changed.rowcount:
                self._canonical._append(db, actor["principal"], "consent.withdraw", reference)
        self._save(db, updated)
        self._canonical._append(db, actor["principal"], kind, self._reference(db, kind, target))

    def withdraw(self, token, receipt, approval):
        with self._transaction() as (db, state):
            actor = self._owner(db, token)
            require_rule("consent", "withdraw", lifecycle_state(allow_pending=True), actor["role"])
            updated = self._model.withdraw(state, receipt, approval)
            self._persist_denial(db, state, updated, actor, "fixture.device.withdraw", receipt)

    def retire(self, token, ref, approval):
        with self._transaction() as (db, state):
            actor = self._owner(db, token)
            require_rule("consent", "withdraw", lifecycle_state(allow_pending=True), actor["role"])
            updated = self._model.retire(state, ref, approval)
            self._persist_denial(db, state, updated, actor, "fixture.device.retire", ref)

    def _payload(self, context, now):
        samples = self._samples()
        if (type(samples) is not tuple or len(samples) > _MAX_SOURCE_ROWS
                or any(type(item) is not Sample or type(item.value) is not Swatch
                       or type(item.context) is not UUID or type(item.retain_until) is not int
                       or type(item.visible) is not bool or type(item.suppressed) is not bool
                       for item in samples)):
            raise PermissionError("fixture source unavailable")
        values = sorted(item.value.value for item in samples if (
            item.context == context and item.visible is True and item.suppressed is False and now < item.retain_until
        ))
        return json.dumps({"count": len(values), "swatches": values}, separators=(",", ":")).encode()

    def _project(self, db, context, now):
        return self._payload(context, now)

    def release(self, request, session, *, seal=None):
        with self._transaction() as (db, state):
            observed, grant = self._model.check_read(state, request, session)
            self._consent(db, request.scope)
            # Recheck after obtaining the source. Any loss of time or eligibility
            # before the release audit leaves no committed bookkeeping or response.
            payload = self._project(db, request.scope.context, observed.observed_at)
            reference = self._reference(db, "release", request)
            revision = db.execute("SELECT COALESCE(MAX(revision), 0) + 1 FROM fixture_device_releases").fetchone()[0]
            snapshot = SnapshotIdentity(
                request.scope, revision, lifecycle.read_revision(), observed.evidence_revision, sha256(payload).digest(),
            )
            expires = min(grant.validity.expires, grant.retain_until, session.validity.expires, observed.observed_at + 5)
            sealed = self._seal(payload) if seal is None else seal(payload, snapshot, expires)
            response = SnapshotResponse(
                snapshot, request.session_id, request.challenge, expires, sealed,
            )
            updated, _ = self._model.check_read(state, request, session)
            actor = self._consent(db, request.scope)
            if updated.observed_at != observed.observed_at:
                raise PermissionError("fixture freshness changed during projection")
            audit = self._canonical._append(db, actor["principal"], "fixture.device.release", reference)
            db.execute("INSERT INTO fixture_device_releases VALUES (?, ?, ?)", (revision, reference, audit))
            self._save(db, updated)
        return response

    def exchange(self, transport, session):
        request = decode(transport.receive())
        if type(request) is not ReadRequest:
            raise TrustRefusal("unsupported fixture exchange")
        response = self.release(request, session)
        transport.send(encode(response))
