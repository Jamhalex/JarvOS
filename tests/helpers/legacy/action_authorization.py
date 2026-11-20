"""Compose action decisions with the existing local runtime readers."""

from tests.helpers.legacy.consent_audit import get_consent, is_consent_valid, log_audit
from jarvos.governance import allowlist
from jarvos.governance.kernel import action_gate
from jarvos.governance.service import AuthorizationRequest, GovernanceService, Operation
from jarvos.infrastructure.storage.allowlist import load_allowlist
from jarvos.infrastructure.storage.mode_state import get_mode
from jarvos.infrastructure.storage.policy_packs import load_active_pack
from jarvos.infrastructure.storage.reputation import get_site, upsert_site


def _read_allowlist(method: str, url: str) -> bool:
    return allowlist.is_allowed(method, url, load_allowlist())


def _create_site(domain: str) -> dict:
    return upsert_site(domain, {})


inputs = action_gate.ActionGateInputs(
    get_mode=get_mode,
    get_site=get_site,
    create_site=_create_site,
    load_active_pack=load_active_pack,
    is_allowed=_read_allowlist,
    get_consent=get_consent,
    is_consent_valid=is_consent_valid,
    log_audit=log_audit,
)
governance = GovernanceService(action_inputs=inputs)


def _legacy_result(request):
    result = governance.authorize(request)
    return {**result.legacy_dict(), "audit_id": result.audit_id or ""}


def evaluate_action(action_request, actor_role="jarvos"):
    return _legacy_result(AuthorizationRequest(
        Operation.ACTION, actor_role=actor_role, phase="execute",
        inputs={"action_request": action_request},
    ))


def evaluate_airlock_action(plan, capability, consent_id, actor_role, approval_token, phase):
    return _legacy_result(AuthorizationRequest(
        Operation.AIRLOCK, actor_role=actor_role, phase=phase,
        inputs={
            "plan": plan, "capability": capability, "consent_id": consent_id,
            "approval_token": approval_token,
        },
    ))



def evaluate_automation(plan, read_preferences):
    return governance.authorize(AuthorizationRequest(
        Operation.AUTOMATION, phase="execute",
        inputs={"plan": plan, "read_preferences": read_preferences},
    )).legacy_dict()



def is_allowed(method: str, url: str) -> bool:
    return governance.authorize(AuthorizationRequest(
        Operation.TARGET, phase="propose", inputs={"method": method, "url": url},
    )).allowed
