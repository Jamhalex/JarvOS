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
    payload = lab_server.build_intent_response("hello")
    assert payload["ok"] is True
    json.dumps(payload, ensure_ascii=True)


def test_lab_server_stress_burst(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))

    def fake_run_intent(_: str, route: str = "", model: str = ""):
        return {
            "mode": "frankenstein",
            "llm": "fallback",
            "model": model or "fallback",
            "proposal": "demo",
            "confidence": 0.0,
            "audit_event_id": None,
            "timestamp": "2024-01-01T00:00:00+00:00",
            "blocked_by_kill_switch": False,
            "route": route,
        }

    monkeypatch.setattr(lab_server, "run_intent", fake_run_intent)
    payload = lab_server.run_stress_burst(6, mode="concurrent", concurrency=3)
    assert payload["ok"] is True
    assert payload["total"] == 6
    assert len(payload["results"]) == 6


def test_lab_server_stress_overload_degrades(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNISYSTEM_FRANKENSTEIN_DATA_DIR", str(tmp_path))

    def fake_run_intent(_: str, route: str = "", model: str = ""):
        return {
            "mode": "frankenstein",
            "llm": "ollama",
            "model": model or "llama3.1",
            "proposal": "demo",
            "confidence": 0.0,
            "audit_event_id": None,
            "timestamp": "2024-01-01T00:00:00+00:00",
            "blocked_by_kill_switch": False,
            "route": route,
        }

    monkeypatch.setattr(lab_server, "run_intent", fake_run_intent)
    monkeypatch.setattr(lab_server, "_current_in_flight", lambda: 8)
    payload = lab_server.run_stress_burst(4, mode="sequential", concurrency=2)
    degraded = [item for item in payload["results"] if item["outcome"] == "degraded"]
    assert degraded
    assert all(item["degrade_reason"] == "overload" for item in degraded)
