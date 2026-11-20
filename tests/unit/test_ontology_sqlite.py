"""Synthetic persistence tests for the unwired SQLite ontology adapter."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from multiprocessing import get_context
import os
import sqlite3

import pytest

from jarvos.application.ontology.ports import Access, Operation, ReplayDisposition
from jarvos.application.ontology.use_cases import Command, OntologyApplication, Query, Restricted, Suppression
from jarvos.domain.ontology import (
    Assessment, ClaimRevision, Context, DataControls, Derivation, Entity, EntityRef, EvidenceLink,
    EvidenceVersion, History, Literal, Partition, Recorded, SourceRef, TimeBoundary, ValidTime, VersionRef,
)
from jarvos.infrastructure.storage.ontology_sqlite import SQLiteOntology
from tests.helpers.ontology_simulation import OWNER, PURPOSE, REPLAYER, Simulation


def at(day):
    return datetime(2040, 1, day, tzinfo=timezone.utc)


PARTITION = Partition("synthetic-owner", "synthetic-vault-context")
CONTEXT = Context(PARTITION, "work")
PERSON = Entity(EntityRef(PARTITION, "synthetic-record-subject"), "person")
DRAFT = Recorded(at(1), 1)
KEY = bytes(range(32))
FINGERPRINT_KEY = b"p" * 32


def proposal(identifier, *, partition=PARTITION, subject=PERSON.ref, inputs=(), value="quiet", version=1, until=None):
    origin = "inferred" if inputs else "declared"
    controls = DataControls(
        ("synthetic-basis",), (PURPOSE,), ("synthetic-scope",), "synthetic-retention", until or at(25), "local",
    )
    evidence = EvidenceVersion(
        VersionRef(partition, "evidence", "private-evidence-" + identifier + "-" + str(version), 1), DRAFT, origin,
        None if inputs else SourceRef("synthetic-private-source", identifier, "1", None, "unknown", "verified"),
        None if inputs else "synthetic-owner",
        Derivation("synthetic-rule", "1", inputs, ("synthetic-limited",)) if inputs else None,
        controls,
    )
    claim = ClaimRevision(
        VersionRef(partition, "claim", identifier, version), subject, "prefers_environment", 1,
        Literal("environment", value), (("activity", Literal("activity", "writing")),),
        "affirm", origin, (EvidenceLink(evidence.ref, "supports", True),),
        ValidTime("interval", TimeBoundary.exact(at(1)), TimeBoundary.exact(at(20))),
        DRAFT, Assessment("low", ("synthetic-limited",)), controls,
    )
    return claim, evidence


class Harness:
    def __init__(self, root):
        self.path = root / "ontology.sqlite3"
        self.key = KEY
        self.governor = Simulation(History(CONTEXT, (PERSON,)), at(2))
        self.governor.resources.add(PERSON.ref)
        self.store = SQLiteOntology.create(self.path, self.provide_key, clock=self.clock)
        with self.store.transaction():
            self.store.initialize_synthetic(CONTEXT, (PERSON,))

    def provide_key(self):
        if self.key is None:
            raise FileNotFoundError("synthetic key missing")
        return self.key

    def clock(self):
        return self.governor.now

    def reopen(self):
        return SQLiteOntology(self.path, self.provide_key, clock=self.clock)

    def app(self, store=None, *, read=None, serialization=None):
        store = store if store is not None else self.store
        return OntologyApplication(
            self.governor, serialization or self.coordinated(store), read or store, store, store, store,
            clock=self.clock, fingerprint_key=FINGERPRINT_KEY,
        )

    def coordinated(self, store):
        governor = self.governor

        class Coordinated:
            @contextmanager
            def transaction(self):
                with governor.transaction(), store.transaction():
                    yield

        return Coordinated()

    def command(self, identifier, revision, *, operation=Operation.RECORD, head=None, **kwargs):
        claim, evidence = proposal(identifier, **kwargs)
        self.governor.resources.update((claim.ref, evidence.ref))
        return Command(
            operation, claim.ref.partition, PURPOSE, "write-" + evidence.ref.record_id,
            revision, head, claim, (evidence,),
        )

    def rows(self, sql, parameters=()):
        with sqlite3.connect(self.path) as db:
            return db.execute(sql, parameters).fetchall()

    def events(self, store=None):
        store = store if store is not None else self.store
        ids = self.rows("SELECT id FROM outbox ORDER BY sequence")
        grant = self.governor.authorize(REPLAYER, Access(Operation.REPLAY, PARTITION, PURPOSE, (), "synthetic-review"))
        with store.transaction():
            return tuple(store.read_committed(grant, event_id) for (event_id,) in ids)


@pytest.fixture
def vault(tmp_path):
    directory = tmp_path / "isolated"
    directory.mkdir(mode=0o700)
    return Harness(directory)


def query(**changes):
    return replace(Query(PARTITION, PURPOSE, (PERSON.ref,), at(4)), **changes)


def test_ciphertext_indexes_and_missing_or_wrong_key_fail_closed(vault):
    draft = vault.command("private-claim-first", 0)
    vault.app().execute(OWNER, draft)
    payload = vault.path.read_bytes()
    for prohibited in (
        b"private-claim-first", b"private-evidence-first", b"synthetic-vault-context",
        b"synthetic-private-source", b"prefers_environment", b"quiet", b"synthetic-owner",
        b"synthetic-record-subject",
    ):
        assert prohibited not in payload
    assert vault.path.stat().st_mode & 0o077 == 0
    for missing_or_wrong in (None, b"x" * 32, b"short"):
        vault.key = missing_or_wrong
        with pytest.raises(Restricted):
            vault.app(vault.reopen()).query(OWNER, query())
    vault.key = KEY
    assert vault.app(vault.reopen()).query(OWNER, query()).claims[0].ref == draft.claim.ref
    assert vault.rows("SELECT count(*) FROM audit_intents") == [(2,)]


def test_concurrent_correction_guard_allows_one_commit_and_historical_read(vault):
    original = vault.command("synthetic-original", 0)
    vault.app().execute(OWNER, original)
    vault.governor.now = at(3)
    primary = vault.command("synthetic-original", 1, operation=Operation.CORRECT,
                            head=original.claim.ref, version=2, value="lively")
    alternatives = (primary, replace(primary, request_id="different-request"))

    def try_correct(command):
        try:
            # Independent writer connections exercise SQLite's transaction and revision pin.
            connection = vault.reopen()
            return vault.app(connection, serialization=connection).execute(OWNER, command)
        except Restricted:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = tuple(executor.map(try_correct, alternatives))
    assert sum(result is not None for result in outcomes) == 1
    assert vault.rows("SELECT revision FROM partitions") == [(2,)]
    assert vault.rows("SELECT count(*) FROM dispositions") == [(1,)]
    assert vault.rows("SELECT count(*) FROM links") == [(2,)]
    assert vault.rows("SELECT count(*) FROM outbox") == [(2,)]
    assert vault.app().query(OWNER, query(recorded_at=at(2))).claims[0].ref == original.claim.ref
    assert vault.app().query(OWNER, query()).claims[0].ref == primary.claim.ref


def test_interrupted_transaction_rolls_back_records_links_audit_and_outbox(vault, monkeypatch):
    command = vault.command("synthetic-interrupted", 0)

    def interrupt(*args):
        raise KeyboardInterrupt()

    with monkeypatch.context() as fault:
        fault.setattr(vault.store, "_finish", interrupt)
        with pytest.raises(KeyboardInterrupt):
            vault.app().execute(OWNER, command)
    for table in ("records", "links", "audit_intents", "requests", "outbox"):
        assert vault.rows(f"SELECT count(*) FROM {table}") == [(0,)]
    assert vault.rows("SELECT revision, frontier FROM partitions") == [(0, 0)]
    assert vault.app(vault.reopen()).execute(OWNER, command).correlation


def test_process_exit_before_commit_recovers_from_sqlite_journal(vault):
    command = vault.command("synthetic-crash", 0)

    def run():
        store = vault.reopen()
        finish = store._finish

        def exit_after_outbox(*args):
            finish(*args)
            os._exit(86)

        store._finish = exit_after_outbox
        vault.app(store).execute(OWNER, command)

    child = get_context("fork").Process(target=run)
    child.start()
    try:
        child.join(10)
        assert child.exitcode == 86
    finally:
        if child.is_alive():
            child.terminate()
            child.join()
        child.close()
    assert vault.path.with_name(vault.path.name + "-journal").is_file()
    result = vault.app(vault.reopen()).execute(OWNER, command)
    assert vault.events()[0].correlation == result.correlation
    assert vault.rows("SELECT count(*) FROM audit_intents") == [(1,)]


def test_lost_commit_response_retries_exact_request_after_restart(vault):
    command = vault.command("synthetic-retry", 0)

    class LostResponse:
        @contextmanager
        def transaction(self):
            with vault.coordinated(vault.store).transaction():
                yield
            raise OSError("synthetic response interruption after commit")

    with pytest.raises(Restricted):
        vault.app(serialization=LostResponse()).execute(OWNER, command)
    event, = vault.events(vault.reopen())
    app = vault.app(vault.reopen())
    assert app.execute(OWNER, command).correlation == event.correlation
    with pytest.raises(Restricted):
        app.execute(OWNER, replace(command, claim=replace(command.claim, value=Literal("environment", "lively"))))
    assert vault.rows("SELECT count(*) FROM requests") == [(1,)]
    assert vault.rows("SELECT count(*) FROM audit_intents") == [(1,)]
    assert vault.rows("SELECT count(*) FROM outbox") == [(1,)]


def test_audit_persistence_failure_rolls_back_mutation_suppression_and_read(vault):
    command = vault.command("synthetic-audit", 0)
    with sqlite3.connect(vault.path) as db:
        db.execute("""CREATE TRIGGER audit_failure BEFORE INSERT ON audit_intents
            BEGIN SELECT RAISE(ABORT, 'synthetic failed append'); END""")
    with pytest.raises(Restricted):
        vault.app().execute(OWNER, command)
    assert vault.rows("SELECT count(*) FROM records") == [(0,)]
    with sqlite3.connect(vault.path) as db:
        db.execute("DROP TRIGGER audit_failure")
    vault.app().execute(OWNER, command)
    with sqlite3.connect(vault.path) as db:
        db.execute("""CREATE TRIGGER audit_failure BEFORE INSERT ON audit_intents
            BEGIN SELECT RAISE(ABORT, 'synthetic failed append'); END""")
    with pytest.raises(Restricted):
        vault.app().query(OWNER, query(limit=1))
    with pytest.raises(Restricted):
        vault.app().suppress(OWNER, Suppression(PARTITION, PURPOSE, "suppression", 1, command.claim.ref))
    assert vault.rows("SELECT revision, frontier FROM partitions") == [(1, 0)]
    for table in ("tombstones", "cursors"):
        assert vault.rows(f"SELECT count(*) FROM {table}") == [(0,)]
    assert len(vault.events()) == 1


def test_current_consent_and_retention_apply_after_reopen(vault):
    draft = vault.command("synthetic-current", 0, until=at(12))
    vault.app().execute(OWNER, draft)
    app = vault.app(vault.reopen())
    assert app.query(OWNER, query(recorded_at=at(2))).claims
    vault.governor.basis_expiries["synthetic-basis"] = at(6)
    vault.governor.now = at(6)
    assert not app.query(OWNER, query(recorded_at=at(2))).claims
    del vault.governor.basis_expiries["synthetic-basis"]
    vault.governor.now = at(12)
    assert not app.query(OWNER, query(recorded_at=at(2))).claims
    vault.governor.now = at(10)
    vault.governor.withdraw("synthetic-basis")
    assert not vault.app(vault.reopen()).query(OWNER, query(recorded_at=at(2))).claims


def test_transitive_tombstone_is_version_bound_and_persists_through_restart(vault):
    first = vault.command("synthetic-source", 0)
    vault.app().execute(OWNER, first)
    second = vault.command("synthetic-inference", 1, inputs=(first.claim.ref,))
    vault.app().execute(OWNER, second)
    third = vault.command("synthetic-deeper-inference", 2, inputs=(second.claim.ref,))
    vault.app().execute(OWNER, third)
    standalone = vault.command("synthetic-independent", 3)
    vault.app().execute(OWNER, standalone)
    assert vault.rows("SELECT count(*) FROM links") == [(6,)]
    intent = Suppression(PARTITION, PURPOSE, "synthetic-cut", 4, first.evidence[0].ref)
    result = vault.app().suppress(OWNER, intent)
    app = vault.app(vault.reopen())
    assert app.suppress(OWNER, intent) == result
    assert [row.ref for row in app.query(OWNER, query(recorded_at=at(2))).claims] == [standalone.claim.ref]
    assert vault.rows("SELECT revision, frontier FROM partitions") == [(5, 1)]
    assert len(vault.rows("SELECT * FROM tombstones")) == 1


def test_stale_backup_recovery_reapplies_live_frontier_and_consent(vault):
    dependency = vault.command("synthetic-source", 0)
    vault.app().execute(OWNER, dependency)
    derived = vault.command("synthetic-dependent", 1, inputs=(dependency.claim.ref,))
    vault.app().execute(OWNER, derived)
    survivor = vault.command("synthetic-survivor", 2)
    vault.app().execute(OWNER, survivor)
    backup = vault.path.with_name("detached.sqlite3")
    vault.store.backup(backup)
    before = backup.read_bytes()
    with sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True) as detached:
        for table in ("outbox", "audit_intents", "requests", "checkpoints"):
            assert detached.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
    live = vault.reopen()
    historical = vault.app(live, read=live.recovery_reader(backup))
    old_page = historical.query(OWNER, query(limit=1))
    assert old_page.next_cursor
    vault.app().suppress(OWNER, Suppression(PARTITION, PURPOSE, "suppress-after-backup", 3, dependency.claim.ref))
    with pytest.raises(Restricted):
        historical.query(OWNER, query(limit=1, cursor=old_page.next_cursor))
    assert [row.ref for row in historical.query(OWNER, query(recorded_at=at(2))).claims] == [survivor.claim.ref]
    vault.governor.withdraw("synthetic-basis")
    assert historical.query(OWNER, query(recorded_at=at(2))).claims == ()
    with pytest.raises(Restricted):
        vault.app(SQLiteOntology(backup, vault.provide_key, clock=vault.clock)).query(OWNER, query())
    assert backup.read_bytes() == before
    with sqlite3.connect(vault.path) as db:
        db.execute("DELETE FROM tombstones")
    with pytest.raises(Restricted):
        historical.query(OWNER, query())


def test_backup_refuses_different_dataset_and_unavailable_current_frontier(vault):
    vault.app().execute(OWNER, vault.command("synthetic-local", 0))
    backup = vault.path.with_name("detached.sqlite3")
    vault.store.backup(backup)
    foreign = SQLiteOntology.create(vault.path.with_name("foreign.sqlite3"), vault.provide_key, clock=vault.clock)
    with pytest.raises(OSError):
        foreign.recovery_reader(backup)
    reader = vault.store.recovery_reader(backup)
    vault.path.rename(vault.path.with_name("offline.sqlite3"))
    with pytest.raises(Restricted):
        vault.app(read=reader).query(OWNER, query())


def test_checkpoint_replay_survives_restart_without_repeating_audit_or_outbox(vault):
    first = vault.command("synthetic-first", 0)
    vault.app().execute(OWNER, first)
    vault.app().execute(OWNER, vault.command("synthetic-second", 1))
    left, right = vault.events()
    with pytest.raises(Restricted):
        vault.app().replay(REPLAYER, right, purpose=PURPOSE)
    vault.app().replay(REPLAYER, left, purpose=PURPOSE)
    app = vault.app(vault.reopen())
    with pytest.raises(Restricted):
        app.replay(REPLAYER, replace(left, correlation="synthetic-forged"), purpose=PURPOSE)
    app.replay(REPLAYER, left, purpose=PURPOSE)
    app.replay(REPLAYER, right, purpose=PURPOSE)
    app.suppress(OWNER, Suppression(PARTITION, PURPOSE, "cut-first", 2, first.claim.ref))
    app.replay(REPLAYER, left, purpose=PURPOSE)
    app.replay(REPLAYER, vault.events()[-1], purpose=PURPOSE)
    assert vault.rows("SELECT count(*) FROM audit_intents") == [(3,)]
    assert vault.rows("SELECT count(*) FROM outbox") == [(3,)]
    with vault.store.transaction():
        session = vault.store._session
        rows = session.db.execute("SELECT * FROM checkpoints ORDER BY sequence").fetchall()
        values = [session.unseal("checkpoints", (row["partition"], row["consumer"], row["sequence"]), row["payload"])
                  for row in rows]
    assert [disposition for _, disposition in values] == [
        ReplayDisposition.WITHHELD, ReplayDisposition.VISIBLE, ReplayDisposition.WITHHELD,
    ]


def test_cross_context_and_cursor_isolation(vault):
    home = Partition(PARTITION.owner_id, "synthetic-home")
    home_person = Entity(EntityRef(home, PERSON.ref.entity_id), "person")
    with vault.store.transaction():
        vault.store.initialize_synthetic(Context(home, "home"), (home_person,))
    vault.governor.resources.add(home_person.ref)
    vault.app().execute(OWNER, vault.command("synthetic-shared-id", 0))
    vault.app().execute(OWNER, vault.command("synthetic-second", 1))
    cursor = vault.app().query(OWNER, query(limit=1)).next_cursor
    home_query = Query(home, PURPOSE, (home_person.ref,), at(4), limit=1)
    with pytest.raises(Restricted):
        vault.app().query(OWNER, home_query)
    vault.governor.actors[OWNER] = ("synthetic-owner", home)
    home_record = vault.command("synthetic-shared-id", 0, partition=home, subject=home_person.ref, value="lively")
    vault.app().execute(OWNER, home_record)
    assert [row.ref for row in vault.app().query(OWNER, home_query).claims] == [home_record.claim.ref]
    with pytest.raises(Restricted):
        vault.app().query(OWNER, replace(home_query, cursor=cursor))
    assert vault.rows("SELECT revision FROM partitions ORDER BY revision") == [(1,), (2,)]


def test_ciphertext_relocation_refuses_without_new_read_audit(vault):
    vault.app().execute(OWNER, vault.command("synthetic-relocation-a", 0))
    vault.app().execute(OWNER, vault.command("synthetic-relocation-b", 1))
    with sqlite3.connect(vault.path) as db:
        left, right = db.execute("SELECT id, payload FROM records ORDER BY sequence LIMIT 2").fetchall()
        db.execute("UPDATE records SET payload=? WHERE id=?", (right[1], left[0]))
        db.execute("UPDATE records SET payload=? WHERE id=?", (left[1], right[0]))
    with pytest.raises(Restricted):
        vault.app(vault.reopen()).query(OWNER, query())
    assert vault.rows("SELECT count(*) FROM audit_intents") == [(2,)]


def test_authority_change_between_snapshot_and_release_refuses(vault, monkeypatch):
    command = vault.command("synthetic-revocation-race", 0)
    vault.app().execute(OWNER, command)
    snapshot = vault.store.snapshot

    def revoke_after_capture(grant):
        result = snapshot(grant)
        vault.governor.withdraw("synthetic-basis")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(vault.store, "snapshot", revoke_after_capture)
        with pytest.raises(Restricted):
            vault.app().query(OWNER, query())
    assert vault.rows("SELECT count(*) FROM audit_intents") == [(1,)]
    assert vault.app(vault.reopen()).query(OWNER, query()).claims == ()


def test_interrupted_checkpoint_does_not_advance_stream(vault, monkeypatch):
    vault.app().execute(OWNER, vault.command("synthetic-event", 0))
    event, = vault.events()
    checkpoint = vault.store.checkpoint

    def interrupt(*args):
        checkpoint(*args)
        raise OSError("synthetic failure after writing checkpoint")

    with monkeypatch.context() as patch:
        patch.setattr(vault.store, "checkpoint", interrupt)
        with pytest.raises(Restricted):
            vault.app().replay(REPLAYER, event, purpose=PURPOSE)
    assert vault.rows("SELECT count(*) FROM checkpoints") == [(0,)]
    vault.app(vault.reopen()).replay(REPLAYER, event, purpose=PURPOSE)
    assert vault.rows("SELECT count(*) FROM checkpoints") == [(1,)]
    assert vault.rows("SELECT count(*) FROM outbox") == [(1,)]
