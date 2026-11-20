"""Explicit, process-local lifecycle for reviewed synthetic compositions."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from itertools import count
from math import isfinite
from threading import Condition, Lock, Thread
from time import monotonic
from typing import Any, Callable, Dict, Generic, Iterator, Optional, Tuple, Union, cast

from .contracts import CompositionProfile, OptionValue, Port, ServiceContract
from .graph import Unavailability, validate_profile


class ServiceUnavailable(RuntimeError):
    """Admission to the requested service generation is closed."""


class LifecycleBusy(RuntimeError):
    """Another explicit lifecycle operation is in progress."""


class State(Enum):
    DECLARED = "declared"
    STARTING = "starting"
    READY = "ready"
    UNAVAILABLE = "unavailable"
    STOPPING = "stopping"
    STOPPED = "stopped"


class Failure(Enum):
    FACTORY_FAILED = "factory_failed"
    START_FAILED = "start_failed"
    CONTRACT_MISMATCH = "contract_mismatch"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    HEALTH_FAILED = "health_failed"
    DEADLINE = "deadline"


@dataclass(frozen=True)
class Deadline:
    expires_at: float

    @property
    def remaining(self) -> float:
        return max(0.0, self.expires_at - monotonic())

    @property
    def cancelled(self) -> bool:
        return self.remaining == 0.0


@dataclass(frozen=True)
class LifecycleLimits:
    start: float = 1.0
    health: float = 1.0
    stop: float = 1.0

    def __post_init__(self) -> None:
        for seconds in (self.start, self.health, self.stop):
            _check_timeout(seconds)


def _check_timeout(seconds: float) -> None:
    if type(seconds) not in (int, float) or not isfinite(seconds) or seconds <= 0:
        raise ValueError("lifecycle deadlines must be positive and finite")


@dataclass(frozen=True)
class ServiceExport(Generic[Port]):
    contract: ServiceContract[Port]
    port: Port


@dataclass(frozen=True)
class SubsystemHooks:
    start: Callable[[Deadline], Tuple[ServiceExport[Any], ...]]
    health: Callable[[Deadline], bool]
    stop: Callable[[Deadline], None]


@dataclass(frozen=True)
class ServiceHandle(Generic[Port]):
    _kernel: "SyntheticKernel"
    _subsystem_id: str
    _contract: ServiceContract[Port]
    generation: int

    @contextmanager
    def admit(self) -> Iterator[Port]:
        """Lease the typed port for one call, with readiness checked at entry."""
        with self._kernel._admit(self._subsystem_id, self._contract, self.generation) as port:
            yield port


@dataclass(frozen=True)
class AbsentBinding:
    reason: Unavailability


@dataclass(frozen=True)
class DependencyBinding:
    slot: str
    value: Union[ServiceHandle[Any], AbsentBinding]

    def for_contract(self, contract: ServiceContract[Port]) -> Union[ServiceHandle[Port], AbsentBinding]:
        """Get this injected slot through its exact expected interface."""
        if isinstance(self.value, AbsentBinding):
            return self.value
        if self.value._contract != contract:
            raise ServiceUnavailable("binding contract mismatch")
        if not self.value._kernel._available(self.value):
            return AbsentBinding(Unavailability.PROVIDER_UNAVAILABLE)
        return cast(ServiceHandle[Port], self.value)


@dataclass(frozen=True)
class FactoryInputs:
    options: Tuple[Tuple[str, OptionValue], ...]
    bindings: Tuple[DependencyBinding, ...]


@dataclass(frozen=True)
class SubsystemStatus:
    subsystem_id: str
    state: State
    failure: Optional[Union[Failure, Unavailability]]


@dataclass(frozen=True)
class ShutdownReport:
    pending: Tuple[str, ...]
    uncertain: Tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not (self.pending or self.uncertain)


@dataclass
class _Job:
    value: Any = None
    finished: Optional[float] = None
    failed: bool = False


@dataclass
class _Subsystem:
    state: State = State.DECLARED
    failure: Optional[Union[Failure, Unavailability]] = None
    hooks: Optional[SubsystemHooks] = None
    ports: Dict[ServiceContract[Any], Any] = field(default_factory=dict)
    providers: Tuple[str, ...] = ()
    active: int = 0
    job: Optional[_Job] = None
    stop_started: bool = False
    cleanup_uncertain: bool = False


_generation_ids = count(1)
_generation_lock = Lock()


def _matches_protocol(interface, port) -> bool:
    # Runtime Protocol checks alone accept non-callable method attributes.
    if not getattr(interface, "_is_runtime_protocol", False) or not isinstance(port, interface):
        return False
    return all(
        callable(getattr(port, name, None))
        for base in interface.__mro__
        if getattr(base, "_is_protocol", False)
        for name, member in vars(base).items()
        if not name.startswith("_") and callable(member)
    )


def _validated_ports(contracts, exports):
    if type(exports) is not tuple:
        return None
    ports = {}
    for export in exports:
        if (type(export) is not ServiceExport or export.contract not in contracts
                or export.contract in ports
                or not _matches_protocol(export.contract.interface, export.port)):
            return None
        ports[export.contract] = export.port
    return ports if ports.keys() == set(contracts) else None


class SyntheticKernel:
    """One explicitly controlled composition generation with no runtime discovery."""

    def __init__(self, profile: CompositionProfile, configuration=None, *, disabled=(),
                 limits: LifecycleLimits = LifecycleLimits()) -> None:
        self._plan = validate_profile(profile, configuration, disabled=disabled)
        self._entries = {entry.manifest.subsystem_id: entry for entry in profile.entries}
        self._specs = {spec.subsystem_id: spec for spec in self._plan.subsystems}
        self._required = {
            subsystem_id: {dep.slot for dep in entry.manifest.requires if dep.required}
            for subsystem_id, entry in self._entries.items()
        }
        self._subsystems = {
            spec.subsystem_id: _Subsystem(
                State.DECLARED if spec.unavailable is None else State.UNAVAILABLE,
                spec.unavailable,
            )
            for spec in self._plan.subsystems
        }
        self._limits = limits
        self._changed = Condition()
        self._control = Lock()
        self._started = False
        self._closing = False
        with _generation_lock:
            self._generation = next(_generation_ids)

    def status(self) -> Tuple[SubsystemStatus, ...]:
        with self._changed:
            return tuple(
                SubsystemStatus(subsystem_id, node.state, node.failure)
                for subsystem_id, node in self._subsystems.items()
            )

    def _run(self, node: _Subsystem, hook, deadline: Deadline) -> Tuple[_Job, bool]:
        job = _Job()

        def run():
            try:
                job.value = hook(deadline)
            except BaseException:
                # Publish only a failure code. Never retain callback exception data.
                job.failed = True
            finally:
                with self._changed:
                    job.finished = monotonic()
                    self._changed.notify_all()

        with self._changed:
            node.job = job
        try:
            Thread(target=run, daemon=True).start()
        except RuntimeError:
            with self._changed:
                job.failed = True
                job.finished = monotonic()
        with self._changed:
            self._changed.wait_for(lambda: job.finished is not None, deadline.remaining)
            on_time = job.finished is not None and job.finished <= deadline.expires_at
            if job.finished is not None:
                node.job = None
            return job, on_time

    def _withdraw(self, subsystem_id: str, failure: Failure) -> None:
        """Called with the graph condition held. Preserve independent admission."""
        node = self._subsystems[subsystem_id]
        node.state, node.failure = State.UNAVAILABLE, failure
        for dependent in self._plan.startup_order:
            consumer = self._subsystems[dependent]
            if consumer.state not in (State.DECLARED, State.READY):
                continue
            if any(
                binding.slot in self._required[dependent]
                and binding.contract is not None
                and self._subsystems[binding.provider_id].state is State.UNAVAILABLE
                for binding in self._specs[dependent].bindings
            ):
                consumer.state = State.UNAVAILABLE
                consumer.failure = Failure.PROVIDER_UNAVAILABLE
        self._changed.notify_all()

    def _factory_inputs(self, subsystem_id: str) -> FactoryInputs:
        spec = self._specs[subsystem_id]
        bindings = []
        providers = set()
        for binding in spec.bindings:
            provider = self._subsystems[binding.provider_id]
            if binding.contract is not None and provider.state is State.READY:
                value = ServiceHandle(self, binding.provider_id, binding.contract, self._generation)
                providers.add(binding.provider_id)
            else:
                value = AbsentBinding(binding.absence or Unavailability.PROVIDER_UNAVAILABLE)
            bindings.append(DependencyBinding(binding.slot, value))
        self._subsystems[subsystem_id].providers = tuple(sorted(providers))
        return FactoryInputs(spec.options, tuple(bindings))

    def start(self) -> Tuple[SubsystemStatus, ...]:
        if not self._control.acquire(blocking=False):
            raise LifecycleBusy("lifecycle control is busy")
        try:
            with self._changed:
                if self._started or self._closing:
                    raise RuntimeError("composition generation cannot be started again")
                self._started = True
            for subsystem_id in self._plan.startup_order:
                with self._changed:
                    if self._closing:
                        break
                    node = self._subsystems[subsystem_id]
                    if node.state is not State.DECLARED:
                        continue
                    inputs = self._factory_inputs(subsystem_id)
                    node.state = State.STARTING
                self._start_one(subsystem_id, node, inputs)
            return self.status()
        finally:
            self._control.release()

    def _start_one(self, subsystem_id, node, inputs):
        entry = self._entries[subsystem_id]
        deadline = Deadline(monotonic() + self._limits.start)
        job, on_time = self._run(node, lambda _: entry.factory(inputs), deadline)
        hooks = job.value if on_time else None
        if not on_time:
            failure = Failure.DEADLINE
        elif job.failed or type(hooks) is not SubsystemHooks or not all(
            callable(hook) for hook in (hooks.start, hooks.health, hooks.stop)
        ):
            failure = Failure.FACTORY_FAILED
        else:
            with self._changed:
                can_start = not self._closing and not deadline.cancelled
                if can_start:
                    # Register cleanup before the first resource-acquiring hook.
                    node.hooks = hooks
            if not can_start:
                failure = Failure.DEADLINE
            else:
                job, on_time = self._run(
                    node, lambda token: self._initialize(hooks, entry, token), deadline
                )
                if not on_time:
                    failure = Failure.DEADLINE
                elif job.failed:
                    failure = Failure.START_FAILED
                elif job.value is None:
                    failure = Failure.CONTRACT_MISMATCH
                else:
                    with self._changed:
                        node.ports = job.value
                        node.state = State.STOPPING if self._closing else State.READY
                    return
        with self._changed:
            self._withdraw(subsystem_id, failure)
        self._cleanup(Deadline(monotonic() + self._limits.stop), draining=False)

    @staticmethod
    def _initialize(hooks, entry, token):
        exports = hooks.start(token)
        return _validated_ports(entry.manifest.provides, exports)

    def handle(self, subsystem_id: str, contract: ServiceContract[Port]) -> ServiceHandle[Port]:
        """Bind an exact, approved export at the explicit synthetic composition root."""
        with self._changed:
            self._require_port(subsystem_id, contract, self._generation)
            return ServiceHandle(self, subsystem_id, contract, self._generation)

    def _require_port(self, subsystem_id, contract, generation):
        node = self._subsystems.get(subsystem_id)
        if (self._closing or generation != self._generation or node is None
                or node.state is not State.READY or contract not in node.ports):
            raise ServiceUnavailable("service generation is unavailable")
        return node

    def _available(self, handle: ServiceHandle[Any]) -> bool:
        with self._changed:
            try:
                self._require_port(handle._subsystem_id, handle._contract, handle.generation)
            except ServiceUnavailable:
                return False
            return True

    @contextmanager
    def _admit(self, subsystem_id, contract, generation):
        with self._changed:
            node = self._require_port(subsystem_id, contract, generation)
            port = node.ports[contract]
            node.active += 1
        try:
            yield port
        finally:
            with self._changed:
                node.active -= 1
                self._changed.notify_all()

    def check_health(self, subsystem_id: str) -> SubsystemStatus:
        """Run one explicitly requested local probe and withdraw on failure."""
        if not self._control.acquire(blocking=False):
            raise LifecycleBusy("lifecycle control is busy")
        try:
            with self._changed:
                node = self._subsystems[subsystem_id]
                if self._closing or node.state is not State.READY:
                    return SubsystemStatus(subsystem_id, node.state, node.failure)
            deadline = Deadline(monotonic() + self._limits.health)
            job, on_time = self._run(node, node.hooks.health, deadline)
            with self._changed:
                if not on_time:
                    self._withdraw(subsystem_id, Failure.DEADLINE)
                elif job.failed or job.value is not True:
                    self._withdraw(subsystem_id, Failure.HEALTH_FAILED)
                return SubsystemStatus(subsystem_id, node.state, node.failure)
        finally:
            self._control.release()

    def shutdown(self, *, timeout: float = 2.0) -> ShutdownReport:
        """Close admission, drain work and attempt cleanup once per started hook."""
        _check_timeout(timeout)
        deadline = Deadline(monotonic() + timeout)
        with self._changed:
            self._closing = True
            for node in self._subsystems.values():
                if node.state is State.READY:
                    node.state = State.STOPPING
        if not self._control.acquire(timeout=deadline.remaining):
            with self._changed:
                return self._shutdown_report()
        try:
            self._cleanup(deadline, draining=True)
            with self._changed:
                return self._shutdown_report()
        finally:
            self._control.release()

    def _shutdown_report(self):
        pending = []
        uncertain = []
        for subsystem_id, node in self._subsystems.items():
            if node.cleanup_uncertain:
                uncertain.append(subsystem_id)
            elif node.hooks is not None or node.job is not None or node.state is State.STARTING:
                pending.append(subsystem_id)
        return ShutdownReport(tuple(pending), tuple(uncertain))

    def _cleanup(self, deadline: Deadline, *, draining: bool):
        while True:
            with self._changed:
                node = self._next_cleanup(draining)
                if node is None:
                    outstanding_work = any(
                        item.active or item.job is not None for item in self._subsystems.values()
                    )
                    if not draining or not outstanding_work or deadline.cancelled:
                        return
                    self._changed.wait(deadline.remaining)
                    continue
                if deadline.cancelled:
                    return
                node.stop_started = True
                if draining:
                    node.state = State.STOPPING
            stop_deadline = Deadline(min(deadline.expires_at, monotonic() + self._limits.stop))
            job, _ = self._run(node, node.hooks.stop, stop_deadline)
            with self._changed:
                if job.finished is not None:
                    self._finish_stop(node, job, draining)

    def _next_cleanup(self, draining):
        for node in self._subsystems.values():
            if node.job is not None and node.job.finished is not None:
                if node.stop_started:
                    self._finish_stop(node, node.job, draining)
                node.job = None
            if draining and node.job is None and node.hooks is None and not node.active:
                node.state = State.STOPPED

        protected = {
            provider
            for node in self._subsystems.values()
            if node.hooks is not None or node.job is not None
            for provider in node.providers
        }
        for subsystem_id in self._plan.shutdown_order:
            node = self._subsystems[subsystem_id]
            if (node.hooks is not None and not node.stop_started
                    and node.job is None and not node.active and subsystem_id not in protected
                    and (draining or node.state is State.UNAVAILABLE)):
                return node
        return None

    @staticmethod
    def _finish_stop(node, job, draining):
        if job.failed or job.value is not None:
            node.cleanup_uncertain = True
            return
        node.hooks = None
        node.ports.clear()
        if draining:
            node.state = State.STOPPED
