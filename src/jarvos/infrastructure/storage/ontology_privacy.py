"""Unwired, synthetic ontology disposition ledger and cleanup protocol."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
from typing import Callable, Protocol, Tuple
from uuid import uuid4

from jarvos.domain.ontology import Partition, VersionRef
from jarvos.domain.ontology.models import code
from jarvos.domain.ontology.temporal import utc

from .ontology_sqlite import (
    OntologyStorageError, _connect, _generation, _history, _partition, _private_path, _tombstones,
)


class Disposition(str, Enum):
    SUPPRESSED = "suppressed"
    PENDING = "pending_cleanup"
    ERASED = "erased"
    ANONYMIZED = "anonymized"


@dataclass(frozen=True)
class Eligibility:
    """Trusted, exact-version synthetic evidence, independent of ontology assertions."""

    target: VersionRef
    owner: str
    ownership_evidence: str
    deletable: bool
    holds: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Copy:
    name: str
    target: VersionRef
    key_generation: int
    byte_digest: str


class SyntheticCleanupPort(Protocol):
    def apply(self, copy: Copy, outcome: Disposition, attempt: str) -> str:
        """Idempotently handle a previously authorized, isolated synthetic copy."""
        ...

    def verify(self, copy: Copy, outcome: Disposition, attempt: str, proof: str) -> bool: ...


@dataclass(frozen=True)
class Inventory:
    targets: Tuple[VersionRef, ...]
    indexes: Tuple[str, ...]
    copies: Tuple[Copy, ...]
    backups: Tuple[str, ...]
    key_generations: Tuple[int, ...]
    held: bool


@dataclass(frozen=True)
class Report:
    disposition: Disposition
    inventory: Inventory
    copies: Tuple[Tuple[str, Disposition], ...]
    blockers: Tuple[str, ...]


def _version_rows(history):
    return (*history.claims, *history.evidence)


def _closure(edges, roots):
    incoming = {}
    for source, linked in edges:
        incoming.setdefault(linked, set()).add(source)
    affected, todo = set(roots), list(roots)
    while todo:
        for source in incoming.get(todo.pop(), ()):
            if source not in affected:
                affected.add(source)
                todo.append(source)
    return affected


class SyntheticPrivacy:
    """Design intentionally leaves canonical ciphertext and backups in retained custody."""

    def __init__(self, coordinator, eligibility: Callable[[VersionRef], Eligibility], worker: SyntheticCleanupPort):
        self.coordinator = coordinator
        self.eligibility = eligibility
        self.worker = worker

    @property
    def _session(self):
        return self.coordinator.ontology._session

    def _owner(self, token, partition, declared, confirmed):
        if not isinstance(partition, Partition):
            raise PermissionError("Invalid synthetic partition")
        actor = self.coordinator._custody_owner(self._session.db, token, declared, confirmed)
        if actor["principal"] != partition.owner_id:
            raise PermissionError("Owner scope mismatch")
        return actor["principal"]

    def _eligible(self, target):
        proof = self.eligibility(target)
        if (not isinstance(proof, Eligibility) or proof.target != target or proof.owner != target.partition.owner_id
                or proof.deletable is not True or type(proof.holds) is not tuple):
            raise PermissionError("Exact ownership and deletability evidence required")
        try:
            code(proof.ownership_evidence)
            for hold in proof.holds:
                code(hold)
        except ValueError:
            raise PermissionError("Invalid synthetic privacy evidence") from None
        return proof

    def _audit(self, owner, kind, correlation):
        self.coordinator.canonical._append(self._session.db, owner, kind, correlation)

    def _get(self, table, identifier):
        session = self._session
        row = session.db.execute(f"SELECT payload FROM {table} WHERE id=?", (identifier,)).fetchone()
        return None if row is None else session.unseal(table, (identifier,), row[0])

    def _insert(self, table, identifier, data):
        session = self._session
        session.db.execute(f"INSERT INTO {table} VALUES (?, ?)",
                           (identifier, session.seal(table, (identifier,), data)))

    def _list(self, table):
        session = self._session
        return tuple(
            session.unseal(table, (row["id"],), row["payload"])
            for row in session.db.execute(f"SELECT * FROM {table} ORDER BY id")
        )

    def _read_partition(self, partition):
        session = self._session
        key, row, context = _partition(session, partition)
        return key, row, _history(session, key, context)

    def _inventory(self, target):
        session = self._session
        key, row, history = self._read_partition(target.partition)
        records = {session.index("record", value.ref): value.ref for value in _version_rows(history)}
        match = session.index("record", target)
        if match not in records or match not in _tombstones(session, key, row["frontier"]):
            raise PermissionError("Exact committed suppression required")

        links = tuple(session.db.execute("SELECT source, target, role FROM links WHERE partition=?", (key,)))
        affected = _closure(((source, linked) for source, linked, _ in links), (match,))
        targets = tuple(sorted(records[identifier] for identifier in affected))
        copies = tuple(sorted((
            Copy(*data) for data in self._list("ontology_privacy_copies") if data[1] in targets
        ), key=lambda copy: copy.name))
        backup_rows = tuple(data for data in self._list("ontology_privacy_backups")
                            if data[1] == target.partition and affected.intersection(data[4]))
        # A prior generation can still have a retained wrapper or encrypted media.
        current_generation = _generation(session.db)
        generations = set(range(1, current_generation + 1)) if current_generation else {0}
        generations.update(copy.key_generation for copy in copies)
        generations.update(data[2] for data in backup_rows)
        return Inventory(
            targets, tuple(sorted(session.index("privacy-index", key, source, linked, role)
                                  for source, linked, role in links if source in affected or linked in affected)),
            copies, tuple(sorted(data[0] for data in backup_rows)), tuple(sorted(generations)),
            any(self._eligible(ref).holds for ref in targets),
        )

    def register_copy(self, token, name, target, *, declared, confirmed):
        """Register an exact synthetic ciphertext copy while its source is current."""
        code(name)
        with self.coordinator.transaction():
            owner = self._owner(token, target.partition, declared, confirmed)
            session = self._session
            key, row, history = self._read_partition(target.partition)
            match = session.index("record", target)
            record = session.db.execute("SELECT payload FROM records WHERE partition=? AND id=?", (key, match)).fetchone()
            edges = tuple(session.db.execute("SELECT source, target FROM links WHERE partition=?", (key,)))
            withheld = _closure(edges, _tombstones(session, key, row["frontier"]))
            source = next((value for value in _version_rows(history) if value.ref == target), None)
            now = datetime.fromtimestamp(self.coordinator.canonical.clock(), timezone.utc)
            if record is None or source is None or match in withheld or now >= source.controls.retain_until:
                raise PermissionError("Copy source is unavailable")
            proof = self._eligible(target)
            if proof.holds:
                raise PermissionError("Synthetic copy registration is restricted")
            copy = Copy(name, target, _generation(session.db), sha256(record[0]).hexdigest())
            identifier = session.index("privacy-copy", target.partition, name)
            data = (copy.name, copy.target, copy.key_generation, copy.byte_digest)
            previous = self._get("ontology_privacy_copies", identifier)
            if previous is not None and previous != data:
                raise PermissionError("Copy identity conflict")
            if previous is None:
                self._insert("ontology_privacy_copies", identifier, data)
                self._audit(owner, "ontology.privacy.copy_registered", identifier)
            return copy

    def register_backup(self, token, name, partition, image, *, declared, confirmed):
        """Verify a detached, private SQL image against the currently witnessed commitment."""
        code(name)
        path = _private_path(image)
        with self.coordinator.transaction():
            owner = self._owner(token, partition, declared, confirmed)
            session = self._session
            if path == self.coordinator.ontology._path:
                raise PermissionError("Detached synthetic backup required")
            current = self.coordinator._commitment(session.db, session.dataset)
            archived = _connect(path, readonly=True, immutable=True)
            try:
                archive = self.coordinator.ontology._open_session(archived, "active")
                if self.coordinator._commitment(archived, archive.dataset) != current:
                    raise PermissionError("Backup generation is not the current witnessed image")
                key, row, context = _partition(archive, partition)
                history = _history(archive, key, context)
                ids = tuple(sorted(archive.index("record", record.ref) for record in _version_rows(history)))
                data = (name, partition, _generation(archived), row["revision"], ids,
                        row["frontier"], current.generation, current.root)
            finally:
                archived.close()
            identifier = session.index("privacy-backup", partition, name)
            self._insert("ontology_privacy_backups", identifier, data)
            self._audit(owner, "ontology.privacy.backup_registered", identifier)

    def begin(self, token, request, target, outcome, deadline, *, declared, confirmed):
        code(request)
        if not isinstance(outcome, Disposition) or outcome not in (Disposition.ERASED, Disposition.ANONYMIZED):
            raise PermissionError("Explicit cleanup outcome required")
        deadline = utc(deadline)
        with self.coordinator.transaction():
            owner = self._owner(token, target.partition, declared, confirmed)
            proof = self._eligible(target)
            self._inventory(target)
            session = self._session
            identifier = session.index("privacy-request", owner, target.partition, request)
            binding = (target, outcome.value, deadline, proof.ownership_evidence)
            existing = self._get("ontology_cleanup", identifier)
            if existing is not None:
                if existing != binding:
                    raise PermissionError("Cleanup request identity conflict")
                return identifier
            now = datetime.fromtimestamp(self.coordinator.canonical.clock(), timezone.utc)
            if deadline <= now:
                raise PermissionError("Future cleanup deadline required")
            match = session.index("record", target)
            occupied = session.db.execute("SELECT 1 FROM ontology_cleanup WHERE target=?", (match,)).fetchone()
            if occupied is not None:
                raise PermissionError("An exact-version cleanup intent already exists")
            session.db.execute("INSERT INTO ontology_cleanup VALUES (?, ?, ?)", (
                identifier, match, session.seal("ontology_cleanup", (identifier,), binding),
            ))
            self._audit(owner, "ontology.privacy.cleanup_pending", identifier)
            return identifier

    def _job(self, identifier, partition):
        data = self._get("ontology_cleanup", identifier)
        if data is None or data[0].partition != partition:
            raise PermissionError("Cleanup intent unavailable")
        target, outcome, _, evidence = data
        if self._eligible(target).ownership_evidence != evidence:
            raise PermissionError("Cleanup eligibility changed")
        return target, Disposition(outcome)

    def report(self, token, target, identifier=None):
        with self.coordinator.transaction():
            self._owner(token, target.partition, True, True)
            inventory = self._inventory(target)
            if identifier is None:
                return Report(Disposition.SUPPRESSED, inventory, (), ("canonical_ciphertext_retained",))
            subject, _ = self._job(identifier, target.partition)
            if subject != target:
                raise PermissionError("Cleanup intent target mismatch")
            states = []
            for copy in inventory.copies:
                _, prior = self._step(identifier, copy)
                states.append((copy.name, self._verified_outcome(copy, prior) or Disposition.PENDING))
            blockers = ["canonical_ciphertext_retained", "key_retirement_unverified"]
            if inventory.backups:
                blockers.append("registered_backups_retained")
            if inventory.held:
                blockers.append("authorized_hold")
            return Report(Disposition.PENDING, inventory, tuple(states), tuple(blockers))

    def _verified_outcome(self, copy, prior):
        if prior is None or not prior[2] or prior[1] != copy.byte_digest:
            return None
        outcome = Disposition(prior[2])
        if self.worker.verify(copy, outcome, prior[0], prior[3]) is True:
            return outcome
        return None

    def _step(self, job, copy):
        session = self._session
        identifier = session.index("privacy-copy", copy.target.partition, copy.name)
        row = session.db.execute("SELECT payload FROM ontology_cleanup_steps WHERE job=? AND copy=?",
                                 (job, identifier)).fetchone()
        return identifier, None if row is None else session.unseal("ontology_cleanup_steps", (job, identifier), row[0])

    def _work(self, token, partition, job, name):
        owner = self._owner(token, partition, True, True)
        target, outcome = self._job(job, partition)
        inventory = self._inventory(target)
        if inventory.held:
            raise PermissionError("Cleanup blocked by hold")
        copy = next((copy for copy in inventory.copies if copy.name == name), None)
        if copy is None:
            raise PermissionError("Synthetic cleanup copy unavailable")
        identifier, prior = self._step(job, copy)
        return owner, outcome, copy, identifier, prior

    def step(self, token, partition, job, name):
        """Commit authorization before touching scratch data and checkpoint verified progress."""
        with self.coordinator.transaction():
            owner, outcome, copy, identifier, prior = self._work(token, partition, job, name)
            if prior is not None and prior[2]:
                result = self._verified_outcome(copy, prior)
                if result is None:
                    raise PermissionError("Cleanup proof no longer verifies")
                return result
            if prior is None:
                attempt = uuid4().hex
                session = self._session
                session.db.execute("INSERT INTO ontology_cleanup_steps VALUES (?, ?, ?)", (
                    job, identifier, session.seal("ontology_cleanup_steps", (job, identifier),
                                                   (attempt, copy.byte_digest, "", "")),
                ))
                self._audit(owner, "ontology.privacy.cleanup_started", attempt)
                self.coordinator._work.check_commit = lambda: self._work(token, partition, job, name)
        with self.coordinator.transaction():
            owner, outcome, copy, identifier, prior = self._work(token, partition, job, name)
            if prior is None or prior[1] != copy.byte_digest:
                raise OntologyStorageError()
            if prior[2]:
                result = self._verified_outcome(copy, prior)
                if result is None:
                    raise PermissionError("Cleanup proof no longer verifies")
                return result
            attempt = prior[0]
            proof = self.worker.apply(copy, outcome, attempt)
            code(proof)
            if self.worker.verify(copy, outcome, attempt, proof) is not True:
                raise PermissionError("Synthetic cleanup verification unavailable")
            self._work(token, partition, job, name)
            self._audit(owner, "ontology.privacy.copy_" + outcome.value, attempt)
            session = self._session
            session.db.execute("UPDATE ontology_cleanup_steps SET payload=? WHERE job=? AND copy=?", (
                session.seal("ontology_cleanup_steps", (job, identifier),
                             (attempt, copy.byte_digest, outcome.value, proof)),
                job, identifier,
            ))
            self.coordinator._work.check_commit = lambda: self._work(token, partition, job, name)
            return outcome
