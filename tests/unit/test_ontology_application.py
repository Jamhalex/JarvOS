"""Synthetic exercise of the unwired Stage 2 application boundary."""

import ast
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from jarvos.application import ontology as application_package
from jarvos.application.ontology.ports import Actor, Operation, ReplayDisposition
from jarvos.application.ontology.use_cases import Command, OntologyApplication, Query, Restricted, Suppression
from jarvos.domain.ontology import (
    Assessment, ClaimRevision, Context, DataControls, Derivation, Entity, EntityRef, EvidenceLink,
    EvidenceVersion, History, Literal, Match, Partition, Recorded, SourceRef, TimeBoundary, ValidTime, VersionRef,
)
from tests.helpers.ontology_simulation import OTHER_SESSION, OWNER, PURPOSE, REPLAYER, Simulation


def at(day):
    return datetime(2038, 1, day, tzinfo=timezone.utc)


PARTITION = Partition("synthetic-owner", "synthetic-work")
PERSON = Entity(EntityRef(PARTITION, "synthetic-person"), "person")
PROJECT = Entity(EntityRef(PARTITION, "synthetic-project"), "project")
CONTROLS = DataControls(("synthetic-basis",), (PURPOSE,), ("synthetic-scope",), "synthetic-rule", at(25), "local")
POSITION = Recorded(at(1), 1)


def source(identifier, *, origin="declared", inputs=(), controls=CONTROLS):
    return EvidenceVersion(
        VersionRef(PARTITION, "evidence", identifier, 1), POSITION, origin,
        None if origin == "inferred" else SourceRef(
            "synthetic-source", identifier, "1", None, "unknown", "verified",
        ),
        "synthetic-owner" if origin == "declared" else None,
        Derivation("synthetic-method", "1", inputs, ("limited",)) if origin == "inferred" else None,
        controls,
    )


def claim(identifier, item, *, value="quiet", version=1, origin="declared", extra=()):
    return ClaimRevision(
        VersionRef(PARTITION, "claim", identifier, version), PERSON.ref, "prefers_environment", 1,
        Literal("environment", value), (("activity", Literal("activity", "writing")),),
        "affirm", origin, (EvidenceLink(item.ref, "supports", True), *extra),
        ValidTime("interval", TimeBoundary.exact(at(1)), TimeBoundary.exact(at(20))), POSITION,
        Assessment("low", ("synthetic-limited",)), CONTROLS,
    )


@pytest.fixture
def scenario():
    sim = Simulation(History(Context(PARTITION, "work"), (PERSON, PROJECT)), at(2))
    sim.resources.update((PERSON.ref, PROJECT.ref))
    app = OntologyApplication(sim, sim, sim, sim, sim, sim, clock=lambda: sim.now, fingerprint_key=b"s" * 32)
    return sim, app


def record(sim, app, identifier, *, value="quiet", supporting=None, extra=(), other_evidence=(),
           origin="declared", item=None):
    supporting = supporting or source("e-" + identifier)
    item = item or claim(identifier, supporting, value=value, origin=origin, extra=extra)
    evidence = (supporting, *other_evidence)
    sim.resources.update((item.ref, *(entry.ref for entry in evidence)))
    command = Command(Operation.RECORD, PARTITION, PURPOSE, "request-" + identifier,
                      sim.snapshots[PARTITION].revision, claim=item, evidence=evidence)
    result = app.execute(OWNER, command)
    return command, result


def query(**kwargs):
    return replace(Query(PARTITION, PURPOSE, (PERSON.ref,), at(4)), **kwargs)


def test_authorization_precedes_store_and_denies_wrong_actor_state_and_purpose(scenario):
    sim, app = scenario
    unknown = Actor("synthetic-unverified")
    for actor, request in ((unknown, query()), (OWNER, query(purpose="other-purpose")), (REPLAYER, query())):
        sim.calls.clear()
        with pytest.raises(Restricted):
            app.query(actor, request)
        assert sim.calls == ["authorize"]
    sim.state = "REVOKED"
    with pytest.raises(Restricted):
        app.query(OWNER, query())
    assert sim.audit == []


