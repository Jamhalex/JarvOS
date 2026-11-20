"""Immutable ontology records. Data-control references describe restrictions."""

from dataclasses import dataclass
from datetime import datetime
import re
from typing import NewType, Optional, Tuple, Union

from .temporal import Recorded, TimeBoundary, ValidTime, utc


OwnerId = NewType("OwnerId", str)
ContextId = NewType("ContextId", str)
EntityId = NewType("EntityId", str)
RecordId = NewType("RecordId", str)

ORIGINS = ("observed", "declared", "inferred")
ENTITY_KINDS = ("person", "organization", "project", "place")
CONFIDENCE = ("low", "moderate", "high")


def code(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value, re.ASCII):
        raise ValueError("Expected a bounded code or opaque identifier")


def instance(value, expected):
    if not isinstance(value, expected):
        raise ValueError(f"Expected {expected.__name__}")


def choice(value, allowed):
    if type(value) is not str or value not in allowed:
        raise ValueError("Unregistered domain value")


def codes(values, *, required=False):
    if type(values) is not tuple or (required and not values):
        raise ValueError("Expected an immutable tuple of references or codes")
    for value in values:
        code(value)
    if len(set(values)) != len(values):
        raise ValueError("Duplicate reference or code")


def positive(value):
    if type(value) is not int or value < 1:
        raise ValueError("Version must be a positive integer")


@dataclass(frozen=True, order=True)
class Partition:
    owner_id: OwnerId
    context_id: ContextId

    def __post_init__(self):
        code(self.owner_id)
        code(self.context_id)


@dataclass(frozen=True, order=True)
class VersionRef:
    partition: Partition
    record_kind: str
    record_id: RecordId
    version: int

    def __post_init__(self):
        instance(self.partition, Partition)
        choice(self.record_kind, ("claim", "evidence"))
        code(self.record_id)
        positive(self.version)


@dataclass(frozen=True, order=True)
class EntityRef:
    partition: Partition
    entity_id: EntityId

    def __post_init__(self):
        instance(self.partition, Partition)
        code(self.entity_id)


@dataclass(frozen=True)
class Entity:
    ref: EntityRef
    kind: str

    def __post_init__(self):
        instance(self.ref, EntityRef)
        choice(self.kind, ENTITY_KINDS)


@dataclass(frozen=True)
class Context:
    partition: Partition
    context_kind: str

    def __post_init__(self):
        instance(self.partition, Partition)
        choice(self.context_kind, ("personal", "work", "home"))


@dataclass(frozen=True)
class DataControls:
    basis_refs: Tuple[str, ...]
    purpose_ids: Tuple[str, ...]
    scope_ids: Tuple[str, ...]
    retention_rule_ref: str
    retain_until: datetime
    custody_class: str
    eligibility_ref: Optional[str] = None

    def __post_init__(self):
        for values in (self.basis_refs, self.purpose_ids, self.scope_ids):
            codes(values, required=True)
        code(self.retention_rule_ref)
        code(self.custody_class)
        if self.eligibility_ref is not None:
            code(self.eligibility_ref)
        object.__setattr__(self, "retain_until", utc(self.retain_until))


@dataclass(frozen=True)
class SourceRef:
    namespace: str
    record_key: str
    source_version: str
    source_time: Optional[TimeBoundary]
    precision: str
    integrity: str

    def __post_init__(self):
        for value in (self.namespace, self.record_key, self.source_version):
            code(value)
        choice(self.precision, ("unknown", "day", "hour", "minute", "second", "subsecond"))
        choice(self.integrity, ("verified", "unverified", "conflicted"))
        if self.source_time is not None:
            instance(self.source_time, TimeBoundary)
            if self.source_time.kind == "unbounded":
                raise ValueError("Source occurrence cannot be unbounded")


@dataclass(frozen=True)
class Derivation:
    method_id: str
    method_version: str
    required_inputs: Tuple[VersionRef, ...]
    limitation_codes: Tuple[str, ...]

    def __post_init__(self):
        code(self.method_id)
        code(self.method_version)
        codes(self.limitation_codes)
        if type(self.required_inputs) is not tuple or not self.required_inputs:
            raise ValueError("A derivation requires exact input revisions")
        for ref in self.required_inputs:
            instance(ref, VersionRef)
            if ref.record_kind != "claim":
                raise ValueError("Derivation inputs must reference claim revisions")
        if len(set(self.required_inputs)) != len(self.required_inputs):
            raise ValueError("Duplicate derivation input")


@dataclass(frozen=True)
class EvidenceVersion:
    ref: VersionRef
    recorded: Recorded
    origin: str
    source: Optional[SourceRef]
    attributed_actor_ref: Optional[str]
    derivation: Optional[Derivation]
    controls: DataControls

    def __post_init__(self):
        instance(self.ref, VersionRef)
        instance(self.recorded, Recorded)
        instance(self.controls, DataControls)
        choice(self.origin, ORIGINS)
        if self.ref.record_kind != "evidence":
            raise ValueError("Evidence needs an evidence reference")
        if self.attributed_actor_ref is not None:
            code(self.attributed_actor_ref)
        if self.origin == "inferred":
            instance(self.derivation, Derivation)
            if self.source is not None:
                raise ValueError("Derivations use exact input provenance")
            for ref in self.derivation.required_inputs:
                same_partition(self.ref, ref)
        else:
            instance(self.source, SourceRef)
            if self.derivation is not None or (self.origin == "declared" and self.attributed_actor_ref is None):
                raise ValueError("Invalid observation or declaration provenance")


