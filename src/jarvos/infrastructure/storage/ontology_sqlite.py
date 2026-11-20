"""Isolated SQLite ontology prototype. No default paths or runtime composition."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from functools import wraps
from hashlib import sha256
from hmac import new as hmac_digest
import os
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory
from threading import local
from typing import Callable
from uuid import uuid4

from jarvos.application.ontology.key_custody import KeyMaterial, KeyProvider

from jarvos.application.ontology.ports import (
    CommitResult, CommittedEvent, CursorState, OntologyReadPort, Operation, ReplayDisposition, Snapshot,
)
from jarvos.domain.ontology import ClaimRevision, Context, Entity, EvidenceVersion, History, RevisionDisposition
from jarvos.domain.ontology.temporal import utc

from .crypto import decrypt_bytes, encrypt_bytes
from .ontology_codec import decode, encode
from .ontology_schema import PRIVACY_ROWS, SCHEMA, VERSION
from .ontology_key_custody import validate_material


_CURSOR_LIMIT = 128
_EVENT_KINDS = {
    Operation.RECORD: "claim_revision_recorded",
    Operation.CHANGE: "claim_revision_recorded",
    Operation.CORRECT: "claim_revision_superseded",
    Operation.RETRACT: "claim_revision_retracted",
    Operation.SUPPRESS: "projection_suppressed",
}


class OntologyStorageError(OSError):
    def __init__(self):
        super().__init__("Ontology persistence unavailable")


def _private_path(path):
    path = Path(path).absolute()
    parent = path.parent
    info = parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or parent.resolve() != parent
            or info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise OntologyStorageError()
    return path


def _check_file(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise OntologyStorageError()


def _allocate(path):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)


def _connect(path, *, readonly=False, immutable=False):
    _private_path(path)
    _check_file(path)
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = path.with_name(path.name + suffix)
        if os.path.lexists(sidecar):
            if immutable or suffix != "-journal":
                raise OntologyStorageError()
            _check_file(sidecar)
    mode = "ro" if readonly else "rw"
    parameters = f"?mode={mode}" + ("&immutable=1" if immutable else "")
    db = sqlite3.connect(path.as_uri() + parameters, uri=True, isolation_level=None, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        if not readonly:
            db.execute("PRAGMA secure_delete=ON")
    except BaseException:
        db.close()
        raise
    return db


@dataclass(frozen=True)
class _Session:
    db: sqlite3.Connection
    key: bytes
    dataset: str
    backup_id: str = ""
    material: KeyMaterial = None

    def index(self, *parts):
        key = self.material.index_key if self.material is not None else self.key
        subkey = hmac_digest(key, b"jarvos-ontology-index-v1", sha256).digest()
        return hmac_digest(subkey, encode((self.dataset, *parts)), sha256).hexdigest()

    def seal(self, table, identity, value):
        binding = identity if self.material is None else (self.material.generation, *identity)
        return encrypt_bytes(self.key, encode((VERSION, self.dataset, table, binding, value)))

    def unseal(self, table, identity, value):
        try:
            version, dataset, kind, binding, payload = decode(decrypt_bytes(self.key, value))
            expected = identity if self.material is None else (self.material.generation, *identity)
            if (version, dataset, kind, binding) != (VERSION, self.dataset, table, expected):
                raise ValueError("Invalid ontology row binding")
            return payload
        except Exception:
            # Authentication and decoding both fail closed without exposing row or key details.
            raise OntologyStorageError() from None


def _key(provider):
    try:
        value = provider()
    except Exception:
        raise OntologyStorageError() from None
    if type(value) is not bytes or len(value) != 32:
        raise OntologyStorageError()
    return value


def _load_session(db, key, mount):
    row = db.execute("SELECT * FROM metadata WHERE singleton=1").fetchone()
    if row is None or row["version"] != VERSION or row["mount"] != mount:
        raise OntologyStorageError()
    generation = _generation(db)
    material = validate_material(key, row["dataset"], generation) if generation else None
    if not generation and isinstance(key, KeyMaterial):
        raise OntologyStorageError()
    session = _Session(db, material.encryption_key if material else key, row["dataset"], row["backup_id"], material)
    expected = (mount, session.backup_id, material.index_key.hex()) if material else (mount, session.backup_id)
    if session.unseal("metadata", (), row["verifier"]) != expected:
        raise OntologyStorageError()
    return session


def _generation(db):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='ontology_custody'").fetchone() is None:
        return 0
    row = db.execute("SELECT generation FROM ontology_custody WHERE id=1").fetchone()
    if row is None or type(row[0]) is not int or row[0] < 1:
        raise OntologyStorageError()
    return row[0]


def _manifest(session, partition):
    """Authenticate membership of immutable history and the current suppression ledger."""
    digest = sha256()
    for query in (
        "SELECT id, payload FROM entities WHERE partition=? ORDER BY id",
        "SELECT id, sequence, payload FROM records WHERE partition=? ORDER BY id",
        "SELECT target, replacement, sequence, payload FROM dispositions WHERE partition=? ORDER BY target",
        "SELECT target, frontier, payload FROM tombstones WHERE partition=? ORDER BY target",
    ):
        digest.update(query.encode("ascii"))
        for row in session.db.execute(query, (partition,)):
            digest.update(encode(tuple(sha256(value).hexdigest() if isinstance(value, bytes) else value for value in row)))
    return digest.hexdigest()


def _partition(session, ref):
    key = session.index("partition", ref)
    row = session.db.execute("SELECT * FROM partitions WHERE id=?", (key,)).fetchone()
    if row is None:
        raise OntologyStorageError()
    context, revision, frontier, manifest = session.unseal("partitions", (key,), row["payload"])
    if (not isinstance(context, Context) or context.partition != ref
            or (revision, frontier) != (row["revision"], row["frontier"])
            or manifest != _manifest(session, key)):
        raise OntologyStorageError()
    return key, row, context


def _persist_partition(session, key, context, revision, frontier, *, previous=None):
    payload = session.seal("partitions", (key,), (context, revision, frontier, _manifest(session, key)))
    if previous is None:
        session.db.execute("UPDATE partitions SET payload=? WHERE id=?", (payload, key))
        return
    cursor = session.db.execute(
        "UPDATE partitions SET revision=?, frontier=?, payload=? WHERE id=? AND revision=? AND frontier=?",
        (revision, frontier, payload, key, *previous),
    )
    if cursor.rowcount != 1:
        raise OntologyStorageError()


def _link_rows(session, record):
    if isinstance(record, ClaimRevision):
        return {
            (session.index("record", record.ref), session.index("record", link.evidence),
             session.index("link-role", link.relation, link.required_for_use))
            for link in record.evidence
        }
    if record.derivation is not None:
        return {
            (session.index("record", record.ref), session.index("record", ref), session.index("link-role", "input", True))
            for ref in record.derivation.required_inputs
        }
    return set()


def _tombstones(session, key, frontier):
    targets = set()
    rows = session.db.execute("SELECT * FROM tombstones WHERE partition=? ORDER BY frontier", (key,))
    for expected, row in enumerate(rows, 1):
        value = session.unseal("tombstones", (key, row["target"]), row["payload"])
        if value[0] != expected or row["frontier"] != expected or value[3] != "suppressed_pending":
            raise OntologyStorageError()
        targets.add(row["target"])
    if len(targets) != frontier:
        raise OntologyStorageError()
    return targets


def _history(session, key, context):
    entities, evidence, claims, dispositions = [], [], [], []
    for row in session.db.execute("SELECT * FROM entities WHERE partition=? ORDER BY id", (key,)):
        entity = session.unseal("entities", (key, row["id"]), row["payload"])
        if not isinstance(entity, Entity) or session.index("entity", entity.ref) != row["id"]:
            raise OntologyStorageError()
        entities.append(entity)
    for row in session.db.execute("SELECT * FROM records WHERE partition=? ORDER BY sequence", (key,)):
        record = session.unseal("records", (key, row["id"]), row["payload"])
        if (not isinstance(record, (EvidenceVersion, ClaimRevision)) or record.recorded.sequence != row["sequence"]
                or session.index("record", record.ref) != row["id"]):
            raise OntologyStorageError()
        (evidence if isinstance(record, EvidenceVersion) else claims).append(record)
    for row in session.db.execute("SELECT * FROM dispositions WHERE partition=? ORDER BY sequence", (key,)):
        disposition = session.unseal("dispositions", (key, row["target"]), row["payload"])
        if not isinstance(disposition, RevisionDisposition):
            raise OntologyStorageError()
        replacement = session.index("record", disposition.replacement) if disposition.replacement else None
        if (session.index("record", disposition.target), replacement, disposition.recorded.sequence) != (
            row["target"], row["replacement"], row["sequence"],
        ):
            raise OntologyStorageError()
        dispositions.append(disposition)
    expected = set().union(*(_link_rows(session, record) for record in (*evidence, *claims)))
    actual = set(map(tuple, session.db.execute(
        "SELECT source, target, role FROM links WHERE partition=?", (key,),
    )))
    if expected != actual:
        raise OntologyStorageError()
    try:
        return History(context, tuple(entities), tuple(evidence), tuple(claims), tuple(dispositions))
    except ValueError:
        raise OntologyStorageError() from None


def _suppressed(session, history, targets):
    return frozenset(
        record.ref for record in (*history.claims, *history.evidence)
        if session.index("record", record.ref) in targets
    )


def _atomic(method):
    """Keep a failed port operation atomic even if its caller handles the error."""
    @wraps(method)
    def run(self, *args, **kwargs):
        db = self._session.db
        db.execute("SAVEPOINT ontology_operation")
        try:
            result = method(self, *args, **kwargs)
        except BaseException:
            db.execute("ROLLBACK TO ontology_operation")
            db.execute("RELEASE ontology_operation")
            raise
        db.execute("RELEASE ontology_operation")
        return result
    return run


class SQLiteOntology:
    def __init__(self, path: Path, key_provider: Callable[[], bytes], *, clock: Callable[[], datetime],
                 custody: KeyProvider = None):
        self._path = _private_path(path)
        self._key_provider = key_provider
        self._custody = custody
        self._clock = clock
        self._local = local()

    @classmethod
    def create(cls, path: Path, key_provider: Callable[[], bytes], *, clock: Callable[[], datetime]) -> "SQLiteOntology":
        """Create a new private database. Existing databases are never reinitialized."""
        adapter = cls(path, key_provider, clock=clock)
        key = _key(key_provider)
        _allocate(adapter._path)
        db, committed = None, False
        try:
            db = _connect(adapter._path)
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
            session = _Session(db, key, uuid4().hex)
            db.execute("INSERT INTO metadata VALUES (1, ?, ?, 'active', '', ?)", (
                VERSION, session.dataset, session.seal("metadata", (), ("active", "")),
            ))
            db.commit()
            committed = True
        except (sqlite3.Error, ValueError, RuntimeError):
            raise OntologyStorageError() from None
        finally:
            if db is not None:
                db.close()
            if not committed:
                adapter._path.unlink()
        return adapter

    @property
    def _session(self):
        session = getattr(self._local, "session", None)
        if session is None:
            raise OntologyStorageError()
        return session

    @contextmanager
    def _join(self, db, *, initialize=False):
        """Bind ontology operations to a trusted canonical connection without committing it."""
        if (getattr(self._local, "session", None) is not None or not db.in_transaction
                or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1
                or Path(db.execute("PRAGMA database_list").fetchone()[2]).resolve() != self._path):
            raise OntologyStorageError()
        if initialize:
            # executescript would implicitly commit the caller's transaction.
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    db.execute(statement)
            dataset = uuid4().hex
            material = None
            if self._custody is not None:
                material = validate_material(self._custody.provision(dataset), dataset, 1)
                db.execute("CREATE TABLE ontology_custody (id INTEGER PRIMARY KEY CHECK(id=1), generation INTEGER NOT NULL)")
                db.execute("INSERT INTO ontology_custody VALUES (1, 1)")
            session = _Session(db, material.encryption_key if material else _key(self._key_provider),
                               dataset, material=material)
            db.execute("INSERT INTO metadata VALUES (1, ?, ?, 'active', '', ?)", (
                VERSION, session.dataset, session.seal("metadata", (), self._mount_binding(session, "active", "")),
            ))
        self._local.session = self._open_session(db, "active")
        try:
            yield
        finally:
            self._local.session = None

    @staticmethod
    def _mount_binding(session, mount, backup_id):
        return (mount, backup_id, session.material.index_key.hex()) if session.material else (mount, backup_id)

    def _open_session(self, db, mount):
        generation = _generation(db)
        if generation:
            if self._custody is None:
                raise OntologyStorageError()
            dataset, = db.execute("SELECT dataset FROM metadata WHERE singleton=1").fetchone()
            key = self._custody.load(dataset, generation)
        else:
            if self._custody is not None:
                raise OntologyStorageError()
            key = _key(self._key_provider)
        return _load_session(db, key, mount)

    @_atomic
    def _rotate(self):
        old = self._session
        if self._custody is None or old.material is None:
            raise OntologyStorageError()
        new_key = validate_material(self._custody.stage_rotation(old.material), old.dataset, old.material.generation + 1)
        if new_key.index_key != old.material.index_key or new_key.encryption_key == old.key:
            raise OntologyStorageError()
        new = replace(old, key=new_key.encryption_key, material=new_key)
        partitions = old.db.execute("SELECT * FROM partitions").fetchall()
        contexts = []
        for row in partitions:
            context, _, _, _ = old.unseal("partitions", (row["id"],), row["payload"])
            _partition(old, context.partition)
            history = _history(old, row["id"], context)
            targets = _tombstones(old, row["id"], row["frontier"])
            if len(_suppressed(old, history, targets)) != len(targets):
                raise OntologyStorageError()
            contexts.append(context)
        tables = (
            ("entities", ("partition", "id")), ("records", ("partition", "id")),
            ("dispositions", ("partition", "target")), ("tombstones", ("partition", "target")),
            ("audit_intents", ("partition", "correlation")), ("requests", ("partition", "id")),
            ("outbox", ("partition", "id")), ("checkpoints", ("partition", "consumer", "sequence")),
            ("cursors", ("partition", "namespace", "id")), ("ontology_canonical_audit", ("audit_id",)),
        )
        for table, fields in (*tables, *PRIVACY_ROWS):
            predicate = " AND ".join(f"{field}=?" for field in fields)
            for row in old.db.execute(f"SELECT * FROM {table}").fetchall():
                identity = tuple(row[field] for field in fields)
                payload = old.unseal(table, identity, row["payload"])
                old.db.execute(f"UPDATE {table} SET payload=? WHERE {predicate}",
                               (new.seal(table, identity, payload), *identity))
        for row, context in zip(partitions, contexts):
            _persist_partition(new, row["id"], context, row["revision"], row["frontier"])
        old.db.execute("UPDATE ontology_custody SET generation=? WHERE id=1", (new_key.generation,))
        old.db.execute("UPDATE metadata SET verifier=? WHERE singleton=1",
                       (new.seal("metadata", (), self._mount_binding(new, "active", "")),))
        self._local.session = new
        return new_key.generation

    @contextmanager
    def transaction(self):
        if getattr(self._local, "session", None) is not None:
            raise OntologyStorageError()
        db = None
        try:
            db = _connect(self._path)
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='ontology_generation'").fetchone():
                # Integrated storage can only be accessed through the witnessed coordinator.
                raise OntologyStorageError()
            self._local.session = self._open_session(db, "active")
            yield
            db.commit()
        except (sqlite3.Error, ValueError, RuntimeError, TypeError, KeyError, IndexError, AttributeError):
            raise OntologyStorageError() from None
        finally:
            self._local.session = None
            if db is not None:
                # Closing an uncommitted connection rolls back even on cancellation.
                db.close()

    @_atomic
    def initialize_synthetic(self, context: Context, entities: tuple):
        """Bootstrap an empty synthetic partition inside an explicit transaction."""
        history = History(context, entities)
        session = self._session
        key = session.index("partition", context.partition)
        session.db.execute("INSERT INTO partitions VALUES (?, 0, 0, X'')", (key,))
        for entity in history.entities:
            identifier = session.index("entity", entity.ref)
            session.db.execute("INSERT INTO entities VALUES (?, ?, ?)", (
                key, identifier, session.seal("entities", (key, identifier), entity),
            ))
        _persist_partition(session, key, context, 0, 0)

    def snapshot(self, grant):
        session = self._session
        key, row, context = _partition(session, grant.access.partition)
        targets = _tombstones(session, key, row["frontier"])
        history = _history(session, key, context)
        suppressed = _suppressed(session, history, targets)
        if len(suppressed) != len(targets):
            raise OntologyStorageError()
        return Snapshot(history, row["revision"], row["frontier"], suppressed)

    def _guard(self, view):
        key, row, context = _partition(self._session, view.grant.access.partition)
        if (row["revision"], row["frontier"]) != (view.revision, view.privacy_revision):
            raise OntologyStorageError()
        return key, context

    def _audit(self, key, view, correlation):
        session = self._session
        grant = view.grant
        entry = (
            utc(self._clock()), "ALLOW", grant.access.operation, grant.access.fingerprint,
            session.index("principal", grant.principal),
            grant.policy_revision, grant.lifecycle_revision, grant.consent_revision, view.revision, view.privacy_revision,
        )
        session.db.execute("INSERT INTO audit_intents VALUES (?, ?, ?)", (
            key, correlation, session.seal("audit_intents", (key, correlation), entry),
        ))

    def resolve_cursor(self, token):
        return self._resolve_cursor(token, "live")

    def _resolve_cursor(self, token, namespace):
        session = self._session
        identifier = session.index("cursor", token)
        row = session.db.execute("SELECT * FROM cursors WHERE id=? AND namespace=?", (identifier, namespace)).fetchone()
        if row is None:
            return None
        state = session.unseal("cursors", (row["partition"], namespace, identifier), row["payload"])
        if not isinstance(state, CursorState):
            raise OntologyStorageError()
        return state

    def release(self, view, continuation):
        return self._release(view, continuation, "live")

    @_atomic
    def _release(self, view, continuation, namespace, *, correlation=None):
        session = self._session
        key, _ = self._guard(view)
        if view.grant.access.operation is not Operation.READ:
            raise OntologyStorageError()
        self._audit(key, view, correlation or uuid4().hex)
        if continuation is None:
            return None
        token = uuid4().hex
        identifier = session.index("cursor", token)
        session.db.execute(
            "INSERT INTO cursors (partition, namespace, id, payload) VALUES (?, ?, ?, ?)",
            (key, namespace, identifier, session.seal("cursors", (key, namespace, identifier), continuation)),
        )
        session.db.execute(
            "DELETE FROM cursors WHERE partition=? AND serial NOT IN "
            "(SELECT serial FROM cursors WHERE partition=? ORDER BY serial DESC LIMIT ?)",
            (key, key, _CURSOR_LIMIT),
        )
        return token

    def _request(self, guard):
        session = self._session
        key, context = self._guard(guard.view)
        grant = guard.view.grant
        identifier = session.index("request", grant.principal, guard.request_id)
        return key, context, identifier

    def previous(self, guard):
        key, _, identifier = self._request(guard)
        session = self._session
        row = session.db.execute(
            "SELECT * FROM requests WHERE partition=? AND id=?", (key, identifier),
        ).fetchone()
        if row is None:
            return None
        access = guard.view.grant.access
        expected = (access.operation, access.fingerprint, row["correlation"])
        if session.unseal("requests", (key, identifier), row["payload"]) != expected:
            raise OntologyStorageError()
        return CommitResult(row["correlation"])

    def _finish(self, key, identifier, guard, kind, resource, frontier, correlation):
        session = self._session
        if kind != _EVENT_KINDS.get(guard.view.grant.access.operation) or resource not in guard.view.grant.resources:
            raise OntologyStorageError()
        self._audit(key, guard.view, correlation)
        access = guard.view.grant.access
        session.db.execute("INSERT INTO requests VALUES (?, ?, ?, ?)", (
            key, identifier, correlation,
            session.seal("requests", (key, identifier), (access.operation, access.fingerprint, correlation)),
        ))
        sequence = session.db.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM outbox WHERE partition=?", (key,),
        ).fetchone()[0]
        event = CommittedEvent(uuid4().hex, access.partition, kind, VERSION, resource, sequence, frontier, correlation)
        session.db.execute("INSERT INTO outbox VALUES (?, ?, ?, ?, ?)", (
            key, event.event_id, sequence, correlation, session.seal("outbox", (key, event.event_id), event),
        ))
        return CommitResult(correlation)

    @_atomic
    def commit(self, guard, change):
        session = self._session
        key, context, identifier = self._request(guard)
        history = change.history
        previous = _history(session, key, context)
        if previous.context != history.context or set(previous.entities) != set(history.entities):
            raise OntologyStorageError()
        collections = tuple(
            (set(getattr(previous, field)), set(getattr(history, field)))
            for field in ("evidence", "claims", "dispositions")
        )
        if any(not before <= after for before, after in collections):
            raise OntologyStorageError()
        new_evidence, new_claims, new_dispositions = (after - before for before, after in collections)
        operation = guard.view.grant.access.operation
        if not (
            operation in (Operation.RECORD, Operation.CHANGE) and len(new_claims) == 1 and not new_dispositions
            or operation is Operation.CORRECT and len(new_claims) == len(new_dispositions) == 1
            or operation is Operation.RETRACT and len(new_dispositions) == 1 and not (new_claims or new_evidence)
        ):
            raise OntologyStorageError()
        if (any(record.ref not in guard.view.grant.resources or record.recorded.sequence <= previous.latest_sequence
                for record in (*new_evidence, *new_claims))
                or any(item.target not in guard.view.grant.resources for item in new_dispositions)
                or change.resource != (next(iter(new_claims)).ref if new_claims else next(iter(new_dispositions)).target)):
            raise OntologyStorageError()
        records = (*new_evidence, *new_claims)
        for record in records:
            record_id = session.index("record", record.ref)
            session.db.execute("INSERT INTO records VALUES (?, ?, ?, ?)", (
                key, record_id, record.recorded.sequence, session.seal("records", (key, record_id), record),
            ))
        for record in records:
            session.db.executemany("INSERT INTO links VALUES (?, ?, ?, ?)", (
                (key, *edge) for edge in sorted(_link_rows(session, record))
            ))
        for item in new_dispositions:
            target = session.index("record", item.target)
            replacement = session.index("record", item.replacement) if item.replacement else None
            session.db.execute("INSERT INTO dispositions VALUES (?, ?, ?, ?, ?)", (
                key, target, replacement, item.recorded.sequence, session.seal("dispositions", (key, target), item),
            ))
        revision, frontier = guard.view.revision, guard.view.privacy_revision
        _persist_partition(session, key, context, revision + 1, frontier, previous=(revision, frontier))
        return self._finish(key, identifier, guard, change.event_kind, change.resource, frontier, uuid4().hex)

    @_atomic
    def suppress(self, intent):
        session = self._session
        guard = intent.guard
        key, context, identifier = self._request(guard)
        if guard.view.grant.access.resources != (intent.target,):
            raise OntologyStorageError()
        target = session.index("record", intent.target)
        revision, frontier = guard.view.revision, guard.view.privacy_revision
        correlation = uuid4().hex
        payload = session.seal("tombstones", (key, target), (
            frontier + 1, intent.recorded_at, correlation, "suppressed_pending",
        ))
        session.db.execute("INSERT INTO tombstones VALUES (?, ?, ?, ?)", (key, target, frontier + 1, payload))
        _persist_partition(session, key, context, revision + 1, frontier + 1, previous=(revision, frontier))
        return self._finish(key, identifier, guard, "projection_suppressed", intent.target, frontier + 1, correlation)

    def read_committed(self, grant, event_id):
        if grant.access.operation is not Operation.REPLAY:
            raise OntologyStorageError()
        session = self._session
        key, _, _ = _partition(session, grant.access.partition)
        row = session.db.execute("SELECT * FROM outbox WHERE partition=? AND id=?", (key, event_id)).fetchone()
        if row is None:
            return None
        event = session.unseal("outbox", (key, event_id), row["payload"])
        if (not isinstance(event, CommittedEvent)
                or (event.partition, event.event_id, event.sequence, event.correlation)
                != (grant.access.partition, event_id, row["sequence"], row["correlation"])):
            raise OntologyStorageError()
        return event if event.resource in grant.resources else None

    @_atomic
    def checkpoint(self, view, event, disposition):
        session = self._session
        key, _ = self._guard(view)
        if (self.read_committed(view.grant, event.event_id) != event or event.resource not in view.grant.resources
                or event.privacy_revision > view.privacy_revision or not isinstance(disposition, ReplayDisposition)):
            raise OntologyStorageError()
        consumer = session.index("consumer", view.grant.principal, view.grant.access.purpose)
        identity = (key, consumer, event.sequence)
        row = session.db.execute(
            "SELECT * FROM checkpoints WHERE partition=? AND consumer=? AND sequence=?", identity,
        ).fetchone()
        if row is not None:
            prior_id, prior = session.unseal("checkpoints", identity, row["payload"])
            if row["event"] != event.event_id or prior_id != event.event_id or not isinstance(prior, ReplayDisposition):
                raise OntologyStorageError()
            if prior is ReplayDisposition.VISIBLE and disposition is ReplayDisposition.WITHHELD:
                session.db.execute("UPDATE checkpoints SET payload=? WHERE partition=? AND consumer=? AND sequence=?", (
                    session.seal("checkpoints", identity, (event.event_id, disposition)), *identity,
                ))
            return
        expected = session.db.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM checkpoints WHERE partition=? AND consumer=?",
            (key, consumer),
        ).fetchone()[0]
        if event.sequence != expected:
            raise OntologyStorageError()
        session.db.execute("INSERT INTO checkpoints VALUES (?, ?, ?, ?, ?)", (
            *identity, event.event_id, session.seal("checkpoints", identity, (event.event_id, disposition)),
        ))

    def backup(self, destination: Path) -> None:
        """Export a detached, read-only recovery image from a committed live snapshot."""
        destination = _private_path(destination)
        with self.transaction():
            session = self._session
            with TemporaryDirectory(dir=destination.parent) as workspace:
                output = Path(workspace) / "backup.sqlite3"
                _allocate(output)
                source = _connect(self._path, readonly=True)
                try:
                    target = _connect(output)
                    try:
                        source.backup(target)
                        target.execute("BEGIN IMMEDIATE")
                        for table in ("cursors", "checkpoints", "outbox", "requests", "audit_intents"):
                            target.execute(f"DELETE FROM {table}")
                        backup_id = uuid4().hex
                        target.execute("UPDATE metadata SET mount='backup', backup_id=?, verifier=? WHERE singleton=1", (
                            backup_id, session.seal("metadata", (), self._mount_binding(session, "backup", backup_id)),
                        ))
                        target.commit()
                    finally:
                        target.close()
                finally:
                    source.close()
                # Publish only a completed file, and never overwrite an existing copy.
                os.link(output, destination)
            directory = os.open(destination.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)

    def recovery_reader(self, backup: Path) -> OntologyReadPort:
        path = _private_path(backup)
        with self.transaction():
            db = _connect(path, readonly=True, immutable=True)
            try:
                archive = self._open_session(db, "backup")
                if not self._same_index(self._session, archive) or not archive.backup_id:
                    raise OntologyStorageError()
                return _RecoveryReader(self, path, archive.backup_id)
            finally:
                db.close()

    @staticmethod
    def _same_index(live, archive):
        return live.dataset == archive.dataset and live.index("archive-binding") == archive.index("archive-binding")


class _RecoveryReader:
    """Historical read port over a detached backup, pinned to a separate live frontier."""

    def __init__(self, live, backup, backup_id):
        self._live = live
        self._backup = backup
        self._backup_id = backup_id

    @contextmanager
    def _archive(self):
        live = self._live._session
        db = _connect(self._backup, readonly=True, immutable=True)
        try:
            archive = self._live._open_session(db, "backup")
            if not self._live._same_index(live, archive) or archive.backup_id != self._backup_id:
                raise OntologyStorageError()
            yield archive
        finally:
            db.close()

    def snapshot(self, grant):
        if grant.access.operation is not Operation.READ:
            raise OntologyStorageError()
        live = self._live._session
        live_key, live_row, _ = _partition(live, grant.access.partition)
        current = _tombstones(live, live_key, live_row["frontier"])
        with self._archive() as archive:
            key, row, context = _partition(archive, grant.access.partition)
            historic = _tombstones(archive, key, row["frontier"])
            if (row["revision"] > live_row["revision"] or row["frontier"] > live_row["frontier"]
                    or not historic <= current):
                raise OntologyStorageError()
            history = _history(archive, key, context)
            return Snapshot(history, live_row["revision"], live_row["frontier"], _suppressed(archive, history, current))

    def resolve_cursor(self, token):
        with self._archive() as archive:
            return self._live._resolve_cursor(token, archive.backup_id)

    def release(self, view, continuation):
        with self._archive() as archive:
            return self._live._release(view, continuation, archive.backup_id)
