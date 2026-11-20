from dataclasses import replace
from threading import Event, Thread
from typing import Protocol, runtime_checkable

import pytest

from jarvos.application.microkernel.contracts import (
    BindingPin,
    CompositionProfile,
    ConfigurationOption,
    ContractVersion,
    Dependency,
    ProfileEntry,
    ServiceContract,
    StartupClass,
    SubsystemManifest,
)
from jarvos.application.microkernel.graph import InvalidComposition, Unavailability
from jarvos.application.microkernel.lifecycle import (
    AbsentBinding,
    Failure,
    LifecycleLimits,
    ServiceExport,
    ServiceUnavailable,
    State,
    SubsystemHooks,
    SyntheticKernel,
)


@runtime_checkable
class FixtureReader(Protocol):
    def read(self) -> str:
        ...


class Reader:
    def __init__(self, label):
        self.label = label

    def read(self):
        return self.label


PROVIDER = "demo.provider"
CONSUMER = "demo.consumer"
DOWNSTREAM = "demo.downstream"
OPTIONAL = "demo.optional"
PROTECTIVE = "demo.protective"
V1 = ContractVersion(1, 0)


def contract(name):
    return ServiceContract(name, V1, FixtureReader)


def fixture_entry(name, log, *, dependencies=(), start=None, stop=None, health=None,
                  observe=None, configuration_schema=()):
    def factory(inputs):
        log.append(("factory", name))
        if observe:
            observe(inputs)

        def initialize(deadline):
            log.append(("start", name))
            if start is not None:
                return start(deadline)
            return (ServiceExport(contract(name), Reader(name)),)

        def cleanup(deadline):
            log.append(("stop", name))
            if stop is not None:
                stop(deadline)

        return SubsystemHooks(initialize, health or (lambda _: True), cleanup)

    return ProfileEntry(
        SubsystemManifest(
            name, "1.0.0", StartupClass.OPTIONAL, provides=(contract(name),),
            requires=tuple(Dependency(slot, provider, provider, (V1,), required)
                           for slot, provider, required in dependencies),
            configuration_schema=configuration_schema,
        ),
        "1.0.0", factory,
    )


def profile(*entries):
    return CompositionProfile("demo.lifecycle", entries, tuple(
        BindingPin(entry.manifest.subsystem_id, dep.slot, dep.provider_id, V1)
        for entry in entries
        for dep in entry.manifest.requires
    ))


def status(kernel, name):
    return next(item for item in kernel.status() if item.subsystem_id == name)


def read(handle):
    with handle.admit() as port:
        return port.read()


def test_provider_initializes_first_and_shutdown_is_reverse_and_idempotent():
    log = []

    def observe(inputs):
        binding, = inputs.bindings
        assert binding.slot == "provider"
        assert read(binding.for_contract(contract(PROVIDER))) == PROVIDER

    composition = profile(
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),), observe=observe),
        fixture_entry(PROVIDER, log),
    )
    kernel = SyntheticKernel(composition)
    with pytest.raises(ServiceUnavailable):
        kernel.handle(PROVIDER, contract(PROVIDER))
    kernel.start()
    assert read(kernel.handle(CONSUMER, contract(CONSUMER))) == CONSUMER
    assert kernel.shutdown().complete
    assert kernel.shutdown().complete
    assert log == [
        ("factory", PROVIDER), ("start", PROVIDER),
        ("factory", CONSUMER), ("start", CONSUMER),
        ("stop", CONSUMER), ("stop", PROVIDER),
    ]
    with pytest.raises(RuntimeError, match="cannot be started again"):
        kernel.start()


