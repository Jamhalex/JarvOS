import copy
import uuid

from typing import Optional

import pytest

from tests.helpers.legacy_lifecycle import build_state_machine
from jarvos.infrastructure.storage import lifecycle as lifecycle_store, records
from jarvos.governance.kernel import state_machine as sm


def _actor() -> dict:
    return {
        "actor_type": "user",
        "actor_id": "user-1",
        "auth_context": {
            "session": "sess-1",
            "device": "laptop",
            "method": "local",
            "auth_strength": "strong",
        },
    }


def _consent() -> dict:
    return {
        "consent_receipt_id": "cr_001",
        "scope": "onboarding",
        "purpose": "state_transition",
        "retention": "session",
    }


def _event(event_type: str, context: Optional[dict] = None, event_id: Optional[str] = None) -> dict:
    return {
        "event_type": event_type,
        "event_id": event_id or f"evt_{uuid.uuid4().hex}",
        "actor": _actor(),
        "consent": _consent(),
        "context": context or {},
        "reason": "test",
    }


def _build_machine(monkeypatch):
    persisted = []
    calls = []

    def fake_persist(snapshot: dict) -> None:
        persisted.append(copy.deepcopy(snapshot))
        calls.append("persist")

    def fake_load() -> dict:
        if persisted:
            return copy.deepcopy(persisted[-1])
        return sm.default_snapshot()

    monkeypatch.setattr(lifecycle_store, "persist_snapshot", fake_persist)
    monkeypatch.setattr(records, "store_record", lambda *args, **kwargs: None)
    monkeypatch.setattr(lifecycle_store, "load_snapshot", fake_load)
    monkeypatch.setattr(sm, "_now", lambda: "2024-01-01T00:00:00+00:00")

    machine = build_state_machine(access_token="token", caller="test")
    return machine, persisted, calls


def _run_outbox(machine: sm.StateMachine, executor) -> None:
    for effect in list(machine.snapshot.get("pending_effects", [])):
        try:
            executor(effect)
            machine.commit_effect(effect["effect_id"], "success", _actor(), _consent())
        except Exception:
            machine.commit_effect(effect["effect_id"], "failed", _actor(), _consent())
            machine.apply_event(_event("enter_error_safe"))


def test_pending_effects_persisted_before_execution(monkeypatch):
    machine, _persisted, calls = _build_machine(monkeypatch)
    machine.apply_event(_event("confirm_authority", {"authority_acknowledged": True}))

    def executor(_effect):
        calls.append("execute")

    _run_outbox(machine, executor)

    assert "persist" in calls
    assert "execute" in calls
    assert calls.index("persist") < calls.index("execute")


def test_failed_effect_marks_failed_and_enters_safe_state(monkeypatch):
    machine, _persisted, _calls = _build_machine(monkeypatch)
    machine.apply_event(_event("confirm_authority", {"authority_acknowledged": True}))

    def executor(_effect):
        raise RuntimeError("boom")

    _run_outbox(machine, executor)

    effect = machine.snapshot["pending_effects"][0]
    assert effect["status"] == "failed"
    assert machine.snapshot["current_state"] == "ERROR_SAFE"


def test_compensation_runs_only_when_compensable(monkeypatch):
    machine, _persisted, _calls = _build_machine(monkeypatch)
    machine.apply_event(_event("confirm_authority", {"authority_acknowledged": True}))
    effect_id = machine.snapshot["pending_effects"][0]["effect_id"]

    result = machine.effect_compensation(effect_id, _actor(), _consent(), "test")
    pending = result["pending_effects"]
    compensation = next(effect for effect in pending if effect.get("effect_name") == "compensate_effect")
    assert compensation["linked_effect_id"] == effect_id

    with pytest.raises(sm.TransitionError):
        machine.effect_compensation("missing-effect", _actor(), _consent(), "test")


def test_commit_is_idempotent_per_effect_id(monkeypatch):
    machine, _persisted, _calls = _build_machine(monkeypatch)
    machine.apply_event(_event("confirm_authority", {"authority_acknowledged": True}))
    effect_id = machine.snapshot["pending_effects"][0]["effect_id"]

    first = machine.commit_effect(effect_id, "success", _actor(), _consent())
    second = machine.commit_effect(effect_id, "success", _actor(), _consent())

    assert len(first["pending_effects"]) == len(second["pending_effects"])
    statuses = [effect["status"] for effect in second["pending_effects"] if effect["effect_id"] == effect_id]
    assert statuses == ["success"]