def same_partition(left, right):
    if left.partition != right.partition:
        raise ValueError("Cross-context or cross-owner reference")


@dataclass(frozen=True)
class EvidenceLink:
    evidence: VersionRef
    relation: str
    required_for_use: bool

    def __post_init__(self):
        instance(self.evidence, VersionRef)
        choice(self.relation, ("supports", "challenges"))
        if self.evidence.record_kind != "evidence" or type(self.required_for_use) is not bool:
            raise ValueError("Invalid evidence link")


@dataclass(frozen=True)
class Literal:
    type_id: str
    value: Union[str, int, bool]
    unit: Optional[str] = None

    def __post_init__(self):
        code(self.type_id)
        if self.unit is not None:
            code(self.unit)
        if type(self.value) is str:
            code(self.value)
        elif type(self.value) not in (int, bool):
            raise ValueError("Expected a bounded literal")


@dataclass(frozen=True)
class Assessment:
    band: str
    reason_codes: Tuple[str, ...]

    def __post_init__(self):
        choice(self.band, ("unassessed", *CONFIDENCE))
        codes(self.reason_codes, required=self.band != "unassessed")

    def bounded_by(self, inputs: Tuple["Assessment", ...]) -> bool:
        if self.band == "unassessed":
            return True
        return all(
            item.band != "unassessed" and CONFIDENCE.index(self.band) <= CONFIDENCE.index(item.band)
            for item in inputs
        )


@dataclass(frozen=True)
class ClaimRevision:
    ref: VersionRef
    subject: EntityRef
    predicate_key: str
    predicate_version: int
    value: Union[Literal, EntityRef]
    qualifiers: Tuple[Tuple[str, Literal], ...]
    polarity: str
    origin: str
    evidence: Tuple[EvidenceLink, ...]
    validity: ValidTime
    recorded: Recorded
    assessment: Assessment
    controls: DataControls

    def __post_init__(self):
        for value, expected in (
            (self.ref, VersionRef), (self.subject, EntityRef), (self.validity, ValidTime),
            (self.recorded, Recorded), (self.assessment, Assessment), (self.controls, DataControls),
        ):
            instance(value, expected)
        if self.ref.record_kind != "claim":
            raise ValueError("Claim needs a claim reference")
        same_partition(self.ref, self.subject)
        code(self.predicate_key)
        positive(self.predicate_version)
        choice(self.polarity, ("affirm", "deny"))
        choice(self.origin, ORIGINS)
        if isinstance(self.value, EntityRef):
            same_partition(self.ref, self.value)
        else:
            instance(self.value, Literal)
        if type(self.qualifiers) is not tuple:
            raise ValueError("Expected immutable qualifiers")
        for pair in self.qualifiers:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("Invalid qualifier")
            code(pair[0])
            instance(pair[1], Literal)
        codes(tuple(key for key, _ in self.qualifiers))
        object.__setattr__(self, "qualifiers", tuple(sorted(self.qualifiers)))
        if type(self.evidence) is not tuple or not self.evidence:
            raise ValueError("A claim must cite evidence")
        for link in self.evidence:
            instance(link, EvidenceLink)
            same_partition(self.ref, link.evidence)
        if len({(link.evidence, link.relation) for link in self.evidence}) != len(self.evidence):
            raise ValueError("Duplicate evidence link")


@dataclass(frozen=True)
class RevisionDisposition:
    target: VersionRef
    kind: str
    replacement: Optional[VersionRef]
    recorded: Recorded
    decision_ref: str

    def __post_init__(self):
        instance(self.target, VersionRef)
        instance(self.recorded, Recorded)
        code(self.decision_ref)
        choice(self.kind, ("superseded", "retracted"))
        if self.target.record_kind != "claim":
            raise ValueError("Disposition requires a claim")
        if self.kind == "retracted":
            if self.replacement is not None:
                raise ValueError("Retraction has no replacement")
        else:
            expected = VersionRef(self.target.partition, "claim", self.target.record_id, self.target.version + 1)
            if not isinstance(self.replacement, VersionRef) or self.replacement != expected:
                raise ValueError("Correction must replace the head with the next revision")


@dataclass(frozen=True)
class Tombstone:
    partition: Partition
    version_match_key: str
    disposition: str
    decision_ref: str
    recorded: Recorded

    def __post_init__(self):
        instance(self.partition, Partition)
        instance(self.recorded, Recorded)
        code(self.version_match_key)
        code(self.decision_ref)
        choice(self.disposition, ("suppressed_pending", "erased", "anonymized"))