def test_partial_initialization_unwinds_failed_consumer_before_provider():
    log = []
    acquired = []

    def fail(_):
        acquired.append("fixture")
        raise RuntimeError("fixture failure")

    def cleanup(_):
        assert acquired.pop() == "fixture"

    kernel = SyntheticKernel(profile(
        fixture_entry(PROVIDER, log),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),),
                      start=fail, stop=cleanup),
    ))
    kernel.start()
    assert status(kernel, CONSUMER).failure is Failure.START_FAILED
    assert acquired == []
    assert log[-1] == ("stop", CONSUMER)
    assert read(kernel.handle(PROVIDER, contract(PROVIDER))) == PROVIDER
    assert kernel.shutdown().complete
    assert log[-2:] == [("stop", CONSUMER), ("stop", PROVIDER)]


@pytest.mark.parametrize("bad_export", ["missing", "version", "object", "method", "duplicate"])
def test_export_contract_mismatch_withdraws_and_cleans_up(bad_export):
    log = []
    expected = contract(PROVIDER)
    port = Reader(PROVIDER)
    exports = {
        "missing": (),
        "version": (ServiceExport(replace(expected, version=ContractVersion(2, 0)), port),),
        "object": (ServiceExport(expected, object()),),
        "method": (ServiceExport(expected, type("BadPort", (), {"read": 123})()),),
        "duplicate": (ServiceExport(expected, port), ServiceExport(expected, port)),
    }
    kernel = SyntheticKernel(profile(fixture_entry(
        PROVIDER, log, start=lambda _: exports[bad_export],
    )))
    kernel.start()
    assert status(kernel, PROVIDER).failure is Failure.CONTRACT_MISMATCH
    assert log[-1] == ("stop", PROVIDER)
    assert kernel.shutdown().complete


@pytest.mark.parametrize("factory", [lambda: None, lambda _: object()])
def test_factory_mismatch_blocks_dependents_without_attempting_initialization(factory):
    log = []
    kernel = SyntheticKernel(profile(
        replace(fixture_entry(PROVIDER, log), factory=factory),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),)),
    ))
    kernel.start()
    assert status(kernel, PROVIDER).failure is Failure.FACTORY_FAILED
    assert status(kernel, CONSUMER).failure is Failure.PROVIDER_UNAVAILABLE
    assert log == []
    assert kernel.shutdown().complete


def test_invalid_static_configuration_never_calls_factory():
    log = []
    composition = profile(fixture_entry(
        PROVIDER, log, configuration_schema=(ConfigurationOption("limit", int),),
    ))
    with pytest.raises(InvalidComposition, match="configuration"):
        SyntheticKernel(composition, {PROVIDER: {"limit": True}})
    assert log == []


def test_startup_failure_propagates_and_leaves_optional_and_protective_services_ready():
    log = []
    optional_inputs = []
    entries = (
        fixture_entry(PROVIDER, log, start=lambda _: ()),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),)),
        fixture_entry(DOWNSTREAM, log, dependencies=(("consumer", CONSUMER, True),)),
        fixture_entry(OPTIONAL, log, dependencies=(("provider", PROVIDER, False),),
                      observe=optional_inputs.append),
        fixture_entry(PROTECTIVE, log),
    )
    kernel = SyntheticKernel(profile(*entries))
    kernel.start()
    for name in (CONSUMER, DOWNSTREAM):
        assert status(kernel, name).failure is Failure.PROVIDER_UNAVAILABLE
        assert ("factory", name) not in log
    binding, = optional_inputs[0].bindings
    assert binding.for_contract(contract(PROVIDER)) == AbsentBinding(Unavailability.PROVIDER_UNAVAILABLE)
    assert read(kernel.handle(OPTIONAL, contract(OPTIONAL))) == OPTIONAL
    assert read(kernel.handle(PROTECTIVE, contract(PROTECTIVE))) == PROTECTIVE
    assert kernel.shutdown().complete


