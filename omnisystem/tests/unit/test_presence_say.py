from omnisystem.tools import lab_server


def test_presence_endpoint_returns_orb_state_and_voice(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))
    payload = lab_server.build_presence_payload()
    presence = payload["presence"]
    assert payload["ok"] is True
    assert payload["system"] == "OmniSystem"
    assert payload["component"] == "JarvOS"
    assert presence["orb_state"]
    assert "voice" in presence
    assert presence["voice"]["line"]


def test_say_routes_wake_and_status(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("OMNISYSTEM_KILL_SWITCH", raising=False)
    wake = lab_server._handle_say({"text": "Jarvis wake", "dry_run": True})
    status = lab_server._handle_say({"text": "status", "dry_run": True})
    assert wake["interpreted_as"]["command_id"] == "jarvos.wake"
    assert status["interpreted_as"]["command_id"] == "jarvos.status"


def test_say_fallback_to_intent_when_unknown(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))

    def fake_run_intent(_: str, route: str = "", model: str = ""):
        return {
            "mode": "frankenstein",
            "llm": "fallback",
            "model": "fallback",
            "proposal": "demo",
            "confidence": 0.0,
            "audit_event_id": None,
            "timestamp": "2024-01-01T00:00:00+00:00",
            "blocked_by_kill_switch": False,
            "route": route,
        }

    monkeypatch.setattr(lab_server, "run_intent", fake_run_intent)
    response = lab_server._handle_say({"text": "hazlo elegante", "dry_run": True})
    assert response["interpreted_as"]["intent_route"] == "jarvos.intent"
    assert response["ok"] is True


def test_kill_switch_blocks_say_or_degrades_voice(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "1")
    response = lab_server._handle_say({"text": "wake", "dry_run": True})
    assert response["ok"] is False
    assert response["presence"]["orb_state"] == "error_safe"
    monkeypatch.delenv("OMNISYSTEM_KILL_SWITCH", raising=False)
