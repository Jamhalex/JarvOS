from omnisystem.tools import lab_server


def test_commands_catalog_payload():
    payload = lab_server.build_commands_payload()
    assert payload["ok"] is True
    assert payload["system"] == "OmniSystem"
    commands = payload["commands"]
    assert commands
    required = {"id", "name", "component", "description", "args_schema", "safety", "maps_to"}
    assert required.issubset(commands[0].keys())


def test_command_invoke_status_dry_run(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("OMNISYSTEM_KILL_SWITCH", raising=False)
    payload = lab_server._handle_command_invoke(
        {"command_id": "jarvos.status", "dry_run": True, "args": {}}
    )
    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["outcome"] in {"ok", "dry_run"}
    assert "result" in payload


def test_command_kill_switch_blocks(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "1")
    payload = lab_server._handle_command_invoke(
        {"command_id": "jarvos.wake", "dry_run": True, "args": {}}
    )
    assert payload["ok"] is False
    assert payload["outcome"] == "blocked"
    assert payload["result"]["blocked_by_kill_switch"] is True
    monkeypatch.delenv("OMNISYSTEM_KILL_SWITCH", raising=False)


def test_command_clear_memory_dry_run(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))
    payload = lab_server._handle_command_invoke(
        {"command_id": "datacore.clear_memory", "dry_run": True, "args": {}}
    )
    assert payload["ok"] is True
    assert payload["outcome"] == "dry_run"
