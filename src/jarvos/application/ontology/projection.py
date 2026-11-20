"""Produce scoped knowledge without exposing raw provenance or journal positions."""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple, Union

from jarvos.domain.ontology import (
    ClaimRevision, Conflict, Entity, EntityRef, History, Literal, Match, ValidTime,
    VersionRef, detect_conflicts,
)

from .ports import Grant, Snapshot


@dataclass(frozen=True)
class EvidenceSummary:
    ref: VersionRef
    origin: str
    relation: str
    integrity: Optional[str]


@dataclass(frozen=True)
class Knowledge:
    ref: VersionRef
    subject: Entity
    predicate_key: str
    predicate_version: int
    value: Union[Literal, Entity]
    qualifiers: Tuple[Tuple[str, Literal], ...]
    polarity: str
    origin: str
    validity: ValidTime
    applicability: Match
    confidence: str
    evidence: Tuple[EvidenceSummary, ...]
    conflict: Optional[Match]


@dataclass(frozen=True)
class KnowledgePage:
    claims: Tuple[Knowledge, ...]
    next_cursor: Optional[str]


def record_is_current(record, grant, now):
    controls = record.controls
    return (
        record.ref in grant.resources
        and now < controls.retain_until
        and grant.access.purpose in controls.purpose_ids
        and grant.access.partition == record.ref.partition
        and set(controls.basis_refs) <= grant.active_bases
        and set(controls.scope_ids) <= grant.scope_ids
    )


def available_claims(snapshot: Snapshot, history: History, grant: Grant, now: datetime,
                     *, as_of: Optional[int] = None) -> Tuple[ClaimRevision, ...]:
    withheld = set(snapshot.suppressed)
    withheld.update(item.ref for item in history.evidence if not record_is_current(item, grant, now))
    for claim in history.claims:
        if (not record_is_current(claim, grant, now) or claim.subject not in grant.resources
                or isinstance(claim.value, EntityRef) and claim.value not in grant.resources):
            withheld.add(claim.ref)
    return history.active_claims(as_of=as_of, unavailable=tuple(withheld))


def _evidence_for(claim, evidence, available, snapshot, grant, now):
    summaries = []
    for link in claim.evidence:
        item = evidence[link.evidence]
        if item.ref in snapshot.suppressed or not record_is_current(item, grant, now):
            continue
        if item.derivation and not set(item.derivation.required_inputs) <= available:
            continue
        summaries.append(EvidenceSummary(item.ref, item.origin, link.relation,
                                         item.source.integrity if item.source else None))
    return tuple(summaries)


def _conflicts(claims: Tuple[ClaimRevision, ...]) -> dict:
    flags = {}
    conflict: Conflict
    for conflict in detect_conflicts(claims):
        for ref in (conflict.left, conflict.right):
            if flags.get(ref) != Match.DEFINITE:
                flags[ref] = conflict.overlap
    return flags


def project(snapshot: Snapshot, grant: Grant, subjects: Tuple[EntityRef, ...], instant: datetime,
            as_of: int, now: datetime) -> Tuple[Knowledge, ...]:
    history = snapshot.history
    available = available_claims(snapshot, history, grant, now, as_of=as_of)
    eligible = tuple(
        (claim, match) for claim in available if claim.subject in subjects
        for match in (claim.validity.at(instant),) if match != Match.NONE
    )
    flags = _conflicts(tuple(claim for claim, _ in eligible))
    entities = {entity.ref: entity for entity in history.entities}
    evidence = {item.ref: item for item in history.evidence}
    available_refs = {claim.ref for claim in available}
    return tuple(
        Knowledge(
            claim.ref, entities[claim.subject], claim.predicate_key, claim.predicate_version,
            entities[claim.value] if isinstance(claim.value, EntityRef) else claim.value,
            claim.qualifiers, claim.polarity, claim.origin, claim.validity, match,
            claim.assessment.band,
            _evidence_for(claim, evidence, available_refs, snapshot, grant, now),
            flags.get(claim.ref),
        )
        for claim, match in sorted(eligible, key=lambda item: item[0].ref)
    )
