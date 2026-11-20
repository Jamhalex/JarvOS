"""Synthetic disposition and cleanup tests using temporary witnessed stores."""

from dataclasses import replace
from hashlib import sha256
import sqlite3

import pytest

from jarvos.application.ontology.ports import Operation
from jarvos.application.ontology.use_cases import Command, Restricted, Suppression
from jarvos.infrastructure.storage.ontology_privacy import Disposition, Eligibility, SyntheticPrivacy
from tests.unit.test_ontology_key_custody import custody, rotate, seed
from tests.unit.test_ontology_sqlite import PARTITION, at, proposal, query


APPROVAL = {"declared": True, "confirmed": True}


class Scratch:
    def __init__(self):
        self.bytes = {}
        self.proofs = {}
        self.applied = 0
        self.interrupt = False
        self.verified = True

    def apply(self, copy, outcome, attempt):
        if attempt not in self.proofs:
            if sha256(self.bytes[copy.name]).hexdigest() != copy.byte_digest:
                raise PermissionError("Unexpected synthetic bytes")
            if outcome is Disposition.ERASED:
                del self.bytes[copy.name]
            else:
                self.bytes[copy.name] = b"synthetic-nonidentifying-sentinel"
            self.applied += 1
            self.proofs[attempt] = (copy, outcome)
        if self.interrupt:
            raise OSError("Synthetic interruption after applying cleanup")
        return attempt

    def verify(self, copy, outcome, attempt, proof):
        expected = None if outcome is Disposition.ERASED else b"synthetic-nonidentifying-sentinel"
        return (self.verified and proof == attempt and self.proofs.get(attempt) == (copy, outcome)
                and self.bytes.get(copy.name) == expected)


@pytest.fixture
def privacy(custody):
    profile, _ = custody
    proofs = {}
    scratch = Scratch()
    ledger = SyntheticPrivacy(profile.coordinator, proofs.get, scratch)
    return profile, ledger, proofs, scratch


def allow(proofs, *targets):
    for ref in targets:
        proofs[ref] = Eligibility(ref, ref.partition.owner_id, "verified-synthetic-ownership", True)


def suppress(profile, target, revision=1):
    intent = Suppression(PARTITION, "synthetic-review", "withdraw-synthetic", revision, target)
    access = profile.app._suppression_access(intent)
    profile.prepare(access, revision=revision, eligible=(target,))
    profile.app.suppress(profile.owner, intent)


def register(profile, ledger, scratch, target):
    with profile.coordinator.transaction():
        session = profile.coordinator.ontology._session
        row = session.db.execute("SELECT payload FROM records WHERE id=?", (session.index("record", target),)).fetchone()
        scratch.bytes["scratch-copy"] = row[0]
    return ledger.register_copy(profile.owner, "scratch-copy", target, **APPROVAL)


def begin(profile, ledger, target, outcome=Disposition.ERASED):
    return ledger.begin(profile.owner, "exact-cleanup", target, outcome, at(19), **APPROVAL)


@pytest.mark.parametrize("outcome", [Disposition.ERASED, Disposition.ANONYMIZED])
def test_distinct_copy_outcomes_never_mark_retained_dataset_complete(privacy, outcome):
    profile, ledger, proofs, scratch = privacy
    command, read = seed(profile)
    target = command.evidence[0].ref
    allow(proofs, target, command.claim.ref)
    copy = register(profile, ledger, scratch, target)
    suppress(profile, target)
    assert ledger.report(profile.owner, target).disposition is Disposition.SUPPRESSED
    job = begin(profile, ledger, target, outcome)
    assert begin(profile, ledger, target, outcome) == job
    assert ledger.step(profile.owner, PARTITION, job, copy.name) is outcome
    assert ledger.step(profile.owner, PARTITION, job, copy.name) is outcome
    report = ledger.report(profile.owner, target, job)
    assert report.disposition is Disposition.PENDING
    assert report.copies == ((copy.name, outcome),)
    assert "canonical_ciphertext_retained" in report.blockers
    assert "key_retirement_unverified" in report.blockers
    assert profile.rows("SELECT count(*) FROM records") == [(2,)]
    assert profile.app.query(profile.owner, read).claims == ()
    assert scratch.applied == 1


