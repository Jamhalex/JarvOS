"""Pure, immutable validation and revision history for one ontology partition."""

from dataclasses import dataclass, replace
from datetime import datetime
from itertools import combinations
from typing import Optional, Tuple

from .models import (
    ClaimRevision, Context, Entity, EntityRef, EvidenceVersion, RevisionDisposition,
    VersionRef, instance, same_partition,
)
from .predicates import predicate
from .temporal import Match, utc


def _index(records, expected):
    if type(records) is not tuple:
        raise ValueError("Expected immutable records")
    result = {}
    for item in records:
        instance(item, expected)
        if item.ref in result:
            raise ValueError("Duplicate record reference")
        result[item.ref] = item
    return result


def _dependencies(links, evidence):
    for link in links:
        item = evidence[link.evidence]
        if item.derivation is not None:
            yield from item.derivation.required_inputs


@dataclass(frozen=True)
class Conflict:
    left: VersionRef
    right: VersionRef
    overlap: Match

    def __post_init__(self):
        instance(self.left, VersionRef)
        instance(self.right, VersionRef)
        same_partition(self.left, self.right)
        if (self.left.record_kind != "claim" or self.right.record_kind != "claim"
                or self.left >= self.right or self.overlap not in (Match.POSSIBLE, Match.DEFINITE)
                or not isinstance(self.overlap, Match)):
            raise ValueError("Invalid conflict")


