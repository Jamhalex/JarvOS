"""Synthetic coverage for the pure ontology domain."""

import ast
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path

import pytest

from jarvos.domain import ontology as onto


def at(day):
    return datetime(2034, 6, day, tzinfo=timezone.utc)


def recorded(sequence):
    return onto.Recorded(at(5), sequence)


def period(start, end):
    return onto.ValidTime("interval", onto.TimeBoundary.exact(at(start)), onto.TimeBoundary.exact(at(end)))


PARTITION = onto.Partition(onto.OwnerId("demo-owner"), onto.ContextId("demo-work"))
HOME = onto.Partition(PARTITION.owner_id, onto.ContextId("demo-home"))
CONTEXT = onto.Context(PARTITION, "work")
PERSON = onto.Entity(onto.EntityRef(PARTITION, onto.EntityId("demo-person")), "person")
PROJECT = onto.Entity(onto.EntityRef(PARTITION, onto.EntityId("demo-project")), "project")
OTHER_PROJECT = onto.Entity(onto.EntityRef(PARTITION, onto.EntityId("demo-project-b")), "project")
CONTROLS = onto.DataControls(("demo-basis",), ("demo-review",), ("demo-work",), "demo-rule", at(30), "local")
LOW = onto.Assessment("low", ("demo-limited",))
UNKNOWN = onto.Assessment("unassessed", ())


def reference(kind, identifier, version=1, partition=PARTITION):
    return onto.VersionRef(partition, kind, onto.RecordId(identifier), version)


def evidence(identifier, sequence, origin="declared", inputs=(), version=1):
    source = onto.SourceRef("demo.source", identifier, str(version), None, "unknown", "verified")
    return onto.EvidenceVersion(
        reference("evidence", identifier, version), recorded(sequence), origin,
        source if origin != "inferred" else None, "demo-actor" if origin == "declared" else None,
        onto.Derivation("demo-method", "1", inputs, ("demo-limited",)) if origin == "inferred" else None,
        CONTROLS,
    )


def preference(identifier, sequence, item, value="quiet", *, version=1, validity=None, origin="declared",
               assessment=LOW, polarity="affirm"):
    return onto.ClaimRevision(
        reference("claim", identifier, version), PERSON.ref, "prefers_environment", 1,
        onto.Literal("environment", value), (("activity", onto.Literal("activity", "writing")),),
        polarity, origin, (onto.EvidenceLink(item.ref, "supports", True),),
        validity if validity is not None else period(1, 10), recorded(sequence), assessment, CONTROLS,
    )


def history(items, claims, dispositions=(), entities=(PERSON, PROJECT, OTHER_PROJECT)):
    return onto.History(CONTEXT, entities, items, claims, dispositions)


@pytest.mark.parametrize("factory", [
    lambda: onto.Partition("", "demo"),
    lambda: onto.Recorded(datetime(2034, 6, 1), 1),
    lambda: onto.Recorded(at(1), True),
    lambda: onto.TimeBoundary("exact", at(1), at(2)),
    lambda: onto.TimeBoundary("approximate", at(1), at(1)),
    lambda: onto.TimeBoundary("unknown", at(1), at(1)),
    lambda: onto.ValidTime("point", onto.TimeBoundary("unbounded")),
    lambda: period(2, 2),
    lambda: period(3, 2),
    lambda: onto.Assessment("high", ()),
    lambda: onto.Assessment("1.0", ("demo",)),
    lambda: onto.Literal("environment", ["quiet"]),
    lambda: replace(CONTROLS, purpose_ids=["demo"]),
    lambda: onto.Derivation("demo", "1", (), ()),
    lambda: onto.Tombstone(PARTITION, "demo-match", "restored", "demo-decision", recorded(1)),
])
def test_malformed_values_refuse(factory):
    with pytest.raises(ValueError):
        factory()


def test_values_are_immutable_and_times_normalize_without_a_clock():
    shifted = datetime(2034, 6, 1, 4, tzinfo=timezone(timedelta(hours=4)))
    assert onto.Recorded(shifted, 1) == onto.Recorded(at(1), 1)
    with pytest.raises(FrozenInstanceError):
        PERSON.kind = "project"
    with pytest.raises(TypeError):
        onto.PREDICATES["demo", 1] = None


