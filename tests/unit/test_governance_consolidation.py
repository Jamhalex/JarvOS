from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.helpers.legacy_lifecycle import build_state_machine
from jarvos.governance.service import AuthorizationRequest, GovernanceService, Operation, Outcome
from jarvos.infrastructure.storage import lifecycle, records
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from tests.helpers.runtime import init_runtime_security


def authority_event():
    return {
        "event_id": "migration-authority",
        "event_type": "confirm_authority",
        "actor": {
            "actor_type": "user",
            "actor_id": "local",
            "auth_context": {"session": "s", "device": "local", "method": "test", "auth_strength": "local"},
        },
        "consent": {
            "consent_receipt_id": "legacy-receipt",
            "scope": "lifecycle",
            "purpose": "onboarding",
            "retention": "session",
        },
        "context": {"authority_acknowledged": True},
    }


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    init_runtime_security(str(tmp_path))
    return load_core_access_token()


def test_authorization_unavailable_is_refused():
    class UnavailableLedger:
        def get(self, consent_id):
            raise OSError("storage failure")

    service = GovernanceService(consent_store=UnavailableLedger())
    request = AuthorizationRequest(Operation.CONSENT_STATUS, inputs={"consent_id": "receipt"})
    result = service.authorize(request)
    assert result.outcome is Outcome.REFUSE
    assert result.reason_code == "authorization_unavailable"
    assert result.correlation_id == request.correlation_id
    assert result.audit_id is None


def test_unknown_operation_is_refused():
    result = GovernanceService().authorize(AuthorizationRequest("unregistered"))
    assert result.outcome is Outcome.REFUSE
    assert result.reason_code == "unknown_operation"


def test_interrupted_transition_repairs_existing_record_projection(runtime, monkeypatch):
    append_index = records._append_index

    def fail_index(*args, **kwargs):
        raise OSError("index unavailable")

    monkeypatch.setattr(records, "_append_index", fail_index)
    machine = build_state_machine(access_token=runtime)
    with pytest.raises(OSError, match="index unavailable"):
        machine.apply_event(authority_event())
    with pytest.raises(PermissionError, match="reconciliation required"):
        machine.enforce_action("request_limits")

    monkeypatch.setattr(records, "_append_index", append_index)
    replay = build_state_machine(access_token=runtime).apply_event(authority_event())
    assert replay["current_state"] == "AUTHORITY_CONFIRMED"
    assert len(replay["pending_effects"]) == 1
    entries = records.list_records({"type": "STATE_TRANSITION"}, access_token=runtime)
    assert len(entries) == 1
    assert "_transition_audit_intent" not in lifecycle.load_snapshot()


def test_concurrent_replay_has_one_transition(runtime):
    def submit():
        return build_state_machine(access_token=runtime).apply_event(authority_event())

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(submit)
        second = executor.submit(submit)
        assert first.result() == second.result()

    assert len(records.list_records({"type": "STATE_TRANSITION"}, access_token=runtime)) == 1
    assert len(lifecycle.load_snapshot()["pending_effects"]) == 1


def test_status_uses_persisted_state_for_authorization(runtime):
    snapshot = {"current_state": "PAUSED", "pending_effects": [{"effect_id": "old"}]}
    lifecycle.persist_snapshot(snapshot)
    machine = build_state_machine(access_token=runtime)
    assert machine.get_status_projection()["paused"]
    lifecycle.persist_snapshot({"current_state": "REVOKED"})
    with pytest.raises(PermissionError):
        machine.get_status_projection()
    assert machine.get_audit_tail() == []


def test_failed_mandatory_action_audit_prevents_allow():
    from jarvos.governance.kernel import action_gate

    def audit_unavailable(**entry):
        assert entry["decision"] == "ALLOW"
        raise OSError("disk unavailable")

    inputs = action_gate.ActionGateInputs(
        is_consent_valid=lambda _: True,
        get_consent=lambda _: {"scope": "local"},
        log_audit=audit_unavailable,
        get_mode=lambda: "FREE",
        get_site=lambda _: {},
        create_site=lambda _: {},
        load_active_pack=lambda: {},
        is_allowed=lambda *_: False,
    )
    service = GovernanceService(action_inputs=inputs)
    result = service.authorize(AuthorizationRequest(
        Operation.ACTION,
        phase="execute",
        inputs={"action_request": {
            "action_type": "EXPORT_AUDIT_LOG", "consent_id": "existing",
            "scope": "local", "confidence": 1.0,
        }},
    ))
    assert result.outcome is Outcome.REFUSE
    assert result.reason_code == "authorization_unavailable"
    assert result.audit_id is None