@dataclass(frozen=True)
class History:
    context: Context
    entities: Tuple[Entity, ...] = ()
    evidence: Tuple[EvidenceVersion, ...] = ()
    claims: Tuple[ClaimRevision, ...] = ()
    dispositions: Tuple[RevisionDisposition, ...] = ()

    def __post_init__(self):
        instance(self.context, Context)
        entities = _index(self.entities, Entity)
        evidence = _index(self.evidence, EvidenceVersion)
        claims = _index(self.claims, ClaimRevision)
        for ref in (*entities, *evidence, *claims):
            same_partition(self.context, ref)

        positions = set()
        for item in (*self.evidence, *self.claims):
            self._add_position(positions, item.recorded.sequence)

        dispositions = self._validate_dispositions(claims, positions)
        self._validate_evidence(claims)
        unavailable_since = {
            ref: disposition.recorded.sequence for ref, disposition in dispositions.items()
        }
        for claim in sorted(self.claims, key=lambda item: item.recorded.sequence):
            self._validate_claim(claim, entities, evidence, claims)
            links = (link for link in claim.evidence if link.required_for_use)
            cutoffs = [
                unavailable_since[ref] for ref in _dependencies(links, evidence)
                if ref in unavailable_since
            ]
            if cutoffs:
                cutoff = min(cutoffs)
                if cutoff <= claim.recorded.sequence:
                    raise ValueError("Required input was already unavailable when claim was recorded")
                unavailable_since[claim.ref] = min(cutoff, unavailable_since.get(claim.ref, cutoff))

    @staticmethod
    def _add_position(positions, sequence):
        if sequence in positions:
            raise ValueError("Duplicate recording sequence in partition")
        positions.add(sequence)

    def _validate_dispositions(self, claims, positions):
        if type(self.dispositions) is not tuple:
            raise ValueError("Expected immutable dispositions")
        dispositions = {}
        replacements = set()
        for disposition in self.dispositions:
            instance(disposition, RevisionDisposition)
            target = claims.get(disposition.target)
            if target is None or disposition.target in dispositions:
                raise ValueError("Missing or already disposed claim revision")
            if disposition.recorded.sequence <= target.recorded.sequence:
                raise ValueError("Disposition must follow its target")
            replacement = disposition.replacement
            if replacement is None:
                self._add_position(positions, disposition.recorded.sequence)
            else:
                new = claims.get(replacement)
                if new is None or new.recorded != disposition.recorded:
                    raise ValueError("Replacement and supersession must share a recording position")
                if (target.subject, target.predicate_key, target.predicate_version) != (
                    new.subject, new.predicate_key, new.predicate_version
                ):
                    raise ValueError("Correction cannot change subject or predicate definition")
                replacements.add(replacement)
            dispositions[disposition.target] = disposition
        if any(ref.version > 1 and ref not in replacements for ref in claims):
            raise ValueError("A revision must explicitly supersede its predecessor")
        return dispositions

    def _validate_evidence(self, claims):
        provenance = {}
        for item in self.evidence:
            if item.source is not None:
                source = item.source
                key = (source.namespace, source.record_key, source.source_version)
                origin = (item.origin, item.attributed_actor_ref)
                if provenance.setdefault(key, origin) != origin:
                    raise ValueError("A source version cannot change attribution or origin")
            if item.derivation is None:
                continue
            for ref in item.derivation.required_inputs:
                input_claim = claims.get(ref)
                if input_claim is None:
                    raise ValueError("Missing exact derivation input")
                if input_claim.recorded.sequence >= item.recorded.sequence:
                    raise ValueError("Dependencies must precede their consumers to prevent cycles")

    @staticmethod
    def _validate_claim(claim, entities, evidence, claims):
        subject = entities.get(claim.subject)
        target = entities.get(claim.value) if isinstance(claim.value, EntityRef) else None
        if subject is None:
            raise ValueError("Unknown subject entity")
        predicate(claim).validate(claim, subject, target)
        supporting = []
        for link in claim.evidence:
            item = evidence.get(link.evidence)
            if item is None:
                raise ValueError("Missing exact evidence version")
            if item.recorded.sequence >= claim.recorded.sequence:
                raise ValueError("Dependencies must precede their consumers to prevent cycles")
            if link.relation == "supports" and item.origin == claim.origin and link.required_for_use:
                supporting.append(item)
        if not supporting:
            raise ValueError("A claim needs required supporting evidence of its stated origin")
        if claim.origin == "inferred":
            inputs = tuple(
                claims[ref].assessment
                for ref in _dependencies((link for link in claim.evidence if link.required_for_use), evidence)
            )
            if not claim.assessment.bounded_by(inputs):
                raise ValueError("Inference assessment exceeds the support of its inputs")

    @property
    def latest_sequence(self) -> int:
        return max((item.recorded.sequence for item in (*self.claims, *self.evidence, *self.dispositions)), default=0)

    def _expect_head(self, ref: VersionRef) -> ClaimRevision:
        claim = next((item for item in self.claims if item.ref == ref), None)
        if claim is None or any(item.target == ref for item in self.dispositions):
            raise ValueError("Missing or stale claim head")
        return claim

    def correct(self, replacement: ClaimRevision, disposition: RevisionDisposition) -> "History":
        if disposition.kind != "superseded" or disposition.replacement != replacement.ref:
            raise ValueError("Correction requires a matching supersession")
        if disposition in self.dispositions and replacement in self.claims:
            return self
        self._expect_head(disposition.target)
        self._expect_new_position(disposition.recorded.sequence)
        return replace(self, claims=self.claims + (replacement,), dispositions=self.dispositions + (disposition,))

    def record_change(self, previous: VersionRef, later: ClaimRevision) -> "History":
        """Record a later assertion when the previous valid period is already bounded."""
        earlier = self._expect_head(previous)
        if (later.ref.version != 1 or any(item.ref.record_id == later.ref.record_id for item in self.claims)
                or (earlier.subject, earlier.predicate_key, earlier.predicate_version, earlier.qualifiers)
                != (later.subject, later.predicate_key, later.predicate_version, later.qualifiers)
                or (earlier.value, earlier.polarity) == (later.value, later.polarity)
                or not earlier.validity.precedes(later.validity)):
            raise ValueError("Temporal change requires a new lineage and a definitely later period")
        self._expect_new_position(later.recorded.sequence)
        return replace(self, claims=self.claims + (later,))

    def retract(self, disposition: RevisionDisposition) -> "History":
        if disposition.kind != "retracted":
            raise ValueError("Expected a retraction")
        if disposition in self.dispositions:
            return self
        self._expect_head(disposition.target)
        self._expect_new_position(disposition.recorded.sequence)
        return replace(self, dispositions=self.dispositions + (disposition,))

    def _expect_new_position(self, sequence):
        if sequence <= self.latest_sequence:
            raise ValueError("A new entry must advance the recorded sequence")

    def active_claims(self, *, as_of: Optional[int] = None,
                      unavailable: Tuple[VersionRef, ...] = ()) -> Tuple[ClaimRevision, ...]:
        """Return internal revisions at a cursor using caller-supplied exclusions.

        Results retain original provenance references. They are not a disclosure projection.
        """
        if as_of is None:
            as_of = self.latest_sequence
        if type(as_of) is not int or not 0 <= as_of <= self.latest_sequence:
            raise ValueError("Invalid recorded cursor")
        for ref in unavailable:
            instance(ref, VersionRef)
            same_partition(self.context, ref)
        blocked = set(unavailable)
        blocked.update(item.target for item in self.dispositions if item.recorded.sequence <= as_of)
        evidence = {item.ref: item for item in self.evidence}
        available = set()
        result = []
        for claim in sorted(self.claims, key=lambda item: item.recorded.sequence):
            if claim.recorded.sequence > as_of:
                break
            if claim.ref in blocked:
                continue
            links = tuple(link for link in claim.evidence if link.required_for_use)
            if (all(link.evidence not in blocked for link in links)
                    and all(ref in available for ref in _dependencies(links, evidence))):
                available.add(claim.ref)
                result.append(claim)
        return tuple(result)

    def applicable_claims(self, instant: datetime, *, as_of: Optional[int] = None,
                          unavailable: Tuple[VersionRef, ...] = ()) -> Tuple[Tuple[ClaimRevision, Match], ...]:
        """Pair internal revisions with their applicability at an independent valid instant."""
        instant = utc(instant)
        result = []
        for claim in self.active_claims(as_of=as_of, unavailable=unavailable):
            match = claim.validity.at(instant)
            if match is not Match.NONE:
                result.append((claim, match))
        return tuple(result)


def detect_conflicts(claims: Tuple[ClaimRevision, ...]) -> Tuple[Conflict, ...]:
    """Compare validated revisions selected by the caller."""
    indexed = _index(claims, ClaimRevision)
    groups = {}
    for ref in sorted(indexed):
        claim = indexed[ref]
        definition = predicate(claim)
        key = (
            claim.subject, definition.key, definition.version, claim.qualifiers,
            claim.validity if definition.interval_qualifies else None,
        )
        groups.setdefault(key, []).append(claim)

    result = []
    for group in groups.values():
        for left, right in combinations(group, 2):
            definition = predicate(left)
            contrary = (
                left.polarity != right.polarity if left.value == right.value
                else definition.single_valued and left.polarity == right.polarity == "affirm"
            )
            if contrary:
                overlap = left.validity.overlap(right.validity)
                if overlap != Match.NONE:
                    result.append(Conflict(left.ref, right.ref, overlap))
    return tuple(sorted(result, key=lambda conflict: (conflict.left, conflict.right)))
