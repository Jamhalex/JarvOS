from dataclasses import FrozenInstanceError, dataclass, replace
from itertools import permutations
from typing import Protocol

import pytest

from jarvos.application.microkernel.contracts import (
    BindingPin,
    CapabilityDeclaration,
    CompositionProfile,
    ConfigurationOption,
    ContractVersion,
    Dependency,
    ProfileEntry,
    ServiceContract,
    StartupClass,
    SubsystemManifest,
)
from jarvos.application.microkernel.graph import InvalidComposition, Unavailability, validate_profile


@dataclass(frozen=True)
class LabelRequest:
    item: int


@dataclass(frozen=True)
class LabelResult:
    label: str


class LabelReader(Protocol):
    def read(self, request: LabelRequest) -> LabelResult:
        ...


V1 = ContractVersion(1, 0)
V11 = ContractVersion(1, 1)
LABELS = ServiceContract("demo.labels", V1, LabelReader)
LABELS_11 = replace(LABELS, version=V11)
VIEW = ServiceContract("demo.view", V1, LabelReader)
READ_LABELS = Dependency("labels", "demo.labels", "demo.source", (V1,))
SOURCE = "demo.source"
VIEWER = "demo.viewer"
CLIENT = "demo.client"
INDEPENDENT = "demo.independent"
LABEL_PIN = BindingPin(VIEWER, "labels", SOURCE, V1)
VIEW_PIN = BindingPin(CLIENT, "view", VIEWER, V1)


def fail_if_called():
    pytest.fail("static validation invoked a factory")


def entry(subsystem_id, **fields):
    manifest = SubsystemManifest(subsystem_id, "1.0.0", StartupClass.OPTIONAL, **fields)
    return ProfileEntry(manifest, "1.0.0", fail_if_called)


def fixture_profile(*, dependency=READ_LABELS, pins=(LABEL_PIN, VIEW_PIN)):
    return CompositionProfile(
        "demo.profile",
        (
            entry(SOURCE, provides=(LABELS, LABELS_11)),
            entry(VIEWER, provides=(VIEW,), requires=(dependency,)),
            entry(CLIENT, requires=(Dependency("view", "demo.view", VIEWER, (V1,)),)),
            entry(INDEPENDENT),
        ),
        pins,
    )


def subsystem(plan, subsystem_id):
    return next(item for item in plan.subsystems if item.subsystem_id == subsystem_id)


def test_valid_graph_resolves_reviewed_version_and_protocol():
    plan = validate_profile(fixture_profile(
        dependency=replace(READ_LABELS, accepted_versions=(V1, V11))
    ))
    assert plan.startup_order == (INDEPENDENT, SOURCE, VIEWER, CLIENT)
    assert plan.shutdown_order == (CLIENT, VIEWER, SOURCE, INDEPENDENT)
    binding, = subsystem(plan, VIEWER).bindings
    assert binding.contract is LABELS
    assert binding.contract.interface is LabelReader
    assert binding.provider_id == SOURCE
    assert binding.absence is None


@pytest.mark.parametrize("optional", [False, True])
def test_resolved_cycles_refuse_even_with_optional_edges(optional):
    profile = fixture_profile()
    source = replace(profile.entries[0].manifest, requires=(
        Dependency("view", "demo.view", VIEWER, (V1,), required=not optional),
    ))
    profile = replace(
        profile,
        entries=(replace(profile.entries[0], manifest=source), *profile.entries[1:]),
        pins=(*profile.pins, BindingPin(SOURCE, "view", VIEWER, V1)),
    )
    with pytest.raises(InvalidComposition, match="circular"):
        validate_profile(profile)


def test_duplicate_provider_refuses_even_when_versions_differ():
    profile = fixture_profile()
    duplicate = entry("demo.duplicate", provides=(replace(LABELS, version=ContractVersion(2, 0)),))
    with pytest.raises(InvalidComposition, match="duplicate service provider"):
        validate_profile(replace(profile, entries=(*profile.entries, duplicate)),
                         disabled=("demo.duplicate",))


