"""Validate a reviewed profile and compute a static, immutable composition plan."""

import re
from dataclasses import dataclass
from enum import Enum
from heapq import heapify, heappop, heappush
from typing import Any, Iterable, Mapping, Optional, Tuple

from .contracts import (
    CompositionProfile,
    ContractVersion,
    OptionValue,
    ServiceContract,
    StartupClass,
)


class InvalidComposition(ValueError):
    """The profile or configuration must be corrected before composition."""


class Unavailability(Enum):
    DISABLED = "disabled"
    MISSING_BINDING = "missing_binding"
    INCOMPATIBLE_CONTRACT = "incompatible_contract"
    PROVIDER_UNAVAILABLE = "provider_unavailable"


@dataclass(frozen=True)
class Binding:
    slot: str
    provider_id: str
    contract: Optional[ServiceContract[Any]] = None
    absence: Optional[Unavailability] = None


@dataclass(frozen=True)
class SubsystemPlan:
    subsystem_id: str
    options: Tuple[Tuple[str, OptionValue], ...]
    bindings: Tuple[Binding, ...]
    unavailable: Optional[Unavailability] = None


@dataclass(frozen=True)
class CompositionPlan:
    profile: CompositionProfile
    subsystems: Tuple[SubsystemPlan, ...]
    startup_order: Tuple[str, ...]

    @property
    def shutdown_order(self) -> Tuple[str, ...]:
        return self.startup_order[::-1]


def _unique(items, key, kind):
    result = {}
    for item in items:
        identity = key(item)
        if identity in result:
            raise InvalidComposition("duplicate " + kind)
        result[identity] = item
    return result


def _identifier(value, *, namespaced=False):
    pattern = r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)"
    pattern += "+" if namespaced else "*"
    if type(value) is not str or not re.fullmatch(pattern, value):
        raise InvalidComposition("invalid declaration identifier")


def _version(version):
    if (type(version) is not ContractVersion
            or any(type(part) is not int or part < 0 for part in (version.major, version.minor))):
        raise InvalidComposition("invalid service contract version")


def _capability_key(capability):
    for value in (
        capability.service_id,
        capability.operation,
        capability.phase,
        capability.scope_category,
        *capability.data_obligations,
        *capability.privacy_obligations,
    ):
        _identifier(value)
    for value in (capability.event_schema, capability.projection_type):
        if value is not None:
            _identifier(value)
    if type(capability.impact_floor) is not int or capability.impact_floor < 0:
        raise InvalidComposition("invalid capability impact floor")
    return capability.service_id, capability.operation, capability.phase


def _configuration(manifest, options):
    schema = _unique(manifest.configuration_schema, lambda field: field.name, "option")
    for field in schema.values():
        _identifier(field.name)
        if (field.value_type not in (bool, int, str)
                or type(field.required) is not bool
                or (field.value_type is str and not field.choices)
                or any(type(choice) is not field.value_type for choice in field.choices)):
            raise InvalidComposition("invalid configuration schema")
    if not isinstance(options, Mapping) or options.keys() - schema.keys():
        raise InvalidComposition("unknown or malformed configuration for " + manifest.subsystem_id)
    validated = []
    for name, field in sorted(schema.items()):
        if name not in options:
            if field.required:
                raise InvalidComposition("missing configuration for " + manifest.subsystem_id)
            continue
        value = options[name]
        if type(value) is not field.value_type or (field.choices and value not in field.choices):
            raise InvalidComposition("invalid configuration for " + manifest.subsystem_id)
        validated.append((name, value))
    return tuple(validated)


def _topological_order(dependencies):
    dependents = {node: [] for node in dependencies}
    incoming = {node: len(providers) for node, providers in dependencies.items()}
    for node, providers in dependencies.items():
        for provider in providers:
            dependents[provider].append(node)

    ready = [node for node, count in incoming.items() if count == 0]
    heapify(ready)
    order = []
    while ready:
        node = heappop(ready)
        order.append(node)
        for dependent in dependents[node]:
            incoming[dependent] -= 1
            if incoming[dependent] == 0:
                heappush(ready, dependent)
    if len(order) != len(dependencies):
        raise InvalidComposition("circular subsystem dependencies")
    return order


