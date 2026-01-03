import os

from omnisystem.packages.core.data_access.guard import init_core_access_token
from omnisystem.packages.core.kernel.state_machine import load_snapshot, StateMachine


def test_kill_switch_forces_paused(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    init_core_access_token()
    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "1")

    machine = StateMachine(caller="test", source="test_frankenstein")
    status = machine.get_system_status()
    snapshot = load_snapshot()

    assert status["current_state"] == "PAUSED"
    assert snapshot.get("context", {}).get("paused") is True
    monkeypatch.delenv("OMNISYSTEM_KILL_SWITCH", raising=False)
