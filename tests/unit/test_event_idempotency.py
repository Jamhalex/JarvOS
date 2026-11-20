import os

import pytest

from tests.helpers.legacy_lifecycle import build_state_machine
from jarvos.infrastructure.storage import lifecycle as lifecycle_store, records
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.governance.kernel import state_machine as sm
from tests.helpers.runtime import init_runtime_security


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


def _setup_runtime(tmp_path) -> None:
    os.environ["OMNISYSTEM_RUNTIME_DIR"] = str(tmp_path)
    init_runtime_security(str(tmp_path))


def _event(event_id: str) -> dict:
    return {
        "event_type": "confirm_authority",
        "event_id": event_id,
        "actor": _actor(),
        "consent": _consent(),
        "context": {"authority_acknowledged": True},
        "reason": "test",
    }


def _run_outbox(machine: sm.StateMachine, executor) -> None:
    for effect in list(machine.snapshot.get("pending_effects", [])):
        if effect.get("status") != "pending":
            continue
        executor(effect)
        machine.commit_effect(effect["effect_id"], "success", _actor(), _consent())


def test_duplicate_event_id_is_ignored_no_double_transition(tmp_path):
    _setup_runtime(tmp_path)
    token = load_core_access_token()
    machine = build_state_machine(access_token=token, caller="test")
    event = _event("evt1")

    first = machine.apply_event(event)
    second = machine.apply_event(event)

    assert first["current_state"] == "AUTHORITY_CONFIRMED"
    assert second["current_state"] == "AUTHORITY_CONFIRMED"
    assert len(first["state_history"]) == 1
    assert len(second["state_history"]) == 1
    os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


def test_duplicate_event_id_does_not_duplicate_audit_entries(tmp_path, monkeypatch):
    _setup_runtime(tmp_path)
    token = load_core_access_token()
    calls = []

    def fake_store(record, **_kwargs):
        calls.append(record)
        return "record-1"

    monkeypatch.setattr(records, "store_record", fake_store)
    machine = build_state_machine(access_token=token, caller="test")
    event = _event("evt2")

    machine.apply_event(event)
    machine.apply_event(event)

    assert len(calls) == 1
    os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


def test_duplicate_event_id_does_not_duplicate_side_effects(tmp_path):
    _setup_runtime(tmp_path)
    token = load_core_access_token()
    machine = build_state_machine(access_token=token, caller="test")
    event = _event("evt3")
    runs = {"count": 0}

    def executor(_effect):
        runs["count"] += 1

    machine.apply_event(event)
    _run_outbox(machine, executor)

    machine.apply_event(event)
    _run_outbox(machine, executor)

    assert runs["count"] == 1
    os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


def test_replay_after_partial_failure_is_safe(tmp_path, monkeypatch):
    _setup_runtime(tmp_path)
    token = load_core_access_token()
    event = _event("evt4")
    original_persist = lifecycle_store.persist_snapshot
    calls = {"count": 0}

    def flaky_persist(snapshot: dict) -> None:
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("boom")
        original_persist(snapshot)

    monkeypatch.setattr(lifecycle_store, "persist_snapshot", flaky_persist)
    machine = build_state_machine(access_token=token, caller="test")
    with pytest.raises(RuntimeError):
        machine.apply_event(event)

    monkeypatch.setattr(lifecycle_store, "persist_snapshot", original_persist)
    machine_retry = build_state_machine(access_token=token, caller="test")
    result = machine_retry.apply_event(event)

    effects = [effect for effect in result["pending_effects"] if effect.get("linked_event_id") == "evt4"]
    assert result["current_state"] == "AUTHORITY_CONFIRMED"
    assert len(effects) == 1
    os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
