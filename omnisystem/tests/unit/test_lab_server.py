import json

from omnisystem.tools import lab_server


def test_lab_server_payloads_json_serializable(monkeypatch):
    monkeypatch.delenv("OMNISYSTEM_EXPERIMENT", raising=False)
    json.dumps(lab_server.build_status_payload(), ensure_ascii=True)
    json.dumps(lab_server.build_audit_payload(3), ensure_ascii=True)
    json.dumps(lab_server.build_effects_payload(3), ensure_ascii=True)

    monkeypatch.setenv("OMNISYSTEM_EXPERIMENT", "frankenstein")
    json.dumps(lab_server.build_status_payload(), ensure_ascii=True)
    json.dumps(lab_server.build_audit_payload(3), ensure_ascii=True)
    json.dumps(lab_server.build_effects_payload(3), ensure_ascii=True)


def test_lab_server_intent_handler_serializable(monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "1")
    blocked = lab_server.build_intent_response("test")
    assert blocked["ok"] is False
    assert blocked["blocked_by_kill_switch"] is True
    json.dumps(blocked, ensure_ascii=True)

    monkeypatch.setenv("OMNISYSTEM_KILL_SWITCH", "0")

    def fake_run_intent(_: str):
        return {
            "mode": "frankenstein",
            "llm": "fallback",
            "proposal": "demo",
            "confidence": 0.0,
            "audit_event_id": None,
            "timestamp": "2024-01-01T00:00:00+00:00",
            "blocked_by_kill_switch": False,
        }

    monkeypatch.setattr(lab_server, "run_intent", fake_run_intent)
    payload = lab_server.build_intent_response("hello")
    assert payload["ok"] is True
    json.dumps(payload, ensure_ascii=True)
