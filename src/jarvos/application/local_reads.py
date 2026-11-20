"""Owner-authorized reads of existing local configuration and exact Data Core items."""

import re

from jarvos.application.owner_privacy import lifecycle_state, owner_privacy_store
from jarvos.infrastructure.storage.data_access.data_core import get_memory_entry, get_record
from jarvos.infrastructure.storage.dsar import get_case
from jarvos.infrastructure.storage.lifecycle import writer_lock
from jarvos.infrastructure.storage.mode_state import get_mode
from jarvos.infrastructure.storage.policy_packs import diff_from_default, load_active_pack
from jarvos.infrastructure.storage.session_vault import get_preferences


RESOURCE_READS = {
    "/data-core/items/": ("item", "record_id", 64, "data-core.item.read", get_record),
    "/memory/log/": ("entry", "memory_id", 32, "memory.view", get_memory_entry),
    "/dsar/cases/": ("case", "case_id", 32, "dsar.case.read", lambda case_id, **_: get_case(case_id)),
}


def resource_binding(prefix, identifier):
    if prefix not in RESOURCE_READS:
        raise PermissionError("UNKNOWN_OPERATION")
    key, _, width, scope, _ = RESOURCE_READS[prefix]
    if not re.fullmatch(r"[0-9a-f]{%d}" % width, identifier, re.ASCII):
        raise PermissionError("Invalid record identifier")
    return {
        "operation": "data", "phase": "read",
        "resource": prefix + identifier, "purpose": f"inspect local {key}", "scopes": [scope],
    }


def item_binding(record_id):
    return resource_binding("/data-core/items/", record_id)


def _active_policy():
    pack = load_active_pack()
    return {"pack": pack, "diff": diff_from_default(pack)}


CONFIGURATION_READS = {
    "mode": lambda: {"mode": get_mode()},
    "policy": _active_policy,
    "session_preferences": lambda: {"preferences": get_preferences()},
}


def _read_configuration(token, state, operation):
    reader = CONFIGURATION_READS.get(operation)
    if reader is None:
        raise PermissionError("UNKNOWN_OPERATION")
    owner_privacy_store().authorize_session(token, operation, "read", state)
    return reader()


def read_configuration(token, operation):
    with writer_lock():
        return _read_configuration(token, lifecycle_state(), operation)


def _read_resource(token, state, prefix, identifier, receipt):
    binding = resource_binding(prefix, identifier)
    key, identifier_field, _, _, reader = RESOURCE_READS[prefix]
    audit_id = owner_privacy_store().authorize_bound_read(token, state, receipt, **binding)
    record = reader(identifier, caller="core_api")
    if record and record.get(identifier_field) != identifier:
        raise ValueError("Record identity mismatch")
    return (200, {key: record, "audit_id": audit_id}) if record else (404, {"error": "Not found"})



COLLECTION_KEYS = {"/data-core/items/": "items", "/memory/log/": "entries", "/dsar/cases/": "cases"}


def _read_collection(token, state, prefix, identifiers, receipts):
    if (
        not 1 <= len(identifiers) <= 25
        or len(identifiers) != len(receipts)
        or len(set(identifiers)) != len(identifiers)
    ):
        raise PermissionError("Exact record IDs and receipts required")
    bindings = [resource_binding(prefix, identifier) for identifier in identifiers]
    owner_privacy_store().authorize_bound_reads(token, state, zip(receipts, bindings))
    _, identifier_field, _, _, reader = RESOURCE_READS[prefix]
    records = []
    for identifier in identifiers:
        record = reader(identifier, caller="core_api")
        if record:
            if record.get(identifier_field) != identifier:
                raise ValueError("Record identity mismatch")
            records.append(record)
    return {COLLECTION_KEYS[prefix]: records}
