"""Explicit fixture-only exact-item disclosure with a final canonical check."""

from contextlib import contextmanager
from typing import Callable, ContextManager, Mapping

from jarvos.application.local_reads import item_binding
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore


@contextmanager
def exact_item_disclosure(
    store: LocalEnforcementStore,
    token: str,
    record_id: str,
    receipt: str,
    *,
    state_provider: Callable[[], str],
    reader: Callable[..., Mapping | None],
    writer_lock: Callable[[], ContextManager],
):
    """Yield content only inside a caller-held response handoff boundary.

    The reader must be an inert internal fixture. This is never selected by
    installed production routes; the caller must explicitly supply all ports.
    """
    if not store.temporal_validation:
        raise PermissionError("TEMPORAL_EVIDENCE_UNAVAILABLE")
    binding = item_binding(record_id)
    with writer_lock():
        # Admission is deliberately non-transferable to the final release.
        store.authorize_bound_read(token, state_provider(), receipt, **binding)
        record = reader(record_id, caller="core_api")
        if record is not None and (
            not isinstance(record, Mapping) or record.get("record_id") != record_id
        ):
            raise ValueError("Record identity mismatch")
        # A distinct transaction captures fresh evidence after retrieval.
        audit_id = store.authorize_bound_read(token, state_provider(), receipt, **binding)
        result = ((200, {"item": record, "audit_id": audit_id}) if record is not None
                  else (404, {"error": "Not found"}))
        yield result
