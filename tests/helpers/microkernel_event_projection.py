"""Closed test-only binding for the existing synthetic history read."""

from jarvos.application.lifecycle_history_read import (
    LIFECYCLE_HISTORY_READ,
    HistoryPage,
    HistoryRequest,
    LifecycleHistoryReader,
)
from jarvos.application.microkernel.contracts import (
    BindingPin,
    CapabilityDeclaration,
    CompositionProfile,
    Dependency,
    ProfileEntry,
    ServiceContract,
    StartupClass,
    SubsystemManifest,
)
from jarvos.application.microkernel.lifecycle import (
    AbsentBinding,
    ServiceExport,
    ServiceHandle,
    ServiceUnavailable,
    SubsystemHooks,
    SyntheticKernel,
)


PROVIDER = "fixture.governed-lifecycle-history"
CONSUMER = "fixture.lifecycle-history-view"
GOVERNED_HISTORY = ServiceContract[LifecycleHistoryReader](
    "fixture.governed-history-read", LIFECYCLE_HISTORY_READ.version, LifecycleHistoryReader,
)
CAPABILITY = CapabilityDeclaration(
    LIFECYCLE_HISTORY_READ.service_id, "audit", "read", "installation-system", 0,
    data_obligations=("canonical-lifecycle-lineage", "complete-fresh-checkpoint"),
    privacy_obligations=("current-exact-receipt", "mandatory-canonical-audit"),
    event_schema="lifecycle.transition_applied.v1", projection_type="lifecycle.history.v1",
)


class _ReadPort:
    def __init__(self, read):
        self._read = read

    def read_page(self, request: HistoryRequest) -> HistoryPage:
        return self._read(request)


def read_through(
    handle: ServiceHandle[LifecycleHistoryReader], request: HistoryRequest,
) -> HistoryPage:
    with handle.admit() as reader:
        return reader.read_page(request)


def _healthy(_deadline):
    return True


def _export(contract, read, health=_healthy):
    return SubsystemHooks(
        lambda _: (ServiceExport(contract, _ReadPort(read)),), health, lambda _: None,
    )


def projection_kernel(read_page, *, disabled=(), health=_healthy):
    # The caller supplies only the pre-existing authorized read method. Fixture
    # publication and replay preparation stay outside both factories.
    def provider_factory(_inputs):
        def governed_read(request):
            return read_page(request.token, request.receipt, offset=request.offset, limit=request.limit)

        return _export(GOVERNED_HISTORY, governed_read, health)

    def view_factory(inputs):
        slot, = inputs.bindings
        binding = slot.for_contract(GOVERNED_HISTORY)
        if isinstance(binding, AbsentBinding):
            raise ServiceUnavailable("required history reader unavailable")
        return _export(LIFECYCLE_HISTORY_READ, lambda request: read_through(binding, request))

    profile = CompositionProfile(
        "fixture.lifecycle-history",
        (
            ProfileEntry(
                SubsystemManifest(
                    PROVIDER, "1.0.0", StartupClass.OPTIONAL, provides=(GOVERNED_HISTORY,),
                ),
                "1.0.0", provider_factory,
            ),
            ProfileEntry(
                SubsystemManifest(
                    CONSUMER, "1.0.0", StartupClass.OPTIONAL, provides=(LIFECYCLE_HISTORY_READ,),
                    requires=(Dependency(
                        "history", GOVERNED_HISTORY.service_id, PROVIDER, (GOVERNED_HISTORY.version,),
                    ),),
                    capabilities=(CAPABILITY,),
                ),
                "1.0.0", view_factory,
            ),
        ),
        (BindingPin(CONSUMER, "history", PROVIDER, GOVERNED_HISTORY.version),),
        reviewed_capabilities=(CAPABILITY,),
    )
    return SyntheticKernel(profile, disabled=disabled)
