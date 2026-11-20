"""Opt-in encrypted companion fixture, with no live transport or production hooks."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from hashlib import sha256
from os import urandom
from threading import Lock

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from jarvos.domain.interoperability.contracts import (
    CleanupDirective, CleanupDisposition, CleanupStatus, ReadRequest, SnapshotOrder,
    SnapshotResponse, TrustRefusal, snapshot_order,
)
from jarvos.domain.interoperability.messages import _wire, decode, encode
from jarvos.governance.enforcement import require_rule
from jarvos.application.owner_privacy import lifecycle_state
from tests.helpers.device_enrollment import SyntheticEnrollment


def _json(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def _aad(snapshot, session, challenge, expires):
    return _json(["fixture-replica-v1", _wire(snapshot), session.hex, challenge.hex, expires])


@dataclass(frozen=True)
class Notice:
    directive: CleanupDirective
    terminal: bool
    signature: bytes

    def body(self):
        if type(self.directive) is not CleanupDirective or type(self.terminal) is not bool:
            raise TrustRefusal("invalid cleanup notice")
        return encode(self.directive) + bytes([self.terminal])


def _verify(key, proof, payload):
    try:
        key.verify(proof, payload)
    except (InvalidSignature, ValueError, TypeError):
        raise TrustRefusal("invalid cleanup signature") from None


class ReplicaAuthority(SyntheticEnrollment):
    """Canonical-side fixture. Private keys and the native token stay off the replica."""

    def __init__(self, canonical, model, owner_token, samples, signer, acknowledger, cleanup_evidence):
        super().__init__(canonical, model, owner_token, samples, None)
        self.signer = signer
        self.acknowledger = acknowledger
        self._cleanup_evidence = cleanup_evidence

    def initialize_privacy(self):
        with self._transaction() as (db, _):
            db.execute("CREATE TABLE fixture_suppressed_context (context TEXT PRIMARY KEY)")

    def _project(self, db, context, now):
        if db.execute("SELECT 1 FROM fixture_suppressed_context WHERE context=?", (context.hex,)).fetchone():
            return b'{"count":0,"swatches":[]}'
        return super()._project(db, context, now)

    def delete_fixture_context(self, token, context, confirmation):
        with self._transaction() as (db, state):
            actor = self._owner(db, token)
            self._operational()
            if context != confirmation or not any(grant.scope.context == context for grant in state.grants):
                raise PermissionError("exact fixture deletion required")
            if not db.execute("INSERT OR IGNORE INTO fixture_suppressed_context VALUES (?)",
                              (context.hex,)).rowcount:
                return
            revision = state.evidence_revision + 1
            records = tuple(CleanupDisposition(CleanupDirective(grant.scope.device, grant.scope.receipt, revision))
                            for grant in state.grants
                            if grant.scope.context == context and grant.scope.receipt not in state.withdrawn)
            self._save(db, replace(state, evidence_revision=revision, cleanup=(*state.cleanup, *records)))
            self._canonical._append(db, actor["principal"], "fixture.replica.suppress",
                                    self._reference(db, "fixture suppression", context))

    @staticmethod
    def _latest(state, scope):
        matches = [item for item in state.cleanup if (
            item.directive.device == scope.device and item.directive.cache_ref == scope.receipt
        )]
        return matches[-1] if matches else None

    def notice(self, request, session):
        with self._transaction() as (db, state):
            scope = request.scope
            device = self._model._device(state, scope.device)
            if (device != session.identity or request.session_id != session.session_id
                    or not session.validity.includes(state.observed_at)
                    or self._model._custody.verifies_session(session, request) is not True):
                raise TrustRefusal("cleanup channel unavailable")
            grant = next((item for item in state.grants if item.scope == scope), None)
            if grant is None:
                return None
            reference = self._receipt_reference(db, scope.receipt)
            revoked = db.execute("SELECT revoked FROM receipts WHERE id=?", (reference,)).fetchone()
            if scope.receipt not in state.withdrawn and (
                revoked is None or revoked["revoked"] or lifecycle_state(allow_pending=True) == "REVOKED"
            ):
                state = self._model._deny(state, (grant,))
                self._save(db, state)
                self._canonical._append_actor(db, "fixture-replica", "fixture.replica.deny",
                                              self._reference(db, "fixture deny", scope.receipt))
            record = self._latest(state, scope)
            if record is None:
                return None
            notice = Notice(record.directive, scope.receipt in state.withdrawn, b"")
            return replace(notice, signature=self.signer.sign(b"directive:" + notice.body()))

    def fresh(self, request, session):
        key = AESGCM.generate_key(bit_length=256)

        def seal(payload, snapshot, expires):
            nonce = urandom(12)
            aad = _aad(snapshot, request.session_id, request.challenge, expires)
            return nonce + AESGCM(key).encrypt(nonce, payload, aad)

        return encode(self.release(request, session, seal=seal)), key

    def disposition(self, scope):
        with self._transaction() as (_, state):
            return self._latest(state, scope)

    def _update_status(self, db, state, record, status):
        if record.status is status or record.status is CleanupStatus.VERIFIED:
            return
        updated = replace(state, cleanup=tuple(
            replace(item, status=status) if item == record else item for item in state.cleanup
        ))
        self._save(db, updated)
        self._canonical._append_actor(db, "fixture-replica", "fixture.replica." + status.value,
                                      self._reference(db, "fixture cleanup", record.directive))

    def acknowledge(self, scope, notice, proof):
        with self._transaction() as (db, state):
            record = self._latest(state, scope)
            if record is None or record.directive != notice.directive:
                raise TrustRefusal("stale cleanup acknowledgment")
            _verify(self.signer.public_key(), notice.signature, b"directive:" + notice.body())
            _verify(self.acknowledger(scope.device), proof, b"acknowledgment:" + notice.body())
            self._update_status(db, state, record, CleanupStatus.ACKNOWLEDGED)

    def mark_lost(self, token, scope):
        with self._transaction() as (db, state):
            actor = self._owner(db, token)
            require_rule("consent", "withdraw", lifecycle_state(allow_pending=True), actor["role"])
            record = self._latest(state, scope)
            if record is None or scope.device not in state.retired:
                raise TrustRefusal("device retirement required")
            if record.status is CleanupStatus.PENDING:
                self._update_status(db, state, record, CleanupStatus.UNKNOWN)

    def verify_cleanup(self, token, scope):
        # Capture only evidence for the exact registered logical slot in this fixture.
        with self._transaction() as (db, state):
            self._owner(db, token)
            record = self._latest(state, scope)
            if (record is None
                    or record.status not in (CleanupStatus.ACKNOWLEDGED, CleanupStatus.VERIFIED)
                    or not self._cleanup_evidence(scope, record.directive)):
                raise TrustRefusal("cleanup evidence unavailable")
            self._update_status(db, state, record, CleanupStatus.VERIFIED)


class Witness:
    """Independent in-memory continuity reference, retained across fixture reopen."""

    def __init__(self, scope):
        self.scope = scope
        self.lock = Lock()
        self.current = None
        self.prepared = None

    def verify(self, digest):
        if self.prepared is not None and self.prepared == digest:
            self.current, self.prepared = self.prepared, None
        if self.prepared is not None or self.current != digest:
            raise TrustRefusal("replica continuity unavailable")


@dataclass(frozen=True)
class _Slot:
    floor: int
    terminal: bool
    frame: bytes

    def digest(self):
        return sha256(_json([self.floor, self.terminal, self.frame.hex()])).digest()


class CompanionReplica:
    def __init__(self, path, scope, witness, authority_key, device_key, clock):
        if witness.scope != scope:
            raise TrustRefusal("replica witness scope mismatch")
        self.path = path.resolve()
        self.scope = scope
        self.witness = witness
        self._authority_key = authority_key
        self._device_key = device_key
        self._clock = clock

    def initialize(self):
        with self.witness.lock:
            if self.witness.current is not None or self.path.exists():
                raise TrustRefusal("replica already initialized")
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("CREATE TABLE replica (id INTEGER PRIMARY KEY CHECK(id=1), floor INTEGER, "
                           "terminal INTEGER, frame BLOB, scope BLOB)")
                db.execute("INSERT INTO replica VALUES (1, 0, 0, ?, ?)", (b"", _json(_wire(self.scope))))
            self.witness.current = _Slot(0, False, b"").digest()

    def _locked_slot(self, db):
        row = db.execute("SELECT floor, terminal, frame, scope FROM replica WHERE id=1").fetchone()
        if (row is None or row[3] != _json(_wire(self.scope)) or type(row[0]) is not int
                or row[0] < 0 or row[1] not in (0, 1) or type(row[2]) is not bytes):
            raise TrustRefusal("replica scope unavailable")
        slot = _Slot(row[0], bool(row[1]), row[2])
        self.witness.verify(slot.digest())
        return slot

    def _open(self):
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True)

    def _change(self, transform, fault=None):
        with self.witness.lock, closing(self._open()) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            old = self._locked_slot(db)
            new = transform(old)
            if new == old:
                return
            self.witness.prepared = new.digest()
            try:
                db.execute("UPDATE replica SET floor=?, terminal=?, frame=? WHERE id=1",
                           (new.floor, int(new.terminal), new.frame))
                if fault is not None:
                    fault("before_commit")
            except BaseException:
                db.rollback()
                self.witness.prepared = None
                raise
            # A failed or interrupted commit is ambiguous. Keep the preparation
            # and only promote if reopen can verify the precise successor.
            db.commit()
            if fault is not None:
                fault("after_commit")
            self.witness.verify(new.digest())

    def purge(self, notice, *, fault=None):
        directive = notice.directive
        if directive.device != self.scope.device or directive.cache_ref != self.scope.receipt:
            raise TrustRefusal("cleanup scope mismatch")
        _verify(self._authority_key, notice.signature, b"directive:" + notice.body())

        def purge_slot(slot):
            if directive.revision < slot.floor or (slot.terminal and not notice.terminal):
                raise TrustRefusal("stale cleanup directive")
            if directive.revision == slot.floor:
                if slot.terminal != notice.terminal:
                    raise TrustRefusal("conflicting cleanup directive")
                return slot
            return _Slot(directive.revision, notice.terminal, b"")

        self._change(purge_slot, fault)
        return self._device_key.sign(b"acknowledgment:" + notice.body())

    def proves_empty(self, directive):
        if directive.device != self.scope.device or directive.cache_ref != self.scope.receipt:
            return False
        with self.witness.lock, closing(self._open()) as db:
            slot = self._locked_slot(db)
            return slot.floor == directive.revision and not slot.frame

    def present(self, channel, request, session, *, fault=None):
        if type(request) is not ReadRequest or request.scope != self.scope:
            raise TrustRefusal("presentation scope mismatch")
        if channel is None:
            raise TrustRefusal("online authority required")
        with self.witness.lock, closing(self._open()) as db:
            self._locked_slot(db)
        notice = channel.notice(request, session)
        if notice is not None:
            proof = self.purge(notice)
            channel.acknowledge(self.scope, notice, proof)
            if notice.terminal:
                raise TrustRefusal("replica grant withdrawn")
        frame, key = channel.fresh(request, session)
        response = decode(frame)
        now = self._clock()
        if (type(response) is not SnapshotResponse or response.snapshot.scope != self.scope
                or response.session_id != request.session_id or response.challenge != request.challenge
                or not now < response.expires <= now + 5):
            raise TrustRefusal("snapshot binding or freshness unavailable")
        aad = _aad(response.snapshot, response.session_id, response.challenge, response.expires)
        try:
            if len(response.ciphertext) < 28:
                raise ValueError("incomplete AEAD frame")
            payload = AESGCM(key).decrypt(response.ciphertext[:12], response.ciphertext[12:], aad)
        except (InvalidTag, ValueError, TypeError):
            raise TrustRefusal("snapshot authentication unavailable") from None
        if sha256(payload).digest() != response.snapshot.digest:
            raise TrustRefusal("snapshot digest mismatch")
        view = self._view(payload)

        def install(slot):
            if slot.terminal or response.snapshot.privacy_revision < slot.floor:
                raise TrustRefusal("snapshot below privacy floor")
            if slot.frame:
                prior = decode(slot.frame)
                if (prior.session_id, prior.challenge) == (response.session_id, response.challenge):
                    raise TrustRefusal("snapshot response already installed")
                ordering = snapshot_order(prior.snapshot, response.snapshot)
                if ordering in (SnapshotOrder.STALE, SnapshotOrder.CONFLICT):
                    raise TrustRefusal("stale or conflicting snapshot")
                if ordering is SnapshotOrder.DUPLICATE:
                    return slot
            return replace(slot, frame=frame)

        self._change(install, fault)
        if not now <= self._clock() < response.expires:
            raise TrustRefusal("snapshot expired before presentation")
        return view

    @staticmethod
    def _view(payload):
        try:
            result = json.loads(payload)
        except (ValueError, UnicodeError):
            raise TrustRefusal("invalid projection") from None
        if (type(result) is not dict or result.keys() != {"count", "swatches"}
                or type(result["swatches"]) is not list or type(result["count"]) is not int
                or result["count"] != len(result["swatches"]) or result["count"] > 64
                or any(item not in ("blue", "green") for item in result["swatches"])
                or sorted(result["swatches"]) != result["swatches"] or _json(result) != payload):
            raise TrustRefusal("invalid projection")
        return tuple(result["swatches"])
