"""Test-only composition for a single existing governed item read."""

from jarvos.application.data_core_item_read import (
    EXACT_ITEM_READ,
    ExactItemReader,
    ItemReadRequest,
    ItemReadResponse,
)
from jarvos.application.local_reads import _read_resource
from jarvos.application.microkernel.contracts import (
    BindingPin,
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
from jarvos.application.owner_privacy import lifecycle_state, owner_token
from jarvos.infrastructure.storage.lifecycle import writer_lock


ITEM_PREFIX = "/data-core/items/"
PROVIDER = "fixture.governed-item-reader"
CONSUMER = "fixture.exact-item-service"
GOVERNED_READ = ServiceContract[ExactItemReader](
    "fixture.governed-item-read", EXACT_ITEM_READ.version, ExactItemReader,
)


class _GovernedItemReader:
    def read_item(self, request: ItemReadRequest) -> ItemReadResponse:
        with writer_lock():
            return _read_resource(
                owner_token(request.authorization), lifecycle_state(), ITEM_PREFIX,
                request.record_id, request.receipt,
            )


class _BoundItemReader:
    def __init__(self, governed_read: ServiceHandle[ExactItemReader]):
        self._governed_read = governed_read

    def read_item(self, request: ItemReadRequest) -> ItemReadResponse:
        return read_through(self._governed_read, request)


def read_through(handle: ServiceHandle[ExactItemReader], request: ItemReadRequest) -> ItemReadResponse:
    with handle.admit() as reader:
        return reader.read_item(request)


def _export(contract, reader):
    return SubsystemHooks(
        lambda _: (ServiceExport(contract, reader),),
        lambda _: True,
        lambda _: None,
    )


def _governed_factory(_inputs):
    return _export(GOVERNED_READ, _GovernedItemReader())


def _service_factory(inputs):
    slot, = inputs.bindings
    binding = slot.for_contract(GOVERNED_READ)
    if isinstance(binding, AbsentBinding):
        raise ServiceUnavailable("required item reader unavailable")
    return _export(EXACT_ITEM_READ, _BoundItemReader(binding))


PROFILE = CompositionProfile(
    "fixture.exact-item-read",
    (
        ProfileEntry(
            SubsystemManifest(PROVIDER, "1.0.0", StartupClass.OPTIONAL, provides=(GOVERNED_READ,)),
            "1.0.0", _governed_factory,
        ),
        ProfileEntry(
            SubsystemManifest(
                CONSUMER, "1.0.0", StartupClass.OPTIONAL, provides=(EXACT_ITEM_READ,),
                requires=(Dependency("reader", GOVERNED_READ.service_id, PROVIDER, (GOVERNED_READ.version,)),),
            ),
            "1.0.0", _service_factory,
        ),
    ),
    (BindingPin(CONSUMER, "reader", PROVIDER, GOVERNED_READ.version),),
)


def candidate_kernel(*, disabled=()) -> SyntheticKernel:
    return SyntheticKernel(PROFILE, disabled=disabled)