def test_valid_time_half_open_points_uncertainty_and_explicit_openness():
    span = period(2, 5)
    assert span.at(at(2)) is onto.Match.DEFINITE
    assert span.at(at(5)) is onto.Match.NONE
    assert span.overlap(period(5, 6)) is onto.Match.NONE
    assert span.precedes(period(5, 6))
    approximate = onto.TimeBoundary("approximate", at(2), at(4))
    uncertain = onto.ValidTime("interval", approximate, onto.TimeBoundary.exact(at(8)))
    assert uncertain.at(at(3)) is onto.Match.POSSIBLE
    assert uncertain.at(at(4)) is onto.Match.DEFINITE
    assert uncertain.at(at(1)) is onto.Match.NONE
    assert span.overlap(uncertain) is onto.Match.DEFINITE
    assert span.overlap(onto.ValidTime("point", approximate)) is onto.Match.DEFINITE
    assert onto.ValidTime("point", approximate).at(at(4)) is onto.Match.POSSIBLE
    assert onto.ValidTime("unknown").at(at(4)) is onto.Match.POSSIBLE
    assert onto.ValidTime("interval", onto.TimeBoundary("unbounded"), onto.TimeBoundary.exact(at(4))).at(at(1)) is onto.Match.DEFINITE
    assert onto.ValidTime("interval", onto.TimeBoundary("unknown"), onto.TimeBoundary.exact(at(4))).at(at(1)) is onto.Match.POSSIBLE


def test_context_local_identity_and_references():
    person_home = onto.EntityRef(HOME, PERSON.ref.entity_id)
    person_other_owner = onto.EntityRef(onto.Partition("other-owner", PARTITION.context_id), PERSON.ref.entity_id)
    assert len({PERSON.ref, person_home, person_other_owner}) == 3
    item = evidence("demo-declaration", 1)
    claim = preference("demo-preference", 2, item)
    with pytest.raises(ValueError, match="Cross-context"):
        replace(claim, subject=person_home)
    with pytest.raises(ValueError, match="Cross-context"):
        replace(claim, value=person_other_owner)
    with pytest.raises(ValueError, match="Cross-context"):
        replace(claim, evidence=(onto.EvidenceLink(reference("evidence", "demo-e", partition=HOME), "supports", True),))
    with pytest.raises(ValueError, match="Cross-context"):
        onto.EvidenceVersion(
            reference("evidence", "demo-x"), recorded(3), "inferred", None, None,
            onto.Derivation("demo", "1", (reference("claim", "demo-y", partition=HOME),), ()), CONTROLS,
        )


@pytest.mark.parametrize("changes", [
    {"predicate_version": 2},
    {"value": onto.Literal("environment", "invalid")},
    {"value": onto.Literal("environment", "quiet", "minute")},
    {"qualifiers": ()},
    {"qualifiers": (("activity", onto.Literal("activity", "unknown")),)},
    {"subject": PROJECT.ref},
])
def test_versioned_predicate_constraints(changes):
    item = evidence("demo-declaration", 1)
    claim = replace(preference("demo-preference", 2, item), **changes)
    with pytest.raises(ValueError):
        history((item,), (claim,))


def test_relationship_direction_symmetry_and_multi_valued_conflicts():
    item = evidence("demo-declaration", 1)
    left = replace(preference("demo-left", 2, item), predicate_key="member_of_project",
                   value=PROJECT.ref, qualifiers=())
    right = replace(left, ref=reference("claim", "demo-right"), value=OTHER_PROJECT.ref, recorded=recorded(3))
    denial = replace(left, ref=reference("claim", "demo-denial"), polarity="deny", recorded=recorded(4))
    model = history((item,), (left, right, denial))
    assert onto.detect_conflicts(model.active_claims()) == (
        onto.Conflict(denial.ref, left.ref, onto.Match.DEFINITE),
    )
    with pytest.raises(ValueError, match="target"):
        history((item,), (replace(left, value=PERSON.ref),))
    relative = onto.Entity(onto.EntityRef(PARTITION, "demo-relative"), "person")
    same = replace(left, predicate_key="same_referent_as", value=relative.ref)
    history((item,), (same,), entities=(PERSON, relative))
    with pytest.raises(ValueError, match="canonical"):
        history((item,), (replace(same, subject=relative.ref, value=PERSON.ref),), entities=(PERSON, relative))
    with pytest.raises(ValueError, match="canonical"):
        history((item,), (replace(same, value=PERSON.ref),), entities=(PERSON, relative))