def test_missing_ownership_and_changed_holds_refuse_cleanup(privacy):
    profile, ledger, proofs, scratch = privacy
    command, read = seed(profile)
    target = command.claim.ref
    allow(proofs, target)
    register(profile, ledger, scratch, target)
    suppress(profile, target)
    proof = proofs.pop(target)
    with pytest.raises(PermissionError):
        begin(profile, ledger, target)
    proofs[target] = replace(proof, holds=("synthetic-hold",))
    job = begin(profile, ledger, target)
    assert "authorized_hold" in ledger.report(profile.owner, target, job).blockers
    with pytest.raises(PermissionError, match="hold"):
        ledger.step(profile.owner, PARTITION, job, "scratch-copy")
    assert not scratch.applied
    assert profile.app.query(profile.owner, read).claims == ()


def test_interrupted_progress_and_unverified_proof_recover_idempotently(privacy):
    profile, ledger, proofs, scratch = privacy
    command, _ = seed(profile)
    target = command.claim.ref
    allow(proofs, target)
    register(profile, ledger, scratch, target)
    suppress(profile, target)
    job = begin(profile, ledger, target)
    scratch.interrupt = True
    with pytest.raises(OSError):
        ledger.step(profile.owner, PARTITION, job, "scratch-copy")
    reopened = SyntheticPrivacy(profile.reopen(), proofs.get, scratch)
    assert reopened.report(profile.owner, target, job).copies == (("scratch-copy", Disposition.PENDING),)
    scratch.interrupt = False
    scratch.verified = False
    with pytest.raises(PermissionError):
        reopened.step(profile.owner, PARTITION, job, "scratch-copy")
    scratch.verified = True
    assert reopened.step(profile.owner, PARTITION, job, "scratch-copy") is Disposition.ERASED
    assert scratch.applied == 1
    assert profile.rows("SELECT count(*) FROM journal WHERE kind='ontology.privacy.cleanup_started'") == [(1,)]


def test_audit_failures_preserve_intent_and_verified_progress_boundaries(privacy, monkeypatch):
    profile, ledger, proofs, scratch = privacy
    command, _ = seed(profile)
    target = command.claim.ref
    allow(proofs, target)
    register(profile, ledger, scratch, target)
    suppress(profile, target)
    append = profile.canonical._append

    def fail(kind):
        def append_fault(db, actor, event, reference):
            if event == kind:
                raise sqlite3.OperationalError("Synthetic audit unavailable")
            return append(db, actor, event, reference)
        return append_fault

    with monkeypatch.context() as patch:
        patch.setattr(profile.canonical, "_append", fail("ontology.privacy.cleanup_pending"))
        with pytest.raises(OSError):
            begin(profile, ledger, target)
    assert profile.rows("SELECT count(*) FROM ontology_cleanup") == [(0,)]
    job = begin(profile, ledger, target)
    with monkeypatch.context() as patch:
        patch.setattr(profile.canonical, "_append", fail("ontology.privacy.cleanup_started"))
        with pytest.raises(OSError):
            ledger.step(profile.owner, PARTITION, job, "scratch-copy")
    assert not scratch.applied
    with monkeypatch.context() as patch:
        patch.setattr(profile.canonical, "_append", fail("ontology.privacy.copy_erased"))
        with pytest.raises(OSError):
            ledger.step(profile.owner, PARTITION, job, "scratch-copy")
    assert ledger.report(profile.owner, target, job).copies == (("scratch-copy", Disposition.PENDING),)
    assert ledger.step(profile.owner, PARTITION, job, "scratch-copy") is Disposition.ERASED
    assert scratch.applied == 1


def test_expired_versions_remain_withheld_and_cannot_register_new_copies(privacy):
    profile, ledger, proofs, _ = privacy
    command = profile.draft()
    claim, item = command.claim, command.evidence[0]
    claim = replace(claim, controls=replace(claim.controls, retain_until=at(2).replace(second=4)))
    item = replace(item, controls=claim.controls)
    command = replace(command, claim=claim, evidence=(item,))
    profile.prepare_write(command)
    profile.app.execute(profile.owner, command)
    request = profile.prepare_read(query(recorded_at=at(2)))
    assert profile.app.query(profile.owner, request).claims
    profile.time += 4
    assert profile.app.query(profile.owner, request).claims == ()
    target = claim.ref
    allow(proofs, target)
    with pytest.raises(PermissionError):
        ledger.register_copy(profile.owner, "late-copy", target, **APPROVAL)
    suppress(profile, target)
    assert ledger.report(profile.owner, target, begin(profile, ledger, target)).disposition is Disposition.PENDING