def test_missing_required_pin_makes_consumer_unavailable():
    plan = validate_profile(fixture_profile(pins=(VIEW_PIN,)))
    viewer = subsystem(plan, VIEWER)
    assert viewer.unavailable is viewer.bindings[0].absence is Unavailability.MISSING_BINDING
    assert VIEWER not in plan.startup_order


def test_optional_absence_is_explicit_and_consumer_remains_available():
    plan = validate_profile(fixture_profile(
        dependency=replace(READ_LABELS, required=False), pins=(VIEW_PIN,)
    ))
    viewer = subsystem(plan, VIEWER)
    assert viewer.unavailable is None
    assert viewer.bindings[0].contract is None
    assert viewer.bindings[0].absence is Unavailability.MISSING_BINDING
    assert plan.startup_order == (INDEPENDENT, SOURCE, VIEWER, CLIENT)


def test_resolved_optional_edge_orders_provider_before_consumer():
    provider = "demo.z_provider"
    consumer = "demo.a_consumer"
    profile = CompositionProfile("demo.profile", (
        entry(consumer, requires=(replace(READ_LABELS, provider_id=provider, required=False),)),
        entry(provider, provides=(LABELS,)),
    ), (BindingPin(consumer, "labels", provider, V1),))
    assert validate_profile(profile).startup_order == (provider, consumer)
    plan = validate_profile(profile, disabled=(provider,))
    assert plan.startup_order == (consumer,)
    assert subsystem(plan, consumer).bindings[0].absence is Unavailability.PROVIDER_UNAVAILABLE


@pytest.mark.parametrize("wanted, pinned", [(V1, V11), (ContractVersion(2, 0), ContractVersion(2, 0))])
def test_incompatible_exact_version_never_falls_back(wanted, pinned):
    profile = fixture_profile(
        dependency=replace(READ_LABELS, accepted_versions=(wanted,)),
        pins=(replace(LABEL_PIN, version=pinned), VIEW_PIN),
    )
    plan = validate_profile(profile)
    viewer = subsystem(plan, VIEWER)
    assert viewer.unavailable is viewer.bindings[0].absence is Unavailability.INCOMPATIBLE_CONTRACT
    assert viewer.bindings[0].contract is None


def test_required_unavailability_propagates_transitively():
    plan = validate_profile(fixture_profile(), disabled=(SOURCE,))
    assert subsystem(plan, SOURCE).unavailable is Unavailability.DISABLED
    assert subsystem(plan, VIEWER).unavailable is Unavailability.PROVIDER_UNAVAILABLE
    assert subsystem(plan, CLIENT).unavailable is Unavailability.PROVIDER_UNAVAILABLE
    assert plan.startup_order == plan.shutdown_order == (INDEPENDENT,)


@pytest.mark.parametrize("configuration", [
    {},
    {SOURCE: {"limit": True}},
    {SOURCE: {"limit": 3}},
    {SOURCE: {"limit": 2, "factory": "some.module"}},
    {SOURCE: {"limit": 2}, "demo.unknown": {}},
])
def test_invalid_configuration_refuses_before_initialization(configuration):
    profile = CompositionProfile("demo.profile", (
        entry(SOURCE, configuration_schema=(ConfigurationOption("limit", int, choices=(1, 2)),)),
    ))
    with pytest.raises(InvalidComposition, match="configuration"):
        validate_profile(profile, configuration)


def test_ordering_is_deterministic_regardless_of_declaration_order():
    profile = fixture_profile()
    expected = validate_profile(profile)
    for entries in permutations(profile.entries):
        reordered = validate_profile(replace(profile, entries=entries, pins=profile.pins[::-1]))
        assert reordered.startup_order == expected.startup_order
        assert reordered.shutdown_order == expected.shutdown_order
        assert reordered.subsystems == expected.subsystems