def test_context_partition_refuses_cross_context_selectors_and_cursor_use(scenario):
    sim, app = scenario
    home = Partition(PARTITION.owner_id, "synthetic-home")
    home_person = Entity(EntityRef(home, PERSON.ref.entity_id), "person")
    sim.snapshots[home] = replace(sim.snapshots[PARTITION], history=History(Context(home, "home"), (home_person,)))
    sim.resources.add(home_person.ref)
    with pytest.raises(Restricted):
        app.query(OWNER, query(subjects=(PERSON.ref, home_person.ref)))
    with pytest.raises(Restricted):
        app.query(OWNER, query(partition=home, subjects=(home_person.ref,)))
    assert "snapshot" not in sim.calls
    record(sim, app, "synthetic-a")
    record(sim, app, "synthetic-b")
    page = app.query(OWNER, query(limit=1))
    assert page.next_cursor
    for actor, request in (
        (OTHER_SESSION, query(limit=1, cursor=page.next_cursor)),
        (OWNER, query(limit=2, cursor=page.next_cursor)),
        (OWNER, query(limit=1, cursor=page.next_cursor, valid_at=at(5))),
    ):
        with pytest.raises(Restricted):
            app.query(actor, request)


def test_hidden_conflicts_targets_and_evidence_leave_no_projection_metadata(scenario):
    sim, app = scenario
    optional = source("synthetic-hidden-optional", controls=replace(CONTROLS, basis_refs=("synthetic-optional",)))
    first, _ = record(
        sim, app, "synthetic-a", extra=(EvidenceLink(optional.ref, "challenges", False),), other_evidence=(optional,),
    )
    unsupported_conflict, _ = record(sim, app, "synthetic-b", value="lively")
    roster = source("synthetic-roster")
    membership = replace(
        claim("synthetic-membership", roster), predicate_key="member_of_project", qualifiers=(), value=PROJECT.ref,
    )
    record(sim, app, "synthetic-membership", supporting=roster, item=membership)
    sim.resources.remove(PROJECT.ref)
    sim.resources.remove(unsupported_conflict.evidence[0].ref)
    sim.bases.remove("synthetic-optional")
    page = app.query(OWNER, query(limit=1))
    [visible] = page.claims
    assert visible.ref == first.claim.ref
    assert visible.conflict is None
    assert page.next_cursor is None
    assert tuple(entry.ref for entry in visible.evidence) == (first.evidence[0].ref,)
    assert not any(hasattr(visible, key) for key in ("recorded", "assessment", "controls", "source"))
    assert "synthetic-hidden-optional" not in repr(page)
    sim.resources.update((unsupported_conflict.evidence[0].ref, PROJECT.ref))
    allowed = app.query(OWNER, query())
    assert [row.conflict for row in allowed.claims] == [Match.DEFINITE, Match.DEFINITE, None]
    assert allowed.claims[2].value == PROJECT


def test_pagination_pins_visible_order_and_ignores_hidden_edits(scenario):
    sim, app = scenario
    first, _ = record(sim, app, "synthetic-a")
    second, _ = record(sim, app, "synthetic-b")
    hidden, _ = record(sim, app, "synthetic-0", value="lively")
    sim.resources.remove(hidden.evidence[0].ref)
    page = app.query(OWNER, query(limit=1))
    assert tuple(item.ref for item in page.claims) == (first.claim.ref,)
    app.suppress(OWNER, Suppression(PARTITION, PURPOSE, "suppress-hidden", 3, hidden.claim.ref))
    continued = app.query(OWNER, query(limit=1, cursor=page.next_cursor))
    assert tuple(item.ref for item in continued.claims) == (second.claim.ref,)
    assert continued.next_cursor is None
    app.suppress(OWNER, Suppression(PARTITION, PURPOSE, "suppress-visible", 4, second.claim.ref))
    with pytest.raises(Restricted):
        app.query(OWNER, query(limit=1, cursor=page.next_cursor))


