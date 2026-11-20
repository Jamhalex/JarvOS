"""Synthetic tests using actual canonical storage with an independent witness double."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
import sqlite3
from threading import Barrier

import pytest

from jarvos.application import owner_privacy
from jarvos.application.lifecycle import lifecycle_binding, submit_owner_transition
from jarvos.application.ontology.ports import Operation
from jarvos.application.ontology.use_cases import Command, OntologyApplication, Restricted, Suppression
from jarvos.application.ontology.witness import WitnessState
from jarvos.infrastructure.storage import lifecycle
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.ontology_integration import Basis, Scope, SyntheticCanonicalOntology
from jarvos.infrastructure.storage.ontology_sqlite import SQLiteOntology
from tests.helpers.runtime import init_runtime_security
from tests.unit.test_ontology_sqlite import CONTEXT, KEY, PARTITION, PERSON, at, proposal, query


class WitnessDouble:
    def __init__(self):
        self.state = None
        self.available = True
        self.block_finalize = False
        self.on_prepare = None
        self.on_finalize = None

    def initialize(self, initial):
        if not self.available or self.state is not None or initial.generation != 0:
            raise OSError("Synthetic witness initialization refused")
        self.state = WitnessState(initial)

    def inspect(self):
        if not self.available or self.state is None:
            raise OSError("Synthetic witness unavailable")
        return self.state

    def prepare(self, transition):
        if (self.inspect() != WitnessState(transition.previous)
                or transition.candidate.generation != transition.previous.generation + 1
                or transition.candidate.dataset != transition.previous.dataset):
            raise OSError("Synthetic witness preparation mismatch")
        self.state = WitnessState(transition.previous, transition)
        if self.on_prepare:
            self.on_prepare()

    def finalize(self, transition):
        if self.block_finalize or self.inspect() != WitnessState(transition.previous, transition):
            raise OSError("Synthetic witness finalization refused")
        self.state = WitnessState(transition.candidate)
        if self.on_finalize:
            self.on_finalize()


class Fixture:
    def __init__(self, *, custody=None, witness=None):
        self.time = at(2).timestamp()
        self.witness = witness if witness is not None else WitnessDouble()
        self.custody = custody
        self.policy = 1
        self.canonical = LocalEnforcementStore(
            lifecycle.enforcement_directory(), clock=lambda: self.time, enrolled_only=True,
            verify_presence=lambda principal, role, channel: (principal, role, channel)
            == ("synthetic-owner", "owner", "native"),
        )
        self.path = self.canonical.directory / "enforcement.sqlite3"
        self.owner = self.canonical.issue_owner_session("synthetic-owner", enroll=True)
        self.basis = self.canonical.grant(
            self.owner, "OPERATIONAL", operation="synthetic.ontology.source", phase="read",
            resource="synthetic-source", purpose="synthetic-review", scopes=("synthetic-scope",),
            expires=self.time + 240, declared=True,
        )
        binding = lifecycle_binding("synthetic-system-revoke", "revoke_consent", {})
        self.system_receipt = self.canonical.grant(
            self.owner, "OPERATIONAL", operation="lifecycle", phase="transition", resource=binding,
            purpose="revoke_consent", scopes=("lifecycle.transition",), expires=self.time + 240, declared=True,
        )
        self.resources = {PERSON.ref}
        self.proofs = {}
        lifecycle.persist_snapshot({
            "current_state": "OPERATIONAL", "_lifecycle_revision": 1,
            "context": {
                "authority_confirmed": True, "limits_defined": True, "relation_mode": "active_confirmed",
                "minimal_core_active": True, "operational_active": True,
            },
        })
        self.coordinator = self.reopen()
        self.coordinator.initialize_synthetic(CONTEXT, (PERSON,))
        self.app = self.use(self.coordinator)

    def now(self):
        return datetime.fromtimestamp(self.time, timezone.utc)

    def reopen(self):
        ontology = SQLiteOntology(self.path, lambda: KEY, clock=self.now, custody=self.custody)
        return SyntheticCanonicalOntology(
            self.canonical, ontology, self.witness, resolve=self.resolve, policy_revision=lambda: self.policy,
            lifecycle_lock=lifecycle.writer_lock, lifecycle_snapshot=lifecycle.load_snapshot,
        )

    def resolve(self, token, access):
        try:
            return self.proofs[token, access]
        except KeyError:
            raise PermissionError("Missing scoped synthetic evidence") from None

    def use(self, coordinator):
        return OntologyApplication(
            coordinator, coordinator, coordinator, coordinator, coordinator, coordinator,
            clock=self.now, fingerprint_key=b"i" * 32,
        )

    def scope(self, eligible=()):
        return Scope(frozenset(self.resources), ("synthetic-scope",),
                     (Basis("synthetic-basis", self.basis, "synthetic-source", ("synthetic-scope",)),), frozenset(eligible))

    def prepare(self, access, *, revision=None, eligible=()):
        evidence = self.coordinator.prepare_synthetic(
            self.owner, access, self.scope(eligible), declared=True, confirmed=True, expected_revision=revision,
        )
        self.proofs[self.owner, access] = evidence
        return evidence

    def draft(self, identifier="synthetic-claim", revision=0, *, prior=None, request_id=None, value="quiet"):
        record, evidence = proposal(identifier, version=prior.version + 1 if prior else 1, value=value)
        controls = replace(record.controls, basis_refs=("synthetic-basis",))
        record = replace(record, controls=controls)
        evidence = replace(evidence, controls=controls)
        self.resources.update((record.ref, evidence.ref))
        return Command(
            Operation.CORRECT if prior is not None else Operation.RECORD, PARTITION,
            "synthetic-review", request_id or ("request-" + evidence.ref.record_id), revision,
            prior, record, (evidence,),
        )

    def prepare_write(self, command):
        return self.prepare(self.app._write_access(command), revision=command.expected_revision)

    def prepare_read(self, request=None):
        request = request if request is not None else query()
        self.prepare(self.app._read_access(request)[0])
        return request

    def rows(self, sql):
        with sqlite3.connect(self.path) as db:
            return db.execute(sql).fetchall()

    def withdraw(self, receipt):
        with lifecycle.writer_lock():
            return self.canonical.withdraw(self.owner, owner_privacy.lifecycle_state(allow_pending=True), receipt)


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    init_runtime_security(str(tmp_path))
    fixture = Fixture()
    monkeypatch.setattr(owner_privacy, "owner_privacy_store", lambda: fixture.canonical)
    return fixture


def test_exact_confirmation_and_canonical_audit_share_the_commit(profile):
    command = profile.draft()
    proof = profile.prepare_write(command)
    different = replace(command, claim=replace(command.claim, value=replace(command.claim.value, value="lively")))
    profile.proofs[profile.owner, profile.app._write_access(different)] = proof
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, different)
    assert profile.rows("SELECT consumed FROM challenges") == [(0,)]
    result = profile.app.execute(profile.owner, command)
    assert profile.use(profile.reopen()).execute(profile.owner, command) == result
    assert profile.rows("SELECT consumed FROM challenges") == [(1,)]
    assert profile.rows("SELECT status FROM claims") == [("succeeded",)]
    assert profile.rows("SELECT correlation FROM outbox") == [(result.correlation,)]
    assert profile.rows("SELECT reference FROM journal WHERE kind='ontology.mutation.committed'") == [(result.correlation,)]
    assert profile.rows("SELECT count(*) FROM ontology_canonical_audit") == [(1,)]
    request = profile.prepare_read()
    assert profile.app.query(profile.owner, request).claims[0].ref == command.claim.ref
    references = profile.rows("SELECT reference FROM journal WHERE kind='ontology.read.authorized'")
    assert len(references) == 1
    assert references[0] in profile.rows("SELECT correlation FROM audit_intents")


def test_confirmation_is_bound_to_receipt_and_never_reused_for_another_request(profile):
    original = profile.draft()
    first = profile.prepare_write(original)
    other = profile.draft("synthetic-other")
    second = profile.prepare_write(other)
    profile.proofs[profile.owner, profile.app._write_access(other)] = replace(second, confirmation=first.confirmation)
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, other)
    assert profile.rows("SELECT consumed FROM challenges ORDER BY consumed") == [(0,), (0,)]
    profile.app.execute(profile.owner, original)
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, replace(original, request_id="new-request"))
    assert profile.rows("SELECT count(*) FROM outbox") == [(1,)]


def test_correction_race_consumes_only_the_winning_confirmation(profile):
    original = profile.draft()
    profile.prepare_write(original)
    profile.app.execute(profile.owner, original)
    candidates = [
        profile.draft(revision=1, prior=original.claim.ref, request_id=f"candidate-{index}", value="lively")
        for index in (1, 2)
    ]
    for candidate in candidates:
        profile.prepare_write(candidate)
    barrier = Barrier(2)

    def commit(command):
        barrier.wait()
        try:
            return profile.use(profile.reopen()).execute(profile.owner, command)
        except Restricted:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(commit, candidates))
    assert sum(result is not None for result in outcomes) == 1
    assert profile.rows("SELECT revision FROM partitions") == [(2,)]
    assert profile.rows("SELECT consumed FROM challenges ORDER BY consumed") == [(0,), (1,), (1,)]
    assert profile.rows("SELECT count(*) FROM outbox") == [(2,)]


def test_concurrent_withdrawal_and_protected_mutation_follow_lock_order(profile):
    command = profile.draft()
    proof = profile.prepare_write(command)
    barrier = Barrier(2)

    def mutate():
        barrier.wait()
        try:
            return profile.app.execute(profile.owner, command)
        except Restricted:
            return None

    def withdraw():
        barrier.wait()
        return profile.withdraw(proof.receipt)

    with ThreadPoolExecutor(max_workers=2) as executor:
        write = executor.submit(mutate)
        revoked = executor.submit(withdraw)
        assert revoked.result()
        completed = write.result() is not None
    assert profile.rows("SELECT count(*) FROM outbox") == [(int(completed),)]
    assert profile.rows("SELECT consumed FROM challenges") == [(int(completed),)]
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, command)


def test_canonical_audit_failure_rolls_back_evidence_claim_and_ontology_rows(profile, monkeypatch):
    command = profile.draft()
    profile.prepare_write(command)
    prior_witness = profile.witness.state
    append = profile.canonical._append

    def reject(db, actor, kind, reference):
        if kind == "ontology.mutation.committed":
            raise sqlite3.OperationalError("synthetic canonical journal failure")
        return append(db, actor, kind, reference)

    with monkeypatch.context() as patch:
        patch.setattr(profile.canonical, "_append", reject)
        with pytest.raises(Restricted):
            profile.app.execute(profile.owner, command)
    assert profile.rows("SELECT consumed FROM challenges") == [(0,)]
    for table in ("records", "claims", "outbox", "requests", "ontology_canonical_audit", "audit_intents"):
        assert profile.rows(f"SELECT count(*) FROM {table}") == [(0,)]
    assert profile.witness.state == prior_witness
    assert profile.app.execute(profile.owner, command).correlation


def test_interruption_before_sql_commit_leaves_no_fabricated_witness_candidate(profile):
    command = profile.draft()
    profile.prepare_write(command)
    profile.witness.on_prepare = lambda: setattr(profile, "time", profile.time + 121)
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, command)
    profile.witness.on_prepare = None
    assert profile.witness.state.prepared is not None
    assert profile.rows("SELECT consumed FROM challenges") == [(0,)]
    assert profile.rows("SELECT count(*) FROM outbox") == [(0,)]
    with pytest.raises(OSError):
        profile.reopen().recover_synthetic()
    assert profile.withdraw(profile.basis)


def test_sql_commit_survives_witness_interruption_with_one_exact_retry(profile):
    command = profile.draft()
    profile.prepare_write(command)
    profile.witness.block_finalize = True
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, command)
    assert profile.witness.state.prepared is not None
    assert profile.rows("SELECT consumed FROM challenges") == [(1,)]
    assert profile.rows("SELECT count(*) FROM claims") == [(1,)]
    profile.witness.block_finalize = False
    reopened = profile.reopen()
    reopened.recover_synthetic()
    assert profile.witness.state.prepared is None
    result = profile.use(reopened).execute(profile.owner, command)
    assert profile.rows("SELECT correlation FROM outbox") == [(result.correlation,)]
    assert profile.rows("SELECT count(*) FROM ontology_canonical_audit") == [(1,)]


def test_read_is_withheld_if_consent_expires_during_witness_finalization(profile):
    command = profile.draft()
    profile.prepare_write(command)
    profile.app.execute(profile.owner, command)
    request = profile.prepare_read()
    profile.witness.on_finalize = lambda: setattr(profile, "time", profile.time + 120)
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    assert len(profile.rows("SELECT id FROM journal WHERE kind='ontology.read.authorized'")) == 1
    refs = profile.rows("SELECT reference FROM journal WHERE kind IN ('ontology.read.authorized', 'ontology.read.withheld')")
    assert len(refs) == 2 and refs[0] == refs[1]
    assert profile.rows("SELECT count(*) FROM outbox") == [(1,)]


def test_restored_database_generation_refuses_even_with_a_valid_key(profile):
    command = profile.draft()
    profile.prepare_write(command)
    old = profile.path.read_bytes()
    profile.app.execute(profile.owner, command)
    profile.path.write_bytes(old)
    with pytest.raises(Restricted):
        profile.use(profile.reopen()).execute(profile.owner, command)
    assert profile.witness.state.prepared is None
    assert profile.rows("SELECT count(*) FROM outbox") == [(0,)]


def test_witness_outage_does_not_block_canonical_privacy_or_system_revocation(profile):
    command = profile.draft()
    profile.prepare_write(command)
    profile.app.execute(profile.owner, command)
    request = profile.prepare_read()
    profile.witness.available = False
    with pytest.raises(Restricted):
        profile.app.query(profile.owner, request)
    assert profile.withdraw(profile.basis)
    result = submit_owner_transition(profile.owner, "synthetic-system-revoke", "revoke_consent", {}, profile.system_receipt)
    assert result == {"current_state": "REVOKED"}
    assert any(entry["kind"] == "consent.withdraw" for entry in profile.canonical.audit(profile.owner))
    profile.witness.available = True
    with pytest.raises(Restricted):
        profile.use(profile.reopen()).query(profile.owner, request)
    assert profile.rows("SELECT count(*) FROM outbox") == [(1,)]


def test_suppression_has_its_own_confirmation_and_no_operational_claim(profile):
    command = profile.draft()
    profile.prepare_write(command)
    profile.app.execute(profile.owner, command)
    request = profile.prepare_read(query(recorded_at=at(2)))
    assert profile.app.query(profile.owner, request).claims
    intent = Suppression(PARTITION, "synthetic-review", "synthetic-cut", 1, command.evidence[0].ref)
    access = profile.app._suppression_access(intent)
    with pytest.raises(PermissionError):
        profile.prepare(access, revision=1)
    profile.prepare(access, revision=1, eligible=(intent.target,))
    result = profile.app.suppress(profile.owner, intent)
    assert profile.app.suppress(profile.owner, intent) == result
    assert profile.app.query(profile.owner, request).claims == ()
    assert profile.rows("SELECT count(*) FROM claims") == [(1,)]
    assert profile.rows("SELECT revision, frontier FROM partitions") == [(2, 1)]
    assert profile.rows("SELECT count(*) FROM records") == [(2,)]


def test_prepared_witness_does_not_finalize_from_a_restored_parent(profile):
    command = profile.draft()
    proof = profile.prepare_write(command)
    parent = profile.path.read_bytes()
    profile.witness.block_finalize = True
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, command)
    profile.path.write_bytes(parent)
    profile.witness.block_finalize = False
    with pytest.raises(OSError):
        profile.reopen().recover_synthetic()
    assert profile.witness.state.prepared is not None
    assert profile.rows("SELECT consumed FROM challenges") == [(0,)]
    assert profile.withdraw(proof.receipt)


def test_witness_prepare_must_be_observable_before_sql_commit(profile, monkeypatch):
    command = profile.draft()
    profile.prepare_write(command)
    monkeypatch.setattr(profile.witness, "prepare", lambda _: None)
    with pytest.raises(Restricted):
        profile.app.execute(profile.owner, command)
    assert profile.rows("SELECT count(*) FROM claims") == [(0,)]
    assert profile.rows("SELECT consumed FROM challenges") == [(0,)]
    assert profile.rows("SELECT count(*) FROM records") == [(0,)]
