import copy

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


def _event(event_id: str, event_type: str, context: dict) -> dict:
    return {
        "event_type": event_type,
        "event_id": event_id,
        "actor": _actor(),
        "consent": _consent(),
        "context": context,
        "reason": "test",
    }


def _setup_store(monkeypatch):
    store = {"snapshot": sm.default_snapshot(), "records": []}

    def fake_load() -> dict:
        return copy.deepcopy(store["snapshot"])

    def fake_persist(snapshot: dict) -> None:
        store["snapshot"] = copy.deepcopy(snapshot)

    def fake_store_record(record, **_kwargs):
        store["records"].append(record)
        return "record-1"

    monkeypatch.setattr(lifecycle_store, "load_snapshot", fake_load)
    monkeypatch.setattr(lifecycle_store, "persist_snapshot", fake_persist)
    monkeypatch.setattr(records, "store_record", fake_store_record)
    monkeypatch.setattr(sm, "_now", lambda: "2024-01-01T00:00:00+00:00")
    return store


def _run_outbox(machine: sm.StateMachine, executor) -> None:
    for effect in list(machine.snapshot.get("pending_effects", [])):
        if effect.get("status") != "pending":
            continue
        executor(effect)
        machine.commit_effect(effect["effect_id"], "success", _actor(), _consent())


def test_replay_same_event_id_multiple_times(monkeypatch):
    store = _setup_store(monkeypatch)
    machine = build_state_machine(access_token="token", caller="test")
    event = _event("evt_replay", "confirm_authority", {"authority_acknowledged": True})

    for _ in range(3):
        snapshot = machine.apply_event(event)

    assert snapshot["current_state"] == "AUTHORITY_CONFIRMED"
    assert len(snapshot["pending_effects"]) == 1
    assert len(store["records"]) == 1


def test_crash_between_pending_effects_and_commit(monkeypatch):
    store = _setup_store(monkeypatch)
    machine = build_state_machine(access_token="token", caller="test")
    event = _event("evt_crash", "confirm_authority", {"authority_acknowledged": True})

    machine.apply_event(event)

    machine_replay = build_state_machine(access_token="token", caller="test")
    machine_replay.apply_event(event)

    runs = {"count": 0}

    def executor(_effect):
        runs["count"] += 1

    _run_outbox(machine_replay, executor)

    pending = [
        effect
        for effect in machine_replay.snapshot.get("pending_effects", [])
        if effect.get("linked_event_id") == "evt_crash"
    ]
    transition_records = [
        record
        for record in store["records"]
        if record.get("payload", {}).get("event_type") == "confirm_authority"
    ]
    assert len(pending) == 1
    assert runs["count"] == 1
    assert len(transition_records) == 1


def test_replay_after_error_safe(monkeypatch):
    store = _setup_store(monkeypatch)
    machine = build_state_machine(access_token="token", caller="test")
    event = _event("evt_err", "enter_error_safe", {})

    machine.apply_event(event)
    recorded = len(store["records"])

    snapshot = machine.apply_event(event)

    assert snapshot["current_state"] == "ERROR_SAFE"
    assert len(store["records"]) == recorded


def test_replay_after_paused(monkeypatch):
    store = _setup_store(monkeypatch)
    machine = build_state_machine(access_token="token", caller="test")
    event = _event("evt_pause", "pause_system", {})

    machine.apply_event(event)
    recorded = len(store["records"])

    snapshot = machine.apply_event(event)

    assert snapshot["current_state"] == "PAUSED"
    assert len(snapshot["pending_effects"]) == 1
    assert len(store["records"]) == recorded
