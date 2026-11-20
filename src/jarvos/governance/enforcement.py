"""Local enforcement rules. Legacy evaluator results alone never authorize a claim."""

from dataclasses import dataclass


SETUP = frozenset({"INIT", "AUTHORITY_CONFIRMED", "LIMITS_DEFINED", "RELATION_MODE_SET"})
MINIMAL = "MINIMAL_CORE_ACTIVE"
OPERATIONAL = "OPERATIONAL"
PAUSED = "PAUSED"
REVOKED = "REVOKED"
ERROR_SAFE = "ERROR_SAFE"
STATES = SETUP | {MINIMAL, OPERATIONAL, PAUSED, REVOKED, ERROR_SAFE}


@dataclass(frozen=True)
class Rule:
    states: frozenset
    roles: frozenset = frozenset({"owner"})
    privacy: bool = False


RULES = {
    ("static", "read"): Rule(STATES, frozenset({"owner", "agent", "unverified"})),
    ("audit", "read"): Rule(STATES, privacy=True),
    ("consent", "inspect"): Rule(frozenset({MINIMAL, OPERATIONAL, REVOKED}), privacy=True),
    ("consent", "withdraw"): Rule(frozenset({MINIMAL, OPERATIONAL, PAUSED, ERROR_SAFE, REVOKED}), privacy=True),
    ("personal_data", "delete"): Rule(frozenset({REVOKED}), privacy=True),
    ("consent", "grant"): Rule(SETUP | {MINIMAL, OPERATIONAL}),
    ("bootstrap", "read"): Rule(SETUP | {MINIMAL}),
    ("status", "read"): Rule(SETUP | {MINIMAL, OPERATIONAL, PAUSED, ERROR_SAFE}),
    ("mode", "read"): Rule(frozenset({OPERATIONAL})),
    ("policy", "read"): Rule(frozenset({OPERATIONAL})),
    ("session_preferences", "read"): Rule(frozenset({OPERATIONAL})),
    ("data", "read"): Rule(frozenset({OPERATIONAL})),
    ("query", "read"): Rule(frozenset({OPERATIONAL})),
    ("heartbeat", "read"): Rule(frozenset({MINIMAL, OPERATIONAL})),
    ("event", "propose"): Rule(frozenset({MINIMAL, OPERATIONAL}), frozenset({"owner", "agent"})),
    ("airlock", "propose"): Rule(frozenset({MINIMAL, OPERATIONAL}), frozenset({"owner", "agent"})),
    ("airlock", "preview"): Rule(frozenset({OPERATIONAL})),
    ("airlock", "approve"): Rule(frozenset({OPERATIONAL})),
    ("airlock", "read"): Rule(frozenset({OPERATIONAL})),
    ("airlock", "administer"): Rule(frozenset({OPERATIONAL})),
    ("action", "execute"): Rule(frozenset({OPERATIONAL})),
    ("settings", "execute"): Rule(frozenset({OPERATIONAL})),
    ("settings", "administer"): Rule(frozenset({OPERATIONAL})),
    ("audit", "delete"): Rule(frozenset({OPERATIONAL})),
    ("recovery", "recover"): Rule(frozenset({ERROR_SAFE})),
}

ONBOARDING = {
    "confirm_authority": "INIT",
    "save_limits": "AUTHORITY_CONFIRMED",
    "set_relation_mode": "LIMITS_DEFINED",
    "activate_minimal_core": "RELATION_MODE_SET",
    "enter_operational": MINIMAL,
}

LIFECYCLE_COMMANDS = frozenset(ONBOARDING) | {"pause_system", "resume_system", "revoke_consent"}
LIFECYCLE_POLICY_REVISION = "4D"
LIFECYCLE_AUDIT_REASONS = frozenset({
    "ACTOR_UNVERIFIED", "EVIDENCE_SCOPE_MISMATCH", "CONSENT_REVOKED", "CONSENT_EXPIRED",
    "STATE_FORBIDS_OPERATION", "UNKNOWN_OPERATION", "HISTORICAL_EVENT",
    "GUARD_DENIED", "TRANSITION_DENIED", "CONTAINMENT", "COMMITTED", "INTERRUPTED_BEFORE_COMMIT",
})


def require_rule(operation, phase, state, role):
    rule = RULES.get((operation, phase))
    if rule is None:
        raise PermissionError("UNKNOWN_OPERATION")
    if role not in rule.roles:
        raise PermissionError("ACTOR_UNVERIFIED")
    if state not in rule.states:
        raise PermissionError("STATE_FORBIDS_OPERATION")
    return rule


def require_transition(event, source, destination, role):
    if source not in STATES or destination not in STATES or source == REVOKED:
        raise PermissionError("STATE_FORBIDS_OPERATION")
    if event == "enter_error_safe" and role == "system" and destination == ERROR_SAFE:
        return
    if role != "owner":
        raise PermissionError("ACTOR_UNVERIFIED")
    if source == ERROR_SAFE:
        if event == "state_rollback" and destination in SETUP | {MINIMAL, PAUSED}:
            return
        raise PermissionError("STATE_FORBIDS_OPERATION")
    if event in ONBOARDING and ONBOARDING[event] == source:
        return
    if event == "pause_system" and source != PAUSED and destination == PAUSED:
        return
    if event == "resume_system" and source == PAUSED and destination in SETUP | {MINIMAL}:
        return
    if event == "revoke_consent" and destination == REVOKED:
        return
    raise PermissionError("STATE_FORBIDS_OPERATION")