def test_conflicts_are_order_independent_and_exclude_disjoint_or_hidden_claims():
    item = evidence("demo-declaration", 1)
    first = preference("demo-a", 2, item, validity=period(1, 4))
    second = preference("demo-b", 3, item, "lively", validity=period(2, 4))
    later = preference("demo-c", 4, item, "lively", validity=period(4, 8))
    uncertain = preference("demo-d", 5, item, polarity="deny", validity=onto.ValidTime("unknown"))
    expected = (
        onto.Conflict(first.ref, second.ref, onto.Match.DEFINITE),
        onto.Conflict(first.ref, uncertain.ref, onto.Match.POSSIBLE),
    )
    for ordering in permutations((first, second, later, uncertain)):
        model = history((item,), ordering)
        assert onto.detect_conflicts(ordering) == expected
        assert onto.detect_conflicts(model.active_claims(unavailable=(first.ref,))) == ()


def test_observation_windows_scope_measurement_and_check_units_and_types():
    source = evidence("demo-timer", 1, "observed")
    first = replace(
        preference("demo-measurement", 2, source, origin="observed"), predicate_key="focused_minutes",
        value=onto.Literal("nonnegative_integer", 4, "minute"), qualifiers=(),
    )
    second = replace(first, ref=reference("claim", "demo-other-window"), recorded=recorded(3),
                     value=onto.Literal("nonnegative_integer", 3, "minute"), validity=period(2, 4))
    assert not onto.detect_conflicts(history((source,), (first, second)).active_claims())
    for value in (True, -1):
        with pytest.raises(ValueError, match="nonnegative"):
            history((source,), (replace(first, value=onto.Literal("nonnegative_integer", value, "minute")),))


def test_exact_provenance_and_attribution_do_not_promote_an_inference():
    item = evidence("demo-declaration", 1)
    declared = preference("demo-input", 2, item)
    derived = evidence("demo-derivation", 3, "inferred", (declared.ref,))
    asserted = preference("demo-output", 4, derived, origin="inferred")
    model = history((item, derived), (declared, asserted))
    assert tuple(claim.origin for claim in model.active_claims()) == ("declared", "inferred")
    with pytest.raises(ValueError, match="stated origin"):
        history((item, derived), (declared, replace(asserted, origin="declared")))
    for wrong_link in (
        onto.EvidenceLink(derived.ref, "challenges", True),
        onto.EvidenceLink(derived.ref, "supports", False),
    ):
        with pytest.raises(ValueError, match="required supporting"):
            history((item, derived), (declared, replace(asserted, evidence=(wrong_link,))))
    with pytest.raises(ValueError, match="exact evidence"):
        history((item,), (declared, asserted))
    with pytest.raises(ValueError, match="attribution"):
        history((item, replace(item, ref=reference("evidence", "demo-copy"), origin="observed",
                               attributed_actor_ref=None, recorded=recorded(5))), (declared,))


def test_ordinal_uncertainty_propagates_from_required_inputs():
    item = evidence("demo-declaration", 1)
    declared = preference("demo-input", 2, item)
    derived = evidence("demo-rule", 3, "inferred", (declared.ref,))
    inferred = preference("demo-output", 4, derived, origin="inferred")
    with pytest.raises(ValueError, match="assessment"):
        history((item, derived), (declared, replace(inferred, assessment=onto.Assessment("high", ("demo",)))))
    with pytest.raises(ValueError, match="assessment"):
        history((item, derived), (replace(declared, assessment=UNKNOWN), inferred))
    model = history((item, derived), (replace(declared, assessment=UNKNOWN), replace(inferred, assessment=UNKNOWN)))
    assert model.active_claims()[-1].assessment == UNKNOWN


def test_exact_dependencies_reject_self_and_indirect_cycles():
    a = reference("claim", "demo-a")
    b = reference("claim", "demo-b")
    from_b = evidence("demo-from-b", 1, "inferred", (b,))
    from_a = evidence("demo-from-a", 3, "inferred", (a,))
    with pytest.raises(ValueError, match="exact derivation input"):
        history((from_b,), (preference("demo-a", 2, from_b, origin="inferred"),))
    with pytest.raises(ValueError, match="prevent cycles"):
        history((from_a,), (preference("demo-a", 4, from_a, origin="inferred"),))
    with pytest.raises(ValueError, match="prevent cycles"):
        history((from_a, from_b), (preference("demo-b", 4, from_a, origin="inferred"),
                                   preference("demo-a", 2, from_b, origin="inferred")))