def test_write_idempotency_binds_content_and_rechecks_current_scope(scenario):
    sim, app = scenario
    command, result = record(sim, app, "synthetic-a")
    assert app.execute(OWNER, replace(command, claim=replace(command.claim, recorded=Recorded(at(8), 10)))) == result
    assert len(sim.events) == 1 and len(sim.audit) == 1
    with pytest.raises(Restricted):
        app.execute(OWNER, replace(command, claim=replace(command.claim, value=Literal("environment", "lively"))))
    sim.withdraw("synthetic-basis")
    with pytest.raises(Restricted):
        app.execute(OWNER, command)
    assert sim.snapshots[PARTITION].revision == 1


def test_correction_has_one_winner_and_history_retains_temporal_and_epistemic_status(scenario):
    sim, app = scenario
    original, _ = record(sim, app, "synthetic-a")
    sim.now = at(3)
    candidates = []
    for suffix in ("one", "two"):
        item = source("correction-" + suffix)
        updated = claim("synthetic-a", item, version=2, value="lively")
        sim.resources.update((item.ref, updated.ref))
        candidates.append(Command(Operation.CORRECT, PARTITION, PURPOSE, suffix, 1, original.claim.ref, updated, (item,)))

    def submit(command):
        try:
            return app.execute(OWNER, command)
        except Restricted:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(submit, candidates))
    assert sum(item is not None for item in results) == 1
    assert sim.snapshots[PARTITION].revision == 2 and len(sim.events) == 2
    prior = app.query(OWNER, query(recorded_at=at(2))).claims[0]
    current = app.query(OWNER, query()).claims[0]
    assert prior.ref.version == 1 and prior.value.value == "quiet"
    assert current.ref.version == 2 and current.value.value == "lively"
    assert current.origin == "declared" and current.confidence == "low" and current.applicability == Match.DEFINITE
    assert app.query(OWNER, query(valid_at=at(20))).claims == ()


def test_stale_revision_and_invalid_declared_actor_do_not_commit(scenario):
    sim, app = scenario
    original, _ = record(sim, app, "synthetic-a")
    item = replace(source("synthetic-forged-declaration"), attributed_actor_ref="synthetic-somebody-else")
    draft = claim("synthetic-b", item)
    sim.resources.update((item.ref, draft.ref))
    invalid = Command(Operation.RECORD, PARTITION, PURPOSE, "request-invalid", 1, claim=draft, evidence=(item,))
    for candidate in (invalid, replace(original, request_id="stale")):
        with pytest.raises(Restricted):
            app.execute(OWNER, candidate)
    assert len(sim.events) == 1


def test_withdrawal_and_exact_suppression_withhold_dependencies_even_in_history(scenario):
    sim, app = scenario
    original, _ = record(sim, app, "synthetic-source")
    derived = source("synthetic-rule-a", origin="inferred", inputs=(original.claim.ref,))
    inference, _ = record(sim, app, "synthetic-derived", origin="inferred", supporting=derived)
    second = source("synthetic-rule-b", origin="inferred", inputs=(inference.claim.ref,))
    record(sim, app, "synthetic-transitive", origin="inferred", supporting=second)
    assert len(app.query(OWNER, query(recorded_at=at(2))).claims) == 3
    sim.withdraw("synthetic-basis")
    assert app.query(OWNER, query(recorded_at=at(2))).claims == ()
    revision = sim.consent_revision
    sim.withdraw("synthetic-basis")
    assert sim.consent_revision == revision
    suppression = Suppression(PARTITION, PURPOSE, "synthetic-suppress", 3, original.evidence[0].ref)
    result = app.suppress(OWNER, suppression)
    assert app.suppress(OWNER, suppression) == result
    assert app.query(OWNER, query(recorded_at=at(2))).claims == ()
    assert sim.snapshots[PARTITION].privacy_revision == 1
    assert len(sim.events) == 4


