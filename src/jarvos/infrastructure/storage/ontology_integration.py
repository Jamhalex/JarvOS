"""Unwired canonical ontology integration for isolated synthetic composition."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import sqlite3
from threading import local
from typing import Callable, ContextManager, FrozenSet, Optional, Tuple
from uuid import uuid4

from jarvos.application.ontology.ports import Access, Grant, Operation, Resource
from jarvos.application.ontology.witness import Commitment, Preparation, RollbackWitness, WitnessState
from jarvos.domain.ontology import VersionRef
from jarvos.governance.enforcement import OPERATIONAL
from jarvos.governance.kernel.state_machine import _is_state_valid

from . import lifecycle
from .enforcement import LocalEnforcementStore, _binding, _digest
from .ontology_codec import encode
from .ontology_schema import PRIVACY_SCHEMA
from .ontology_sqlite import OntologyStorageError, SQLiteOntology, _generation, _load_session

_READ = Operation.READ
_SUPPRESS = Operation.SUPPRESS
_OPERATIONS = frozenset({Operation.READ, Operation.RECORD, Operation.CHANGE, Operation.CORRECT,
                         Operation.RETRACT, Operation.SUPPRESS})
_SOURCE = "synthetic.ontology.source"


@dataclass(frozen=True)
class Basis:
    reference: str
    receipt: str
    resource: str
    scopes: Tuple[str, ...]


@dataclass(frozen=True)
class Scope:
    resources: FrozenSet[Resource]
    scopes: Tuple[str, ...]
    bases: Tuple[Basis, ...]
    eligible_suppression: FrozenSet[VersionRef] = frozenset()


@dataclass(frozen=True)
class Evidence:
    scope: Scope
    receipt: str
    confirmation: Optional[str] = None


@dataclass
class _Work:
    db: sqlite3.Connection
    check_commit: Optional[Callable[[], None]] = None
    check_release: Optional[Callable[[], None]] = None
    record_withheld: Optional[Callable[[], None]] = None
    rotation_only: bool = False


def _sql_value(value):
    if isinstance(value, bytes):
        return {"hex": value.hex()}
    raise TypeError("Unrecognized SQLite value")


def _json(value):
    return json.dumps(value, default=_sql_value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _request_resource(access, scope):
    return encode((
        access, tuple(sorted(scope.resources, key=encode)),
        tuple(sorted(scope.scopes)),
        tuple(sorted((basis.reference, basis.receipt, basis.resource, tuple(sorted(basis.scopes)))
                     for basis in scope.bases)),
        tuple(sorted(scope.eligible_suppression)),
    )).decode("ascii")


def _operation(access):
    return "synthetic.ontology." + access.operation.value


def _phase(access):
    if access.operation is _READ:
        return "read"
    return "privacy" if access.operation is _SUPPRESS else "execute"


class SyntheticCanonicalOntology:
    """Owns the lifecycle -> canonical SQLite -> external witness lock order.

    Only trusted synthetic composition supplies proofs and eligibility. This class
    neither registers operations in the production matrix nor selects a runtime path.
    """

    def __init__(self, canonical: LocalEnforcementStore, ontology: SQLiteOntology, witness: RollbackWitness,
                 *, resolve: Callable[[str, Access], Evidence], policy_revision: Callable[[], int],
                 lifecycle_lock: Callable[[], ContextManager[None]], lifecycle_snapshot: Callable[[], dict]):
        if not canonical.enrolled_only:
            raise ValueError("Enrolled owner authority is required")
        self.canonical = canonical
        self.ontology = ontology
        self.witness = witness
        self.resolve = resolve
        self.policy_revision = policy_revision
        self.lifecycle_lock = lifecycle_lock
        self.lifecycle_snapshot = lifecycle_snapshot
        self._local = local()

    @property
    def _work(self):
        work = getattr(self._local, "work", None)
        if work is None:
            raise OntologyStorageError()
        return work

    @contextmanager
    def _database(self, *, initialize=False):
        if getattr(self._local, "work", None) is not None:
            raise OntologyStorageError()
        try:
            with self.canonical.transaction(foreign_keys=True) as db, self.ontology._join(db, initialize=initialize):
                self._local.work = _Work(db)
                try:
                    yield self._local.work
                finally:
                    self._local.work = None
                    self._local.actor = None
        except (sqlite3.Error, TypeError, ValueError, KeyError, RuntimeError):
            raise OntologyStorageError() from None

    def _root(self, db=None):
        if db is None:
            db = self._work.db
        snapshot = self.lifecycle_snapshot()
        # Include the authoritative snapshot, even when it would forbid ontology access.
        lifecycle.snapshot_revision(snapshot)
        digest = sha256(_json(("canonical-ontology-v1", snapshot, self._policy())).encode("ascii"))
        definitions = db.execute(
            "SELECT type, name, sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' "
            "AND name != 'ontology_generation' ORDER BY type, name"
        ).fetchall()
        for kind, name, definition in definitions:
            digest.update(_json((kind, name, definition)).encode("ascii"))
            if kind == "table":
                quoted = '"' + name.replace('"', '""') + '"'
                rows = sorted(_json(tuple(row)) for row in db.execute(f"SELECT * FROM {quoted}"))
                for row in rows:
                    digest.update(row.encode("ascii"))
        return digest.hexdigest()

    def _policy(self):
        value = self.policy_revision()
        if type(value) is not int or value < 0:
            raise OntologyStorageError()
        return value

    def initialize_synthetic(self, context, entities):
        """Explicit genesis for a fresh synthetic dataset and an unused witness."""
        with self.lifecycle_lock():
            with self._database(initialize=True) as work:
                db = work.db
                db.execute("CREATE TABLE ontology_generation (id INTEGER PRIMARY KEY CHECK(id=1), "
                           "generation INTEGER NOT NULL, root TEXT NOT NULL)")
                db.execute("CREATE TABLE ontology_confirmations (verifier TEXT PRIMARY KEY REFERENCES "
                           "challenges(verifier), policy INTEGER NOT NULL, revision INTEGER NOT NULL, "
                           "frontier INTEGER NOT NULL)")
                db.execute("CREATE TABLE ontology_canonical_audit (audit_id TEXT PRIMARY KEY REFERENCES "
                           "journal(id), payload BLOB NOT NULL)")
                for statement in PRIVACY_SCHEMA:
                    db.execute(statement)
                self.canonical._key(db)
                self.ontology.initialize_synthetic(context, entities)
                initial = Commitment(self.ontology._session.dataset, 0, self._root())
                db.execute("INSERT INTO ontology_generation VALUES (1, 0, ?)", (initial.root,))
            self.witness.initialize(initial)
            if self.witness.inspect() != WitnessState(initial):
                raise OntologyStorageError()

    def _verify(self):
        current = self._commitment(self._work.db, self.ontology._session.dataset)
        self._match_witness(current)
        return current

    def _commitment(self, db, dataset):
        row = db.execute("SELECT generation, root FROM ontology_generation WHERE id=1").fetchone()
        if row is None or row["root"] != self._root(db):
            raise OntologyStorageError()
        return Commitment(dataset, row["generation"], row["root"])

    def _match_witness(self, current, *, finalize=True):
        state = self.witness.inspect()
        if state.prepared is not None:
            prepared = state.prepared
            if (prepared.previous != state.committed or prepared.candidate != current
                    or prepared.previous.dataset != current.dataset
                    or prepared.previous.generation + 1 != current.generation):
                raise OntologyStorageError()
            if finalize:
                self._finalize(prepared)
        elif state.committed != current:
            raise OntologyStorageError()

    def _finalize(self, prepared):
        self.witness.finalize(prepared)
        if self.witness.inspect() != WitnessState(prepared.candidate):
            raise OntologyStorageError()

    @contextmanager
    def transaction(self):
        with self.lifecycle_lock(), self._coordinated():
            yield

    @contextmanager
    def _coordinated(self):
        pending = None
        with self._database() as work:
            current = self._verify()
            yield
            if work.check_commit:
                work.check_commit()
            root = self._root()
            if root != current.root:
                candidate = Commitment(current.dataset, current.generation + 1, root)
                pending = Preparation(current, candidate, work.rotation_only)
                self.witness.prepare(pending)
                if self.witness.inspect() != WitnessState(current, pending):
                    raise OntologyStorageError()
                if work.check_commit:
                    work.check_commit()
                work.db.execute("UPDATE ontology_generation SET generation=?, root=? WHERE id=1",
                                (candidate.generation, candidate.root))
        if pending is not None:
            self._finalize(pending)
        if pending is not None or work.check_release is not None:
            try:
                with self._database():
                    if self._verify() != (pending.candidate if pending is not None else current):
                        raise OntologyStorageError()
                    if work.check_release is not None:
                        work.check_release()
            except OSError:
                if work.record_withheld is not None:
                    try:
                        with self._coordinated():
                            work.record_withheld()
                    except OSError:
                        # The authorized intent remains truthful if withholding cannot be journaled.
                        pass
                raise

    def recover_synthetic(self):
        """Finalize only an exact durable candidate. A stranded preparation stays closed."""
        with self.transaction():
            pass

    def _custody_owner(self, db, token, declared, confirmed):
        if declared is not True or confirmed is not True:
            raise PermissionError("Explicit synthetic custody approval required")
        snapshot = self.lifecycle_snapshot()
        lifecycle.snapshot_revision(snapshot)
        actor = self.canonical._session(db, token)
        if (snapshot.get("current_state") != OPERATIONAL or not _is_state_valid(snapshot)[0]
                or actor["role"] != "owner" or actor["channel"] != "native"):
            raise PermissionError("Synthetic custody operation restricted")
        return actor

    def rotate_synthetic(self, token, expected_generation, *, declared, confirmed):
        with self.transaction():
            db = self._work.db
            actor = self._custody_owner(db, token, declared, confirmed)
            if type(expected_generation) is not int or _generation(db) != expected_generation:
                raise OntologyStorageError()
            generation = self.ontology._rotate()
            # The parent remains safe to select only for a key-only operation.
            self._work.rotation_only = True
            self._work.check_commit = lambda: self._custody_owner(db, token, declared, confirmed)
            self.canonical._append(db, actor["principal"], "ontology.key.rotated", str(generation))
            return generation

    def recover_key_synthetic(self, token, dataset, generation, capsule, recovery_key, *, declared, confirmed):
        custody = self.ontology._custody
        if custody is None:
            raise OntologyStorageError()
        with self.lifecycle_lock(), self.canonical.transaction(foreign_keys=True) as db:
            self._custody_owner(db, token, declared, confirmed)
            if _generation(db) != generation:
                raise OntologyStorageError()

            def verify(material):
                session = _load_session(db, material, "active")
                if session.dataset != dataset:
                    raise OntologyStorageError()
                self._match_witness(self._commitment(db, dataset), finalize=False)

            custody.recover(dataset, generation, capsule, recovery_key, verify)

    def reconcile_rotation_synthetic(self, token, expected, *, declared, confirmed):
        """Resolve only an authenticated key-only preparation over an exact parent."""
        with self.lifecycle_lock():
            with self._database() as work:
                self._custody_owner(work.db, token, declared, confirmed)
                current = self._commitment(work.db, self.ontology._session.dataset)
                state = self.witness.inspect()
                if (state.prepared != expected or not expected.rotation_only or state.committed != expected.previous
                        or expected.candidate.dataset != expected.previous.dataset
                        or expected.candidate.generation != expected.previous.generation + 1):
                    raise OntologyStorageError()
                aborted = Commitment(expected.previous.dataset, expected.candidate.generation, expected.previous.root)
                if current == expected.candidate:
                    self._finalize(expected)
                    return
                if current not in (expected.previous, aborted):
                    raise OntologyStorageError()
                work.db.execute("UPDATE ontology_generation SET generation=?, root=? WHERE id=1",
                                (aborted.generation, aborted.root))
            self.witness.abort_rotation(expected)
            if self.witness.inspect() != WitnessState(aborted):
                raise OntologyStorageError()

    def _actor(self, token, access, scope):
        if access.operation not in _OPERATIONS or not isinstance(access.operation, Operation):
            raise PermissionError("Unregistered synthetic operation")
        if (not scope.scopes or not set(access.resources) <= scope.resources
                or len({basis.reference for basis in scope.bases}) != len(scope.bases)
                or any(ref.partition != access.partition for ref in scope.resources)
                or (access.operation is _SUPPRESS and
                    (len(access.resources) != 1 or not set(access.resources) <= scope.eligible_suppression))):
            raise PermissionError("Invalid synthetic scope")
        snapshot = self.lifecycle_snapshot()
        revision = lifecycle.snapshot_revision(snapshot)
        if snapshot.get("current_state") != OPERATIONAL or not _is_state_valid(snapshot)[0]:
            raise PermissionError("Lifecycle forbids ontology operations")
        if not math.isfinite(self.canonical.clock()):
            raise PermissionError("Uncertain clock")
        actor = self.canonical._session(self._work.db, token)
        if actor["role"] != "owner" or actor["channel"] != "native" or actor["principal"] != access.partition.owner_id:
            raise PermissionError("Verified installation owner required")
        return actor, revision

    def _receipt_binding(self, access, scope):
        return _binding(self.canonical._key(self._work.db), _operation(access), _phase(access),
                        _request_resource(access, scope), access.purpose, scope.scopes)

    def prepare_synthetic(self, token, access, scope, *, declared, confirmed=False, expected_revision=None):
        """Fixture-only verified declaration and exact Level 2 preview ceremony."""
        if declared is not True or (access.operation is not _READ and confirmed is not True):
            raise PermissionError("Synthetic declaration and confirmation required")
        with self.transaction():
            db = self._work.db
            actor, lifecycle_revision = self._actor(token, access, scope)
            receipt = self.canonical._grant(
                db, token, OPERATIONAL, operation=_operation(access), phase=_phase(access),
                resource=_request_resource(access, scope), purpose=access.purpose, scopes=scope.scopes,
                expires=self.canonical.clock() + 120,
            )
            confirmation = None
            if access.operation is not _READ:
                placeholder = Grant(access, actor["principal"], self._policy(), lifecycle_revision, 0,
                                    scope.resources, frozenset(), frozenset(scope.scopes))
                snapshot = self.ontology.snapshot(placeholder)
                if type(expected_revision) is not int or expected_revision != snapshot.revision:
                    raise PermissionError("Stale synthetic preview")
                confirmation = self.canonical._issue_challenge(
                    db, actor, receipt, self._receipt_binding(access, scope), 2, lifecycle_revision,
                )
                db.execute("INSERT INTO ontology_confirmations VALUES (?, ?, ?, ?)", (
                    _digest(confirmation), self._policy(), snapshot.revision, snapshot.privacy_revision,
                ))
            return Evidence(scope, receipt, confirmation)

    def _authorize(self, token, access):
        evidence = self.resolve(token, access)
        actor, lifecycle_revision = self._actor(token, access, evidence.scope)
        db = self._work.db
        binding = self._receipt_binding(access, evidence.scope)
        self.canonical._receipt(db, actor, evidence.receipt, binding)
        key = self.canonical._key(db)
        active = set()
        for basis in evidence.scope.bases:
            source = _binding(key, _SOURCE, "read", basis.resource, access.purpose, basis.scopes)
            try:
                self.canonical._receipt(db, actor, basis.receipt, source)
            except PermissionError:
                continue
            active.add(basis.reference)
        receipts = tuple(tuple(row) for row in db.execute("SELECT id, revoked FROM receipts ORDER BY id"))
        consent_revision = int(_digest(_json((evidence.receipt, receipts))), 16)
        grant = Grant(access, actor["principal"], self._policy(), lifecycle_revision, consent_revision,
                      evidence.scope.resources, frozenset(active), frozenset(evidence.scope.scopes))
        return grant, evidence, actor, binding

    def authorize(self, actor, access):
        grant, _, _, _ = self._authorize(actor, access)
        self._local.actor = actor
        return grant

    def _current(self, grant):
        current, evidence, actor, binding = self._authorize(self._local.actor, grant.access)
        if current != grant:
            raise PermissionError("Stale governance decision")
        return evidence, actor, binding

    def snapshot(self, grant):
        self._current(grant)
        return self.ontology.snapshot(grant)

    def resolve_cursor(self, token):
        return self.ontology.resolve_cursor(token)

    def previous(self, guard):
        self._current(guard.view.grant)
        previous = self.ontology.previous(guard)
        if previous is not None:
            self._work.check_commit = lambda: self._current(guard.view.grant)
        return previous

    def _audit(self, view, kind, correlation, claim=None):
        grant = view.grant
        db = self._work.db
        audit = self.canonical._append(db, grant.principal, kind, correlation)
        session = self.ontology._session
        envelope = (
            1, kind, correlation, claim, grant.access.fingerprint, grant.policy_revision,
            grant.lifecycle_revision, grant.consent_revision, view.revision, view.privacy_revision,
        )
        db.execute("INSERT INTO ontology_canonical_audit VALUES (?, ?)", (
            audit, session.seal("ontology_canonical_audit", (audit,), envelope),
        ))

    def release(self, view, continuation):
        if view.grant.access.operation is not _READ or view.final_check is None:
            raise PermissionError("An exact release guard is required")
        view.final_check()
        correlation = uuid4().hex
        cursor = self.ontology._release(view, continuation, "live", correlation=correlation)
        self._audit(view, "ontology.read.authorized", correlation)
        self._work.check_commit = view.final_check
        self._work.check_release = view.final_check
        self._work.record_withheld = lambda: self._audit(view, "ontology.read.withheld", correlation)
        return cursor

    def _consume(self, view):
        evidence, actor, binding = self._current(view.grant)
        db = self._work.db
        if not isinstance(evidence.confirmation, str):
            raise PermissionError("Synthetic confirmation required")
        challenge = self.canonical._challenge(db, actor, evidence.confirmation)
        lifecycle_revision = db.execute("SELECT revision FROM challenge_revisions WHERE verifier=?",
                                        (challenge["verifier"],)).fetchone()
        scoped = db.execute("SELECT policy, revision, frontier FROM ontology_confirmations WHERE verifier=?",
                            (challenge["verifier"],)).fetchone()
        if (challenge["level"] != 2 or challenge["binding"] != binding or challenge["receipt"] != evidence.receipt
                or lifecycle_revision is None or lifecycle_revision[0] != view.grant.lifecycle_revision
                or scoped is None or tuple(scoped) != (view.grant.policy_revision, view.revision, view.privacy_revision)):
            raise PermissionError("Stale or mismatched synthetic confirmation")
        changed = db.execute("UPDATE challenges SET consumed=1 WHERE verifier=? AND consumed=0",
                             (challenge["verifier"],))
        if changed.rowcount != 1:
            raise PermissionError("Confirmation already consumed")
        return actor, binding, challenge

    def commit(self, guard, change):
        view = guard.view
        if view.grant.access.operation in (_READ, _SUPPRESS) or view.final_check is None:
            raise PermissionError("Unregistered mutation")
        actor, binding, challenge = self._consume(view)
        db = self._work.db
        claim = uuid4().hex
        db.execute("INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, 'started')", (
            claim, actor["verifier"], binding, challenge["receipt"], view.grant.lifecycle_revision,
            min(challenge["expires"], self.canonical.clock() + 10),
        ))
        self.canonical._append(db, view.grant.principal, "execution.reserve", claim)
        self.canonical._append(db, view.grant.principal, "execution.start", claim)
        result = self.ontology.commit(guard, change)
        db.execute("UPDATE claims SET status='succeeded' WHERE id=?", (claim,))
        self.canonical._append(db, "runtime", "execution.succeeded", claim)
        self._audit(view, "ontology.mutation.committed", result.correlation, claim)

        def check_commit():
            view.final_check()
            if self.canonical.clock() >= challenge["expires"]:
                raise PermissionError("Confirmation expired before commit")

        self._work.check_commit = check_commit
        self._work.check_release = view.final_check
        return result

    def suppress(self, intent):
        view = intent.guard.view
        if view.grant.access.operation is not _SUPPRESS or view.final_check is None:
            raise PermissionError("Separate privacy intent required")
        _, _, challenge = self._consume(view)
        result = self.ontology.suppress(intent)
        self._audit(view, "ontology.privacy.suppressed", result.correlation)

        def check_commit():
            view.final_check()
            if self.canonical.clock() >= challenge["expires"]:
                raise PermissionError("Privacy intent expired before commit")

        self._work.check_commit = check_commit
        self._work.check_release = view.final_check
        return result

    def read_committed(self, grant, event_id):
        raise PermissionError("Ontology publication remains disabled")

    def checkpoint(self, view, event, disposition):
        raise PermissionError("Ontology publication remains disabled")
