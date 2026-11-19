"""Wire lifecycle governance to the guarded local storage adapters."""

from functools import partial
from typing import Optional

from jarvos.governance.consent_audit import log_audit
from jarvos.governance.kernel.state_machine import StateMachine, StateMachinePorts
from jarvos.infrastructure.storage import lifecycle, records
from jarvos.infrastructure.storage.access_guard import load_core_access_token


def build_state_machine(
    access_token: Optional[str] = None,
    caller: str = "jarvos",
    source: str = "jarvos_state_machine",
) -> StateMachine:
    token = access_token or load_core_access_token()
    ports = StateMachinePorts(
        load_snapshot=lifecycle.load_snapshot,
        persist_snapshot=lifecycle.persist_snapshot,
        record_transition=partial(records.store_record, access_token=token, caller=caller),
        read_audit_tail=lifecycle.read_audit_tail,
        audit_rejection=log_audit,
    )
    return StateMachine(ports, source=source)