def test_correction_change_and_retraction_have_distinct_history():
    item = evidence("demo-first", 1)
    later_source = evidence("demo-new", 3)
    earlier = preference("demo-preference", 2, item, validity=period(1, 4))
    base = history((item, later_source), (earlier,))
    correction = preference("demo-preference", 4, later_source, "lively", version=2, validity=period(1, 4))
    supersession = onto.RevisionDisposition(earlier.ref, "superseded", correction.ref, recorded(4), "demo-correction")
    corrected = base.correct(correction, supersession)
    assert corrected.correct(correction, supersession) is corrected
    assert corrected.active_claims(as_of=3) == (earlier,)
    assert corrected.active_claims(as_of=4) == (correction,)
    with pytest.raises(ValueError, match="stale"):
        corrected.correct(replace(correction, recorded=recorded(5)), replace(supersession, recorded=recorded(5)))
    with pytest.raises(ValueError, match="explicitly supersede"):
        history((item, later_source), (earlier, correction))

    later = preference("demo-later", 5, later_source, "quiet", validity=period(4, 8))
    changed = corrected.record_change(correction.ref, later)
    assert changed.active_claims() == (correction, later)
    assert changed.applicable_claims(at(3), as_of=3) == ((earlier, onto.Match.DEFINITE),)
    assert changed.applicable_claims(at(3), as_of=5) == ((correction, onto.Match.DEFINITE),)
    assert changed.applicable_claims(at(4), as_of=5) == ((later, onto.Match.DEFINITE),)
    assert changed.applicable_claims(at(3), as_of=3, unavailable=(item.ref,)) == ()
    assert not onto.detect_conflicts(changed.active_claims())
    with pytest.raises(ValueError, match="definitely later"):
        corrected.record_change(correction.ref, replace(later, validity=period(3, 8)))

    retraction = onto.RevisionDisposition(later.ref, "retracted", None, recorded(6), "demo-retraction")
    retracted = changed.retract(retraction)
    assert retracted.retract(retraction) is retracted
    assert retracted.active_claims(as_of=5) == (correction, later)
    assert retracted.active_claims() == (correction,)
    assert retracted.active_claims(as_of=5, unavailable=(later.ref,)) == (correction,)
    with pytest.raises(ValueError, match="stale"):
        retracted.correct(
            replace(later, ref=reference("claim", "demo-later", 2), recorded=recorded(7)),
            onto.RevisionDisposition(later.ref, "superseded", reference("claim", "demo-later", 2),
                                     recorded(7), "demo-correction"),
        )


def test_withheld_evidence_and_disposition_invalidate_transitive_dependencies():
    source = evidence("demo-declaration", 1)
    original = preference("demo-source", 2, source)
    source_a = evidence("demo-first-rule", 3, "inferred", (original.ref,))
    first = preference("demo-first-result", 4, source_a, origin="inferred")
    source_b = evidence("demo-next-rule", 5, "inferred", (first.ref,))
    second = preference("demo-second-result", 6, source_b, origin="inferred")
    model = history((source, source_a, source_b), (original, first, second))
    assert model.active_claims() == (original, first, second)
    assert model.active_claims(unavailable=(source.ref,)) == ()
    assert model.active_claims(unavailable=(source_a.ref,)) == (original,)
    retracted = model.retract(onto.RevisionDisposition(original.ref, "retracted", None, recorded(7), "demo-retract"))
    assert retracted.active_claims(as_of=6) == (original, first, second)
    assert retracted.active_claims() == ()
    additional = evidence("demo-new-inference", 8, "inferred", (second.ref,))
    with pytest.raises(ValueError, match="already unavailable"):
        replace(retracted, evidence=retracted.evidence + (additional,),
                claims=retracted.claims + (preference("demo-third-result", 9, additional, origin="inferred"),))


def test_domain_imports_only_pure_dependencies_and_does_not_read_a_clock():
    root = Path(onto.__file__).parent
    allowed = {"dataclasses", "datetime", "enum", "itertools", "re", "types", "typing"}
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert all(item.name in allowed for item in node.names)
            if isinstance(node, ast.ImportFrom):
                assert node.level == 1 or node.module in allowed
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in {"now", "utcnow", "today", "open"}