def test_transitive_inventory_backup_and_rotation_never_restore_visibility(privacy):
    profile, ledger, proofs, scratch = privacy
    original = profile.draft()
    profile.prepare_write(original)
    profile.app.execute(profile.owner, original)
    derived, evidence = proposal("dependent", inputs=(original.claim.ref,))
    controls = replace(derived.controls, basis_refs=("synthetic-basis",))
    derived, evidence = replace(derived, controls=controls), replace(evidence, controls=controls)
    profile.resources.update((derived.ref, evidence.ref))
    command = Command(Operation.RECORD, PARTITION, "synthetic-review", "infer", 1, claim=derived, evidence=(evidence,))
    profile.prepare_write(command)
    profile.app.execute(profile.owner, command)
    request = profile.prepare_read(query(recorded_at=at(2)))
    assert len(profile.app.query(profile.owner, request).claims) == 2
    target = original.evidence[0].ref
    allow(proofs, target, original.claim.ref, evidence.ref, derived.ref)
    register(profile, ledger, scratch, derived.ref)
    backup = profile.path.with_name("synthetic-copy.sqlite3")
    backup.write_bytes(profile.path.read_bytes())
    backup.chmod(0o600)
    ledger.register_backup(profile.owner, "generation-one", PARTITION, backup, **APPROVAL)
    suppress(profile, target, revision=2)
    job = begin(profile, ledger, target)
    assert rotate(profile) == 2
    reopened = SyntheticPrivacy(profile.reopen(), proofs.get, scratch)
    inventory = reopened.report(profile.owner, target, job).inventory
    assert set(inventory.targets) == {target, original.claim.ref, evidence.ref, derived.ref}
    assert len(inventory.indexes) == 3
    assert inventory.backups == ("generation-one",)
    assert inventory.key_generations == (1, 2)
    assert tuple(copy.target for copy in inventory.copies) == (derived.ref,)
    with pytest.raises(PermissionError):
        reopened.register_copy(profile.owner, "late-copy", derived.ref, **APPROVAL)
    assert profile.app.query(profile.owner, request).claims == ()
    profile.path.write_bytes(backup.read_bytes())
    with pytest.raises(Restricted):
        profile.use(profile.reopen()).query(profile.owner, request)


def test_hold_appearing_after_start_blocks_worker_and_preserves_exact_intent(privacy):
    profile, ledger, proofs, scratch = privacy
    command, _ = seed(profile)
    target = command.claim.ref
    allow(proofs, target)
    register(profile, ledger, scratch, target)
    suppress(profile, target)
    job = begin(profile, ledger, target)
    with pytest.raises(PermissionError):
        ledger.begin(profile.owner, "other-intent", target, Disposition.ANONYMIZED, at(19), **APPROVAL)
    proof = proofs[target]
    profile.witness.on_finalize = lambda: proofs.update({target: replace(proof, holds=("late-hold",))})
    with pytest.raises(PermissionError, match="hold"):
        ledger.step(profile.owner, PARTITION, job, "scratch-copy")
    assert scratch.applied == 0
    assert profile.rows("SELECT count(*) FROM ontology_cleanup_steps") == [(1,)]
    profile.witness.on_finalize = None
    proofs[target] = proof
    assert ledger.step(profile.owner, PARTITION, job, "scratch-copy") is Disposition.ERASED
    assert profile.rows("SELECT count(*) FROM journal WHERE kind='ontology.privacy.cleanup_started'") == [(1,)]


def test_restored_scratch_copy_invalidates_prior_completion_proof(privacy):
    profile, ledger, proofs, scratch = privacy
    command, _ = seed(profile)
    target = command.claim.ref
    allow(proofs, target)
    register(profile, ledger, scratch, target)
    stale = scratch.bytes["scratch-copy"]
    suppress(profile, target)
    job = begin(profile, ledger, target)
    assert ledger.step(profile.owner, PARTITION, job, "scratch-copy") is Disposition.ERASED
    scratch.bytes["scratch-copy"] = stale
    assert ledger.report(profile.owner, target, job).copies == (("scratch-copy", Disposition.PENDING),)
    with pytest.raises(PermissionError, match="proof"):
        ledger.step(profile.owner, PARTITION, job, "scratch-copy")
    assert scratch.applied == 1
