import copy

from tests.helpers import legacy_lifecycle as lifecycle_composition
from tests.helpers.legacy_lifecycle import build_state_machine
from jarvos.infrastructure.storage import lifecycle as lifecycle_store, records
from jarvos.infrastructure.connectors.agent_smith.proposer import AgentSmith
from jarvos.governance.kernel import state_machine as sm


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

    monkeypatch.setattr(lifecycle_store, "load_snapshot", fake_load)
    monkeypatch.setattr(lifecycle_store, "persist_snapshot", fake_persist)
    monkeypatch.setattr(records, "store_record", fake_store_record)
    monkeypatch.setattr(lifecycle_composition, "log_audit", fake_audit)
    monkeypatch.setattr(sm, "_now", lambda: "2024-01-01T00:00:00+00:00")
    return store


def test_agent_smith_invalid_event_is_rejected_and_audited(monkeypatch):
    store = _setup_store(monkeypatch)
    machine = build_state_machine(access_token="token", caller="test")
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
