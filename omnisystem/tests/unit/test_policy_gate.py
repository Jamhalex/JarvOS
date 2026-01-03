import pytest

from omnisystem.packages.core.kernel.policy_gate import PolicyGate
from omnisystem.packages.core.kernel.state_machine import STATE_DEFINITIONS


def test_init_denies_user_data_read():
    gate = PolicyGate(STATE_DEFINITIONS)
    with pytest.raises(PermissionError):
        gate.enforce_read("INIT", "user_data")


def test_revoked_denies_all_except_audit():
    gate = PolicyGate(STATE_DEFINITIONS)

    gate.enforce_action("REVOKED", "audit_read")
    gate.enforce_read("REVOKED", "audit_log")

    with pytest.raises(PermissionError):
        gate.enforce_action("REVOKED", "execute_action")
    with pytest.raises(PermissionError):
        gate.enforce_action("REVOKED", "display_info")
    with pytest.raises(PermissionError):
        gate.enforce_read("REVOKED", "user_data")
