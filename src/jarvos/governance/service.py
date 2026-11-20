"""Canonical decision boundary for the registered compatibility policies."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional
from uuid import uuid4

from jarvos.governance.kernel import action_gate, policy
from jarvos.governance.ports import ConsentStore


class Operation(Enum):
    ACTION = "action"
    AIRLOCK = "airlock"
    AUTOMATION = "automation"
    EVENT = "event"
    FOLDER_INGEST = "folder_ingest"
    QUERY = "query"
    AUDIT_DELETE = "audit_delete"
    TARGET = "target"
    CONSTITUTIONAL = "constitutional"
    CONSENT_STATUS = "consent_status"
    LIFECYCLE_READ = "lifecycle_read"
    LIFECYCLE_ACTION = "lifecycle_action"


class Outcome(str, Enum):
    ALLOW = "ALLOW"
    REFUSE = "REFUSE"
    DEGRADE = "DEGRADE"
    REQUIRE_CONSENT = "REQUIRE_CONSENT"
    REQUIRE_CONFIRMATION = "REQUIRE_CONFIRMATION"


@dataclass(frozen=True)
class AuthorizationRequest:
    operation: Operation
    purpose: str = ""
    scope: str = ""
    retention: str = ""
    actor_role: str = ""
    phase: str = ""
    correlation_id: str = field(default_factory=lambda: uuid4().hex)
    inputs: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuthorizationResult:
    outcome: Outcome
    reason_code: str
    reason: str
    correlation_id: str
    phase: str
    decision_id: str = field(default_factory=lambda: uuid4().hex)
    audit_id: Optional[str] = None
    obligations: tuple = ()
    policy_revision: Optional[str] = None
    lifecycle_revision: Optional[int] = None
    legacy: Mapping[str, Any] = field(default_factory=dict)

    @property
    def allowed(self) -> bool:
        return self.outcome == Outcome.ALLOW

    def legacy_dict(self) -> dict:
        return {**self.legacy, "decision": self.outcome.value, "reason": self.reason}


class GovernanceService:
    def __init__(self, *, action_inputs=None, consent_store: Optional[ConsentStore] = None):
        self.action_inputs = action_inputs
        self.consent_store = consent_store

    def grant_consent(self, purpose: str, scope: str, retention: str, source: str) -> str:
        return self.consent_store.grant(purpose, scope, retention, source)

    def revoke_consent(self, consent_id: str) -> bool:
        return self.consent_store.revoke(consent_id)

    def authorize(self, request: AuthorizationRequest) -> AuthorizationResult:
        try:
            raw = self._evaluate(request)
            outcome = Outcome(raw["decision"])
            code = raw.get("reason_code", outcome.value.lower())
        except PermissionError as exc:
            raw = {"reason": str(exc)}
            outcome, code = Outcome.REFUSE, "permission_denied"
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
            raw = {"reason": "Authorization inputs or persistence unavailable"}
            outcome, code = Outcome.REFUSE, "authorization_unavailable"
        return AuthorizationResult(
            outcome, code, raw["reason"], request.correlation_id, request.phase,
            audit_id=raw.get("audit_id"), legacy=raw,
        )

    def _evaluate(self, request: AuthorizationRequest) -> dict:
        args = request.inputs
        operation = request.operation
        if operation == Operation.ACTION:
            return action_gate.evaluate_action(**args, actor_role=request.actor_role, inputs=self.action_inputs)
        if operation == Operation.AIRLOCK and request.phase in ("approve", "execute"):
            return action_gate.evaluate_airlock_action(
                **args, actor_role=request.actor_role, phase=request.phase, inputs=self.action_inputs,
            )
        if operation == Operation.AUTOMATION and request.phase == "execute":
            return action_gate.evaluate_automation(**args, inputs=self.action_inputs)
        if operation == Operation.EVENT:
            return policy.evaluate_event(**args, actor_role=request.actor_role, consent_scope=request.scope)
        if operation == Operation.FOLDER_INGEST:
            return policy.evaluate_folder_policy(**args, actor_role=request.actor_role, consent_scope=request.scope)
        if operation == Operation.TARGET:
            allowed = self.action_inputs.is_allowed(args["method"], args["url"])
            return {
                "decision": "ALLOW" if allowed else "REFUSE",
                "reason": "Target allowlisted" if allowed else "Target not allowlisted",
            }
        if operation == Operation.QUERY:
            if args["source"] != "agent_smith":
                return {"decision": "REFUSE", "reason": "Rejected: input must be routed by Agent Smith"}
            return {"decision": "ALLOW", "reason": "Query source accepted"}
        if operation == Operation.AUDIT_DELETE:
            if not args["target"].get("deletable", False):
                return {"decision": "REFUSE", "reason": "Not deletable"}
            return {"decision": "ALLOW", "reason": "Audit record is deletable"}
        if operation == Operation.CONSTITUTIONAL:
            decision = policy.PolicyEngine().evaluate(args["action"])
            return {
                "decision": "ALLOW" if decision.allowed else "REFUSE",
                "reason": decision.reason,
                "timestamp": decision.timestamp,
            }
        if operation == Operation.CONSENT_STATUS:
            receipt = self.consent_store.get(args["consent_id"])
            valid = bool(receipt) and receipt.get("status") != "revoked"
            return {
                "decision": "ALLOW" if valid else "REFUSE",
                "reason": "Consent valid" if valid else "Missing or invalid consent",
            }
        if operation in (Operation.LIFECYCLE_READ, Operation.LIFECYCLE_ACTION):
            check = args["gate"].enforce_read if operation == Operation.LIFECYCLE_READ else args["gate"].enforce_action
            check(args["state"], args["item"])
            return {"decision": "ALLOW", "reason": "Lifecycle policy check passed"}
        return {"decision": "REFUSE", "reason": "Unknown governance operation", "reason_code": "unknown_operation"}
