import argparse
import json
import os

from omnisystem.tools import frankenstein as cli


def test_cli_status_without_backend(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:1")

    exit_code = cli.status_command(argparse.Namespace())
    output = capsys.readouterr().out.strip()

    payload = json.loads(output)
    assert exit_code == cli.EXIT_OK
    assert "state" in payload
    assert "kill_switch" in payload
    assert "outbox_size" in payload
    assert payload["llm_available"] is False


def test_cli_chaos_respects_kill_switch_and_no_irreversible_effects(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    args = argparse.Namespace(rate=0.2, count=2, max_latency_ms=0.0)

    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "1")
    exit_code = cli.chaos_command(args)
    assert exit_code == cli.EXIT_REFUSE

    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "0")
    args = argparse.Namespace(rate=0.0, count=2, max_latency_ms=0.0)
    exit_code = cli.chaos_command(args)
    assert exit_code == cli.EXIT_OK

    outbox_dir = os.path.join(str(tmp_path), "outbox")
    if os.path.exists(outbox_dir):
        assert not os.listdir(outbox_dir)
