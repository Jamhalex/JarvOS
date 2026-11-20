"""Closed set of versioned predicate definitions for the foundation."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Optional, Tuple

from .models import ClaimRevision, ENTITY_KINDS, Entity, Literal, choice, code, codes, positive


@dataclass(frozen=True)
class Predicate:
    key: str
    version: int
    subject_kind: str
    single_valued: bool
    target_kind: Optional[str] = None
    literal_type: Optional[str] = None
    values: Tuple[str, ...] = ()
    unit: Optional[str] = None
    qualifier_keys: Tuple[str, ...] = ()
    symmetric: bool = False
    interval_qualifies: bool = False

    def __post_init__(self):
        code(self.key)
        positive(self.version)
        choice(self.subject_kind, ENTITY_KINDS)
        codes(self.values)
        codes(self.qualifier_keys)
        if any(type(flag) is not bool for flag in (self.single_valued, self.symmetric, self.interval_qualifies)):
            raise ValueError("Predicate flags must be boolean")
        if self.target_kind is not None:
            choice(self.target_kind, ENTITY_KINDS)
            if self.literal_type is not None or self.unit is not None or self.values or self.interval_qualifies:
                raise ValueError("A relationship cannot define literal constraints")
        else:
            code(self.literal_type)
            if self.unit is not None:
                code(self.unit)
        if self.symmetric and self.subject_kind != self.target_kind:
            raise ValueError("Symmetric predicates require matching endpoint kinds")

    def validate(self, claim: ClaimRevision, subject: Entity, target: Optional[Entity]) -> None:
        if subject.kind != self.subject_kind:
            raise ValueError("Unexpected subject kind")
        if tuple(key for key, _ in claim.qualifiers) != self.qualifier_keys:
            raise ValueError("Unregistered qualifiers")
        for _, literal in claim.qualifiers:
            if literal.type_id != "activity" or literal.value != "writing" or literal.unit is not None:
                raise ValueError("Unregistered activity qualifier")
        if self.target_kind is not None:
            if target is None or target.kind != self.target_kind:
                raise ValueError("Unexpected relationship target")
            if self.symmetric and not claim.subject < target.ref:
                raise ValueError("Symmetric endpoints must be distinct and in canonical order")
            return
        value = claim.value
        if not isinstance(value, Literal) or value.type_id != self.literal_type or value.unit != self.unit:
            raise ValueError("Unexpected literal type or unit")
        if self.values and (type(value.value) is not str or value.value not in self.values):
            raise ValueError("Unregistered literal value")
        if self.interval_qualifies:
            if type(value.value) is not int or value.value < 0:
                raise ValueError("Observation must be a nonnegative integer")
            start, end = claim.validity.start, claim.validity.end
            if claim.validity.kind != "interval" or start.kind != "exact" or end.kind != "exact":
                raise ValueError("Measurement requires an exact observation interval")


PREDICATES = MappingProxyType({
    (definition.key, definition.version): definition for definition in (
        Predicate("prefers_environment", 1, "person", True, literal_type="environment",
                  values=("quiet", "lively"), qualifier_keys=("activity",)),
        Predicate("member_of_project", 1, "person", False, target_kind="project"),
        Predicate("same_referent_as", 1, "person", False, target_kind="person", symmetric=True),
        Predicate("focused_minutes", 1, "person", True, literal_type="nonnegative_integer", unit="minute",
                  interval_qualifies=True),
    )
})


def predicate(claim: ClaimRevision) -> Predicate:
    try:
        return PREDICATES[claim.predicate_key, claim.predicate_version]
    except KeyError as exc:
        raise ValueError("Unregistered predicate version") from exc
