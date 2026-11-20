"""Explicit lifecycle composition for legacy snapshot and policy fixtures."""

from functools import partial

from jarvos.governance.kernel.state_machine import StateMachine, StateMachinePorts
from jarvos.governance.ports import LifecycleStore
from jarvos.infrastructure.storage import lifecycle, records
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.infrastructure.storage.audit_journal import log_audit


def build_state_machine(access_token=None, caller="jarvos", source="jarvos_state_machine"):
    token = access_token or load_core_access_token()
    record = partial(records.store_record, access_token=token, caller=caller, reconcile=True)
    store = lifecycle.LocalLifecycleStore(record)
    return StateMachine(StateMachinePorts(
        load_snapshot=store.load_legacy_snapshot,
        persist_snapshot=store.persist_processing,
        record_transition=record,
        store=LifecycleStore(store.transaction, store.commit, store.read),
        read_audit_tail=lifecycle.read_audit_tail,
        audit_rejection=log_audit,
    ), source=source)
