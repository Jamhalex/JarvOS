"""Reviewed declarations for static composition."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Generic, Optional, Tuple, Type, TypeVar, Union


Port = TypeVar("Port")
OptionValue = Union[bool, int, str]


class StartupClass(Enum):
    CORE = "core"
    OPTIONAL = "optional"


@dataclass(frozen=True, order=True)
class ContractVersion:
    major: int
    minor: int


@dataclass(frozen=True)
class ServiceContract(Generic[Port]):
    service_id: str
    version: ContractVersion
    interface: Type[Port]


@dataclass(frozen=True)
class Dependency:
    slot: str
    service_id: str
    provider_id: str
    accepted_versions: Tuple[ContractVersion, ...]
    required: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "accepted_versions", tuple(self.accepted_versions))


@dataclass(frozen=True)
class BindingPin:
    subsystem_id: str
    slot: str
    provider_id: str
    version: ContractVersion


@dataclass(frozen=True)
class ConfigurationOption:
    name: str
    value_type: Type[OptionValue]
    required: bool = True
    choices: Tuple[OptionValue, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "choices", tuple(self.choices))


@dataclass(frozen=True)
class CapabilityDeclaration:
    service_id: str
    operation: str
    phase: str
    scope_category: str
    impact_floor: int
    data_obligations: Tuple[str, ...] = ()
    privacy_obligations: Tuple[str, ...] = ()
    event_schema: Optional[str] = None
    projection_type: Optional[str] = None

    def __post_init__(self) -> None:
        for field in ("data_obligations", "privacy_obligations"):
            object.__setattr__(self, field, tuple(getattr(self, field)))


@dataclass(frozen=True)
class SubsystemManifest:
    subsystem_id: str
    implementation_version: str
    startup_class: StartupClass
    manifest_version: int = 1
    provides: Tuple[ServiceContract[Any], ...] = ()
    requires: Tuple[Dependency, ...] = ()
    capabilities: Tuple[CapabilityDeclaration, ...] = ()
    configuration_schema: Tuple[ConfigurationOption, ...] = ()

    def __post_init__(self) -> None:
        for field in ("provides", "requires", "capabilities", "configuration_schema"):
            object.__setattr__(self, field, tuple(getattr(self, field)))


@dataclass(frozen=True)
class ProfileEntry:
    manifest: SubsystemManifest
    factory_version: str
    factory: Callable[..., object]


@dataclass(frozen=True)
class CompositionProfile:
    profile_id: str
    entries: Tuple[ProfileEntry, ...]
    pins: Tuple[BindingPin, ...] = ()
    reviewed_capabilities: Tuple[CapabilityDeclaration, ...] = ()

    def __post_init__(self) -> None:
        for field in ("entries", "pins", "reviewed_capabilities"):
            object.__setattr__(self, field, tuple(getattr(self, field)))