@pytest.mark.parametrize("explode", [False, True])
def test_health_failure_revokes_existing_required_handles_and_reports_optional_absence(explode):
    log = []
    optional_inputs = []

    def health(_):
        if explode:
            raise RuntimeError("probe detail")
        return False

    kernel = SyntheticKernel(profile(
        fixture_entry(PROVIDER, log, health=health),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),)),
        fixture_entry(DOWNSTREAM, log, dependencies=(("consumer", CONSUMER, True),)),
        fixture_entry(OPTIONAL, log, dependencies=(("provider", PROVIDER, False),),
                      observe=optional_inputs.append),
        fixture_entry(PROTECTIVE, log),
    ))
    kernel.start()
    consumer = kernel.handle(CONSUMER, contract(CONSUMER))
    downstream = kernel.handle(DOWNSTREAM, contract(DOWNSTREAM))
    binding, = optional_inputs[0].bindings
    provider = binding.for_contract(contract(PROVIDER))
    assert read(provider) == PROVIDER
    assert kernel.check_health(PROVIDER).failure is Failure.HEALTH_FAILED
    for stale in (provider, consumer, downstream):
        with pytest.raises(ServiceUnavailable):
            read(stale)
    assert binding.for_contract(contract(PROVIDER)) == AbsentBinding(Unavailability.PROVIDER_UNAVAILABLE)
    assert read(kernel.handle(OPTIONAL, contract(OPTIONAL))) == OPTIONAL
    assert read(kernel.handle(PROTECTIVE, contract(PROTECTIVE))) == PROTECTIVE
    assert kernel.shutdown().complete
    stops = [name for action, name in log if action == "stop"]
    assert stops.index(PROVIDER) > max(stops.index(CONSUMER), stops.index(OPTIONAL))


def test_generations_are_distinct_and_old_handle_cannot_reopen():
    composition = profile(fixture_entry(PROVIDER, []))
    first = SyntheticKernel(composition)
    first.start()
    stale = first.handle(PROVIDER, contract(PROVIDER))
    assert first.shutdown().complete
    second = SyntheticKernel(composition)
    second.start()
    fresh = second.handle(PROVIDER, contract(PROVIDER))
    assert fresh.generation != stale.generation
    assert read(fresh) == PROVIDER
    with pytest.raises(ServiceUnavailable):
        read(stale)
    assert second.shutdown().complete


def test_concurrent_shutdown_closes_admission_and_preserves_active_call_resources():
    log = []
    admitted = Event()
    release = Event()
    seen = []

    def call(handle):
        with handle.admit() as port:
            admitted.set()
            if release.wait(2):
                seen.append(port.read())

    kernel = SyntheticKernel(profile(
        fixture_entry(PROVIDER, log),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),)),
        fixture_entry(PROTECTIVE, log),
    ))
    kernel.start()
    handle = kernel.handle(CONSUMER, contract(CONSUMER))
    thread = Thread(target=call, args=(handle,))
    thread.start()
    try:
        assert admitted.wait(1)
        report = kernel.shutdown(timeout=0.10)
        assert report.pending == (CONSUMER, PROVIDER)
        assert report.uncertain == ()
        assert ("stop", PROTECTIVE) in log
        assert ("stop", PROVIDER) not in log
        with pytest.raises(ServiceUnavailable):
            read(handle)
    finally:
        release.set()
        thread.join(2)
    assert seen == [CONSUMER]
    assert kernel.shutdown().complete
    assert kernel.shutdown().complete
    assert log[-2:] == [("stop", CONSUMER), ("stop", PROVIDER)]


def test_cooperative_start_deadline_never_publishes_late_export():
    log = []
    cancelled = Event()

    def start(deadline):
        Event().wait(deadline.remaining)
        if deadline.cancelled:
            cancelled.set()
        return (ServiceExport(contract(PROVIDER), Reader(PROVIDER)),)

    kernel = SyntheticKernel(profile(fixture_entry(PROVIDER, log, start=start)),
                             limits=LifecycleLimits(start=0.08))
    kernel.start()
    assert cancelled.wait(1)
    assert status(kernel, PROVIDER).failure is Failure.DEADLINE
    with pytest.raises(ServiceUnavailable):
        kernel.handle(PROVIDER, contract(PROVIDER))
    assert kernel.shutdown().complete
    assert log.count(("stop", PROVIDER)) == 1


