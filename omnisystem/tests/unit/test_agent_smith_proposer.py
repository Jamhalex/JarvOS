import copy

from omnisystem.packages.agent_smith.proposer import AgentSmith
from omnisystem.packages.core.kernel import state_machine as sm


def _consent() -> dict:
    return {
        "consent_receipt_id": "cr_001",
        "scope": "onboarding",
        "purpose": "state_transition",
        "retention": "session",
    }


def _setup_store(monkeypatch):
    store = {"snapshot": sm.default_snapshot(), "records": [], "audits": []}

    def fake_load() -> dict:
        return copy.deepcopy(store["snapshot"])

    def fake_persist(snapshot: dict) -> None:
        store["snapshot"] = copy.deepcopy(snapshot)

    def fake_store_record(record, **_kwargs):
        store["records"].append(record)
        return "record-1"

    def fake_audit(**kwargs):
        store["audits"].append(kwargs)
        return "audit-1"

    monkeypatch.setattr(sm, "load_snapshot", fake_load)
    monkeypatch.setattr(sm, "persist_snapshot", fake_persist)
    monkeypatch.setattr(sm, "store_record", fake_store_record)
    monkeypatch.setattr(sm, "log_audit", fake_audit)
    monkeypatch.setattr(sm, "load_core_access_token", lambda: "token")
    monkeypatch.setattr(sm, "_now", lambda: "2024-01-01T00:00:00+00:00")
    return store


def test_agent_smith_invalid_event_is_rejected_and_audited(monkeypatch):
    store = _setup_store(monkeypatch)
    machine = sm.StateMachine(access_token="token", caller="test")
    smith = AgentSmith()

    event = smith.propose_event(
        "enter_operational",
        consent=_consent(),
        context={},
        reason="invalid state transition",
        event_id="evt_invalid",
    )

    result = machine.apply_proposed_event(event, proposer="agent_smith")

    assert result["status"] == "rejected"
    assert store["audits"]
    assert store["audits"][0]["decision"] == "REFUSE"
    assert machine.snapshot["current_state"] == "INIT"