def test_profile_and_plan_snapshot_mutable_inputs():
    versions = [V1]
    requires = [replace(READ_LABELS, accepted_versions=versions)]
    entries = [
        entry(SOURCE, provides=(LABELS,), configuration_schema=(ConfigurationOption("limit", int),)),
        entry(VIEWER, requires=requires),
    ]
    pins = [LABEL_PIN]
    profile = CompositionProfile("demo.profile", entries, pins)
    options = {SOURCE: {"limit": 1}}
    plan = validate_profile(profile, options)
    versions.clear()
    requires.clear()
    entries.clear()
    pins.clear()
    options[SOURCE]["limit"] = 2
    assert profile.entries[1].manifest.requires[0].accepted_versions == (V1,)
    assert profile.pins == (LABEL_PIN,)
    assert subsystem(plan, SOURCE).options == (("limit", 1),)
    with pytest.raises(FrozenInstanceError):
        profile.entries = ()
    with pytest.raises(FrozenInstanceError):
        profile.entries[0].manifest.provides = ()
    with pytest.raises(FrozenInstanceError):
        plan.startup_order = ()


@pytest.mark.parametrize("change, reason", [
    ("duplicate_subsystem", "duplicate subsystem"),
    ("duplicate_version", "duplicate service contract"),
    ("duplicate_pin", "duplicate binding pin"),
    ("unknown_slot", "unknown slot"),
    ("unknown_provider", "unknown subsystem"),
    ("wrong_pin_owner", "reviewed provider"),
    ("wrong_service_owner", "reviewed owner"),
    ("unknown_disable", "outside the profile"),
    ("core_disable", "core subsystem"),
    ("manifest_version", "unsupported manifest schema"),
    ("string_factory", "invalid factory"),
])
def test_closed_profile_rejects_unreviewed_or_ambiguous_declarations(change, reason):
    profile = fixture_profile()
    source, viewer, *others = profile.entries
    disabled = ()
    if change == "duplicate_subsystem":
        others.append(source)
    elif change == "duplicate_version":
        source = replace(source, manifest=replace(source.manifest, provides=(LABELS, LABELS)))
    elif change == "duplicate_pin":
        profile = replace(profile, pins=(*profile.pins, LABEL_PIN))
    elif change == "unknown_slot":
        profile = replace(profile, pins=(replace(LABEL_PIN, slot="unknown"), VIEW_PIN))
    elif change == "unknown_provider":
        viewer = replace(viewer, manifest=replace(
            viewer.manifest, requires=(replace(READ_LABELS, provider_id="demo.unknown"),)
        ))
    elif change == "wrong_pin_owner":
        profile = replace(profile, pins=(replace(LABEL_PIN, provider_id=INDEPENDENT), VIEW_PIN))
    elif change == "wrong_service_owner":
        viewer = replace(viewer, manifest=replace(
            viewer.manifest, requires=(replace(READ_LABELS, provider_id=INDEPENDENT),)
        ))
    elif change == "unknown_disable":
        disabled = ("demo.unknown",)
    elif change == "core_disable":
        source = replace(source, manifest=replace(source.manifest, startup_class=StartupClass.CORE))
        disabled = (SOURCE,)
    elif change == "manifest_version":
        source = replace(source, manifest=replace(source.manifest, manifest_version=2))
    elif change == "string_factory":
        source = replace(source, factory="some.module.create")
    with pytest.raises(InvalidComposition, match=reason):
        validate_profile(replace(profile, entries=(source, viewer, *others)), disabled=disabled)


def test_reviewed_capabilities_supply_metadata_and_leave_graph_decisions_unchanged():
    declaration = CapabilityDeclaration("demo.labels", "demo.label_read", "read", "fixture", 0)
    source = entry(SOURCE, provides=(LABELS,), capabilities=(declaration,))
    profile = CompositionProfile("demo.profile", (source,), reviewed_capabilities=(declaration,))
    without_declaration = replace(
        profile,
        entries=(entry(SOURCE, provides=(LABELS,)),),
        reviewed_capabilities=(),
    )
    annotated = validate_profile(profile)
    plain = validate_profile(without_declaration)
    assert annotated.startup_order == plain.startup_order
    assert annotated.subsystems == plain.subsystems
    with pytest.raises(InvalidComposition, match="unreviewed"):
        validate_profile(replace(profile, reviewed_capabilities=(replace(declaration, impact_floor=1),)))
    with pytest.raises(InvalidComposition, match="unreviewed"):
        validate_profile(replace(profile, entries=(entry(SOURCE, capabilities=(declaration,)),)))