def test_health_deadline_withdraws_even_when_probe_has_not_returned():
    log = []
    release = Event()

    def health(_):
        return release.wait(2)

    kernel = SyntheticKernel(profile(fixture_entry(PROVIDER, log, health=health)),
                             limits=LifecycleLimits(health=0.08))
    kernel.start()
    handle = kernel.handle(PROVIDER, contract(PROVIDER))
    try:
        assert kernel.check_health(PROVIDER).failure is Failure.DEADLINE
        assert not release.is_set()
        with pytest.raises(ServiceUnavailable):
            read(handle)
        assert kernel.shutdown(timeout=0.08).pending == (PROVIDER,)
        assert ("stop", PROVIDER) not in log
    finally:
        release.set()
    assert kernel.shutdown().complete


def test_stop_deadline_keeps_provider_open_until_late_cleanup_completes():
    log = []
    cancelled = Event()
    release = Event()

    def stop(deadline):
        Event().wait(deadline.remaining)
        if deadline.cancelled:
            cancelled.set()
        release.wait(2)

    kernel = SyntheticKernel(profile(
        fixture_entry(PROVIDER, log),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),), stop=stop),
        fixture_entry(PROTECTIVE, log),
    ), limits=LifecycleLimits(stop=0.06))
    kernel.start()
    try:
        assert kernel.shutdown(timeout=0.18).pending == (CONSUMER, PROVIDER)
        assert cancelled.wait(1)
        assert ("stop", PROTECTIVE) in log
    finally:
        release.set()
    assert kernel.shutdown().complete
    assert kernel.shutdown().complete
    assert log.count(("stop", CONSUMER)) == 1
    assert log[-1] == ("stop", PROVIDER)


def test_cleanup_exception_is_reported_and_never_retried():
    log = []

    def stop(_):
        raise RuntimeError("cleanup uncertain")

    kernel = SyntheticKernel(profile(
        fixture_entry(PROVIDER, log),
        fixture_entry(CONSUMER, log, dependencies=(("provider", PROVIDER, True),), stop=stop),
        fixture_entry("demo.a_independent", log),
    ))
    kernel.start()
    report = kernel.shutdown()
    assert report.pending == (PROVIDER,)
    assert report.uncertain == (CONSUMER,)
    assert not report.complete
    assert kernel.shutdown() == report
    assert ("stop", "demo.a_independent") in log
    assert log.count(("stop", CONSUMER)) == 1
    assert ("stop", PROVIDER) not in log


def test_shutdown_before_start_prevents_initialization():
    log = []
    kernel = SyntheticKernel(profile(fixture_entry(PROVIDER, log)))
    assert kernel.shutdown().complete
    assert status(kernel, PROVIDER).state is State.STOPPED
    with pytest.raises(RuntimeError, match="cannot be started again"):
        kernel.start()
    assert log == []


def test_shutdown_during_factory_wait_never_admits_or_initializes_late_factory():
    log = []
    entered = Event()
    release = Event()
    entry = fixture_entry(PROVIDER, log)

    def factory(inputs):
        entered.set()
        release.wait(2)
        return entry.factory(inputs)

    kernel = SyntheticKernel(profile(replace(entry, factory=factory)))
    starting = Thread(target=kernel.start)
    starting.start()
    try:
        assert entered.wait(1)
        assert kernel.shutdown(timeout=0.08).pending == (PROVIDER,)
        with pytest.raises(ServiceUnavailable):
            kernel.handle(PROVIDER, contract(PROVIDER))
    finally:
        release.set()
        starting.join(2)
    assert not starting.is_alive()
    assert kernel.shutdown().complete
    assert log == [("factory", PROVIDER)]
