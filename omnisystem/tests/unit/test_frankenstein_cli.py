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
    args = argparse.Namespace(rate=0.2, count=2, max_latency_ms=0.0, seed=None)

    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "1")
    exit_code = cli.chaos_command(args)
    assert exit_code == cli.EXIT_REFUSE

    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "0")
    args = argparse.Namespace(rate=0.0, count=2, max_latency_ms=0.0, seed=None)
    exit_code = cli.chaos_command(args)
    assert exit_code == cli.EXIT_OK

    outbox_dir = os.path.join(str(tmp_path), "outbox")
    if os.path.exists(outbox_dir):
        assert not os.listdir(outbox_dir)


def test_cli_chaos_reports_failure_reasons_and_rate(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    args = argparse.Namespace(rate=0.35, count=200, max_latency_ms=0.0, seed=123)

    exit_code = cli.chaos_command(args)
    output = json.loads(capsys.readouterr().out.strip())

    assert exit_code == cli.EXIT_REFUSE
    assert output["total"] == 200
    assert output["failures"] == output["failure_reasons"].get("injected_failure", 0)
    assert 0.25 <= output["failure_rate"] <= 0.45


def test_frankenstein_run_intent_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:1")

    result = cli.run_intent("diagnostica el estado")

    assert result["llm"] == "fallback"
    assert isinstance(result["proposal"], str)
    assert result["proposal"].strip()
    assert result["blocked_by_kill_switch"] is False