@pytest.mark.parametrize("change", ["consent", "lifecycle", "policy", "privacy"])
def test_revision_changes_after_snapshot_fail_closed_at_release(scenario, change):
    sim, app = scenario
    record(sim, app, "synthetic-a")
    original_audit = tuple(sim.audit)

    def advance():
        if change == "privacy":
            current = sim.snapshots[PARTITION]
            sim.snapshots[PARTITION] = replace(current, revision=2, privacy_revision=1)
        else:
            name = change + "_revision"
            setattr(sim, name, getattr(sim, name) + 1)

    sim.after_snapshot = advance
    with pytest.raises(Restricted):
        app.query(OWNER, query())
    assert tuple(sim.audit) == original_audit and not sim.cursors


def test_protected_write_rechecks_revocation_after_snapshot(scenario):
    sim, app = scenario
    item = source("new-evidence")
    draft = claim("new-claim", item)
    sim.resources.update((draft.ref, item.ref))
    original = sim.snapshots[PARTITION]

    def withdraw():
        sim.withdraw("synthetic-basis")

    sim.after_snapshot = withdraw
    command = Command(Operation.RECORD, PARTITION, PURPOSE, "new-request", 0, claim=draft, evidence=(item,))
    with pytest.raises(Restricted):
        app.execute(OWNER, command)
    assert sim.snapshots[PARTITION] == original
    assert not sim.events and not sim.audit


def test_scope_retention_and_mandatory_audit_close_the_projection(scenario):
    sim, app = scenario
    original, _ = record(sim, app, "synthetic-a")
    sim.scopes.clear()
    assert app.query(OWNER, query()).claims == ()
    sim.scopes.add("synthetic-scope")
    sim.basis_expiries["synthetic-basis"] = at(8)
    sim.now = at(8)
    assert app.query(OWNER, query(recorded_at=at(2))).claims == ()
    del sim.basis_expiries["synthetic-basis"]
    sim.now = at(25)
    assert app.query(OWNER, query(recorded_at=at(2))).claims == ()
    sim.now = at(2)
    sim.fail_audit = True
    with pytest.raises(Restricted):
        app.query(OWNER, query())
    with pytest.raises(Restricted):
        app.suppress(OWNER, Suppression(PARTITION, PURPOSE, "synthetic-suppress", 1, original.claim.ref))
    assert sim.snapshots[PARTITION].privacy_revision == 0 and len(sim.events) == 1


def test_event_replay_checks_identity_order_fingerprint_and_current_privacy(scenario):
    sim, app = scenario
    original, _ = record(sim, app, "synthetic-a")
    record(sim, app, "synthetic-b")
    first, second = sim.events
    for actor, event in (
        (OWNER, first), (REPLAYER, second), (REPLAYER, replace(first, schema_version=2)),
        (REPLAYER, replace(first, correlation="synthetic-forged")),
    ):
        with pytest.raises(Restricted):
            app.replay(actor, event, purpose=PURPOSE)
    app.replay(REPLAYER, first, purpose=PURPOSE)
    app.replay(REPLAYER, first, purpose=PURPOSE)
    app.replay(REPLAYER, second, purpose=PURPOSE)
    key = ("synthetic-projection", PARTITION)
    assert sim.checkpoints[key][1] == (first.event_id, ReplayDisposition.VISIBLE)
    app.suppress(OWNER, Suppression(PARTITION, PURPOSE, "synthetic-suppress", 2, original.claim.ref))
    state, revisions, audit = sim.state, sim.snapshots.copy(), tuple(sim.audit)
    app.replay(REPLAYER, first, purpose=PURPOSE)
    app.replay(REPLAYER, sim.events[-1], purpose=PURPOSE)
    assert sim.checkpoints[key][1] == (first.event_id, ReplayDisposition.WITHHELD)
    assert sim.checkpoints[key][3][1] is ReplayDisposition.WITHHELD
    assert (sim.state, sim.snapshots, tuple(sim.audit)) == (state, revisions, audit)
    assert len(sim.events) == 3