def validate_profile(
    profile: CompositionProfile,
    configuration: Optional[Mapping[str, Mapping[str, OptionValue]]] = None,
    *,
    disabled: Iterable[str] = (),
) -> CompositionPlan:
    """Validate all declarations, then plan the available subset of the graph.

    Structural errors refuse the profile. Dependency absence produces an explicit
    availability result for each affected slot and required consumer.
    """
    _identifier(profile.profile_id, namespaced=True)
    entries = _unique(profile.entries, lambda entry: entry.manifest.subsystem_id, "subsystem")
    options = {} if configuration is None else configuration
    disabled_ids = tuple(disabled)
    if any(type(subsystem_id) is not str for subsystem_id in disabled_ids):
        raise InvalidComposition("invalid disabled subsystem identifier")
    disabled_ids = frozenset(disabled_ids)
    if not isinstance(options, Mapping) or options.keys() - entries.keys():
        raise InvalidComposition("configuration names an unknown subsystem")
    if disabled_ids - entries.keys():
        raise InvalidComposition("disabled subsystem is outside the profile")

    providers = {}
    contracts = {}
    requirements = {}
    configured = {}
    approved = _unique(
        profile.reviewed_capabilities,
        _capability_key,
        "reviewed capability",
    )
    declared = {}
    for subsystem_id in sorted(entries):
        entry = entries[subsystem_id]
        manifest = entry.manifest
        _identifier(subsystem_id, namespaced=True)
        if type(manifest.manifest_version) is not int or manifest.manifest_version != 1:
            raise InvalidComposition("unsupported manifest schema")
        for version in (manifest.implementation_version, entry.factory_version):
            if type(version) is not str or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
                raise InvalidComposition("invalid implementation or factory version")
        if not callable(entry.factory) or type(manifest.startup_class) is not StartupClass:
            raise InvalidComposition("invalid factory or startup class")
        if subsystem_id in disabled_ids and manifest.startup_class is StartupClass.CORE:
            raise InvalidComposition("cannot disable a core subsystem")
        configured[subsystem_id] = _configuration(manifest, options.get(subsystem_id, {}))

        offered = set()
        for contract in manifest.provides:
            _identifier(contract.service_id, namespaced=True)
            _version(contract.version)
            if not isinstance(contract.interface, type) or not getattr(contract.interface, "_is_protocol", False):
                raise InvalidComposition("service interface must be a Python Protocol")
            if providers.setdefault(contract.service_id, subsystem_id) != subsystem_id:
                raise InvalidComposition("duplicate service provider")
            key = (contract.service_id, contract.version)
            if key in contracts:
                raise InvalidComposition("duplicate service contract")
            contracts[key] = contract
            offered.add(contract.service_id)

        for cap in manifest.capabilities:
            key = _capability_key(cap)
            if cap.service_id not in offered or key in declared or approved.get(key) != cap:
                raise InvalidComposition("unreviewed or ambiguous capability declaration")
            declared[key] = cap

        for slot, dependency in _unique(manifest.requires, lambda dep: dep.slot, "slot").items():
            _identifier(slot)
            _identifier(dependency.service_id, namespaced=True)
            _identifier(dependency.provider_id, namespaced=True)
            if dependency.provider_id not in entries:
                raise InvalidComposition("dependency names an unknown subsystem")
            if type(dependency.required) is not bool or not dependency.accepted_versions:
                raise InvalidComposition("invalid dependency declaration")
            for version in dependency.accepted_versions:
                _version(version)
            if len(set(dependency.accepted_versions)) != len(dependency.accepted_versions):
                raise InvalidComposition("duplicate accepted contract version")
            requirements[subsystem_id, slot] = dependency

    if declared.keys() != approved.keys():
        raise InvalidComposition("reviewed capability has no declaration")

    pins = _unique(profile.pins, lambda pin: (pin.subsystem_id, pin.slot), "binding pin")
    if pins.keys() - requirements.keys():
        raise InvalidComposition("binding pin names an unknown slot")

    dependencies = {subsystem_id: set() for subsystem_id in entries}
    bindings = {subsystem_id: [] for subsystem_id in entries}
    for (subsystem_id, slot), dependency in sorted(requirements.items()):
        pin = pins.get((subsystem_id, slot))
        owner = providers.get(dependency.service_id)
        provider_id = dependency.provider_id
        if owner is not None and owner != provider_id:
            raise InvalidComposition("service provider differs from reviewed owner")
        contract = None
        absence = Unavailability.MISSING_BINDING
        if pin is not None:
            _version(pin.version)
            if pin.provider_id != provider_id:
                raise InvalidComposition("binding pin differs from reviewed provider")
            if owner is not None:
                absence = Unavailability.INCOMPATIBLE_CONTRACT
                if pin.version in dependency.accepted_versions:
                    contract = contracts.get((dependency.service_id, pin.version))
        if contract is not None:
            dependencies[subsystem_id].add(provider_id)
            bindings[subsystem_id].append(Binding(slot, provider_id, contract))
        else:
            bindings[subsystem_id].append(Binding(slot, provider_id, absence=absence))

    plans = {}
    available_dependencies = {}
    for subsystem_id in _topological_order(dependencies):
        unavailable = Unavailability.DISABLED if subsystem_id in disabled_ids else None
        resolved = []
        for binding in bindings[subsystem_id]:
            if binding.contract is not None and plans[binding.provider_id].unavailable is not None:
                binding = Binding(binding.slot, binding.provider_id, absence=Unavailability.PROVIDER_UNAVAILABLE)
            resolved.append(binding)
            if unavailable is None and requirements[subsystem_id, binding.slot].required:
                unavailable = binding.absence

        plans[subsystem_id] = SubsystemPlan(subsystem_id, configured[subsystem_id], tuple(resolved), unavailable)
        if unavailable is None:
            available_dependencies[subsystem_id] = {
                binding.provider_id for binding in resolved if binding.contract is not None
            }

    return CompositionPlan(
        profile,
        tuple(plans[subsystem_id] for subsystem_id in sorted(plans)),
        tuple(_topological_order(available_dependencies)),
    )
