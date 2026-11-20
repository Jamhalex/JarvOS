"""Adapters for legacy policy callers and their existing return formats."""

from tests.helpers.legacy.consent_audit import (
    create_consent as grant_receipt,
    get_consent,
    revoke_consent as revoke_receipt,
)
from jarvos.governance.ports import ConsentLedger
from jarvos.governance.service import AuthorizationRequest, GovernanceService, Operation


governance = GovernanceService(consent_store=ConsentLedger(get_consent, grant_receipt, revoke_receipt))


def evaluate_event(event, consent_id, actor_role, consent_scope):
    result = governance.authorize(AuthorizationRequest(
        Operation.EVENT, scope=consent_scope, actor_role=actor_role, phase="propose",
        inputs={"event": event, "consent_id": consent_id},
    )).legacy_dict()
    return {"confidence_used": 0.0, **result}


def evaluate_constitutional(action):
    return governance.authorize(AuthorizationRequest(
        Operation.CONSTITUTIONAL, phase="execute", inputs={"action": action},
    ))


def is_consent_valid(consent_id):
    return governance.authorize(AuthorizationRequest(
        Operation.CONSENT_STATUS, inputs={"consent_id": consent_id},
    )).allowed


def create_consent(purpose, scope, retention, source):
    return governance.grant_consent(purpose, scope, retention, source)


def revoke_consent(consent_id):
    return governance.revoke_consent(consent_id)



def evaluate_folder(event, consent_id, actor_role, consent_scope, mode):
    result = governance.authorize(AuthorizationRequest(
        Operation.FOLDER_INGEST, scope=consent_scope, actor_role=actor_role, phase="propose",
        inputs={"event": event, "consent_id": consent_id, "mode": mode},
    )).legacy_dict()
    return {"confidence_used": 0.0, **result}


def authorize_query(source):
    return governance.authorize(AuthorizationRequest(
        Operation.QUERY, phase="read", inputs={"source": source},
    ))


def authorize_audit_delete(target):
    return governance.authorize(AuthorizationRequest(
        Operation.AUDIT_DELETE, phase="administer", inputs={"target": target},
    ))