def test_application_imports_only_domain_and_inward_contracts():
    for path in Path(application_package.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("jarvos"):
                assert node.module.startswith("jarvos.domain.")
            if isinstance(node, ast.Import):
                assert all(not item.name.startswith(("jarvos", "tests")) for item in node.names)


def test_exact_suppression_invalidation_and_hold_are_independent_of_withdrawal(scenario):
    sim, app = scenario
    original, _ = record(sim, app, "synthetic-source")
    inferred, _ = record(sim, app, "synthetic-derived", origin="inferred", supporting=source(
        "synthetic-rule", origin="inferred", inputs=(original.claim.ref,),
    ))
    independent, _ = record(sim, app, "synthetic-independent")
    target = original.claim.ref
    intent = Suppression(PARTITION, PURPOSE, "suppress-exact", 3, target)
    sim.held.add(target)
    with pytest.raises(Restricted):
        app.suppress(OWNER, intent)
    assert len(app.query(OWNER, query(recorded_at=at(2))).claims) == 3
    sim.held.clear()
    app.suppress(OWNER, intent)
    assert not sim.revoked_bases
    for request in (query(), query(recorded_at=at(2))):
        assert tuple(item.ref for item in app.query(OWNER, request).claims) == (independent.claim.ref,)
    for command in (original, inferred):
        with pytest.raises(Restricted):
            app.execute(OWNER, command)


def test_later_change_and_retraction_use_different_commands(scenario):
    sim, app = scenario
    starting = source("synthetic-starting")
    previous = claim("synthetic-earlier", starting)
    previous = replace(previous, validity=replace(previous.validity, end=TimeBoundary.exact(at(5))))
    original, _ = record(sim, app, "synthetic-earlier", supporting=starting, item=previous)
    sim.now = at(3)
    later_source = source("synthetic-later")
    later = claim("synthetic-later", later_source, value="lively")
    later = replace(later, validity=replace(later.validity, start=TimeBoundary.exact(at(5))))
    sim.resources.update((later.ref, later_source.ref))
    app.execute(OWNER, Command(Operation.CHANGE, PARTITION, PURPOSE, "change", 1, original.claim.ref, later, (later_source,)))
    assert [item.ref for item in app.query(OWNER, query()).claims] == [original.claim.ref]
    assert [item.ref for item in app.query(OWNER, query(valid_at=at(5))).claims] == [later.ref]
    sim.now = at(4)
    command = Command(Operation.RETRACT, PARTITION, PURPOSE, "retract", 2, later.ref)
    result = app.execute(OWNER, command)
    assert app.execute(OWNER, command) == result
    assert app.query(OWNER, query(valid_at=at(5))).claims == ()
    assert [item.ref for item in app.query(OWNER, query(valid_at=at(5), recorded_at=at(3))).claims] == [later.ref]


def test_audit_failure_cannot_commit_and_ontology_commands_cannot_grant_authority(scenario):
    sim, app = scenario
    item = source("synthetic-declaration")
    draft = claim("synthetic-claim", item)
    sim.resources.update((draft.ref, item.ref))
    command = Command(Operation.RECORD, PARTITION, PURPOSE, "synthetic-record", 0, claim=draft, evidence=(item,))
    with pytest.raises(Restricted):
        app.execute(OWNER, replace(command, operation="grant"))
    sim.fail_audit = True
    with pytest.raises(Restricted):
        app.execute(OWNER, command)
    assert not (sim.audit or sim.events or sim.requests)
    assert sim.snapshots[PARTITION].revision == 0
    sim.fail_audit = False
    app.execute(OWNER, command)
    assert not sim.revoked_bases and sim.state == "OPERATIONAL"
    assert (sim.consent_revision, sim.lifecycle_revision, sim.policy_revision) == (0, 0, 0)


def test_privacy_race_refuses_previous_write_receipt_using_stale_snapshot(scenario):
    sim, app = scenario
    command, _ = record(sim, app, "synthetic-a")
    intent = Suppression(PARTITION, PURPOSE, "suppress", 1, command.claim.ref)
    sim.after_snapshot = lambda: app.suppress(OWNER, intent)
    with pytest.raises(Restricted):
        app.execute(OWNER, command)
    assert len(sim.events) == 2
    assert sim.snapshots[PARTITION].privacy_revision == 1
