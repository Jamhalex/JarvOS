import copy
import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.core.data_access.guard import load_core_access_token
from omnisystem.packages.core.experiments.frankenstein import kill_switch_engaged
from omnisystem.packages.core.kernel.policy_gate import PolicyGate
from omnisystem.packages.data_core.store import store_record


class TransitionError(RuntimeError):
    pass


class GuardError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _state_path() -> str:
    return os.path.join(_runtime_dir(), "jarvos_state_machine", "state.json")


def _audit_path() -> str:
    return os.path.join(_runtime_dir(), "audit.jsonl")


def _deepcopy(obj: dict) -> dict:
    return copy.deepcopy(obj)


def default_snapshot() -> dict:
    return {
        "current_state": "INIT",
        "last_valid_state": "INIT",
        "state_history": [],
        "context": {
            "authority_confirmed": False,
            "limits_defined": False,
            "relation_mode": None,
            "minimal_core_active": False,
            "operational_active": False,
            "paused": False,
            "revoked": False,
        },
        "pending_effects": [],
        "last_consent": None,
        "event_dedup_index": {},
    }


STATE_DEFINITIONS: Dict[str, dict] = {
    "INIT": {
        "description": "Estado inicial sin autoridad confirmada.",
        "allowed_actions": {"display_info", "audit_read"},
        "denied_actions": {"execute_action", "activate_core", "use_external_models"},
        "allowed_reads": {"system_config"},
        "denied_reads": {"user_data", "historical_logs"},
    },
    "AUTHORITY_CONFIRMED": {
        "description": "Autoridad humana confirmada, sin límites definidos.",
        "allowed_actions": {"request_limits", "audit_read"},
        "denied_actions": {"execute_action", "activate_core"},
        "allowed_reads": {"session_meta"},
        "denied_reads": {"user_data", "historical_logs"},
    },
    "LIMITS_DEFINED": {
        "description": "Límites establecidos y verificables.",
        "allowed_actions": {"request_relation_mode", "audit_read"},
        "denied_actions": {"execute_action", "activate_core"},
        "allowed_reads": {"limits_policy"},
        "denied_reads": {"user_data", "historical_logs"},
    },
    "RELATION_MODE_SET": {
        "description": "Nivel de intervención definido.",
        "allowed_actions": {"activate_minimal_core", "audit_read"},
        "denied_actions": {"execute_action"},
        "allowed_reads": {"limits_policy", "relation_mode"},
        "denied_reads": {"user_data", "historical_logs"},
    },
    "MINIMAL_CORE_ACTIVE": {
        "description": "Núcleo mínimo activo, sin capacidades avanzadas.",
        "allowed_actions": {"basic_orchestration", "audit_read", "enter_operational"},
        "denied_actions": {"execute_action", "use_external_models"},
        "allowed_reads": {"minimal_context"},
        "denied_reads": {"sensitive_user_data"},
    },
    "OPERATIONAL": {
        "description": "Operación activa bajo límites y consentimiento.",
        "allowed_actions": {"execute_action", "audit_read", "request_confirmation"},
        "denied_actions": {"alter_limits_silently"},
        "allowed_reads": {"authorized_context"},
        "denied_reads": {"out_of_scope_data"},
    },
    "PAUSED": {
        "description": "Sistema detenido por decisión humana o seguridad.",
        "allowed_actions": {"audit_read", "resume_system"},
        "denied_actions": {"execute_action", "use_external_models"},
        "allowed_reads": {"audit_log", "state_snapshot"},
        "denied_reads": {"new_operational_data"},
    },
    "REVOKED": {
        "description": "Consentimiento revocado, sistema bloqueado.",
        "allowed_actions": {"audit_read"},
        "denied_actions": {"execute_action", "resume_system"},
        "allowed_reads": {"audit_log"},
        "denied_reads": {"user_data", "operational_data"},
    },
    "ERROR_SAFE": {
        "description": "Estado seguro ante inconsistencia o fallo.",
        "allowed_actions": {"audit_read", "diagnose", "rollback_state"},
        "denied_actions": {"execute_action", "activate_core"},
        "allowed_reads": {"audit_log", "state_snapshot"},
        "denied_reads": {"user_data", "operational_data"},
    },
}

PROHIBITED_TRANSITIONS: Tuple[Tuple[str, str], ...] = (
    ("INIT", "OPERATIONAL"),
    ("LIMITS_DEFINED", "OPERATIONAL"),
    ("PAUSED", "OPERATIONAL"),
    ("REVOKED", "INIT"),
    ("REVOKED", "OPERATIONAL"),
    ("ERROR_SAFE", "OPERATIONAL"),
)

INVARIANTS = [
    "No transition without explicit event and valid state.",
    "No state entry without consent_receipt_id, scope, purpose, retention.",
    "REVOKED blocks all actions except audit_read.",
    "PAUSED requires explicit human action to resume.",
    "ERROR_SAFE blocks operational actions until rollback or human pause.",
    "No side-effect commit without consent receipt and guard passing.",
]


def _guard_authority_confirmed(_: dict, event: dict) -> Tuple[bool, str]:
    if event.get("context", {}).get("authority_acknowledged") is True:
        return True, ""
    return False, "authority_acknowledged must be true"


def _guard_limits_defined(_: dict, event: dict) -> Tuple[bool, str]:
    limits = event.get("context", {}).get("limits")
    required = {"memory_policy", "automation_policy", "external_models_policy"}
    if isinstance(limits, dict) and required.issubset(set(limits.keys())):
        return True, ""
    return False, "limits must include memory_policy, automation_policy, external_models_policy"


def _guard_relation_mode(_: dict, event: dict) -> Tuple[bool, str]:
    mode = event.get("context", {}).get("relation_mode")
    if mode in {"observer", "consultive", "active_confirmed"}:
        return True, ""
    return False, "relation_mode must be observer, consultive, or active_confirmed"


def _guard_minimal_core(snapshot: dict, _: dict) -> Tuple[bool, str]:
    context = snapshot.get("context", {})
    if context.get("authority_confirmed") and context.get("limits_defined"):
        return True, ""
    return False, "authority_confirmed and limits_defined required"


def _guard_operational(snapshot: dict, _: dict) -> Tuple[bool, str]:
    context = snapshot.get("context", {})
    if (
        context.get("authority_confirmed")
        and context.get("limits_defined")
        and context.get("minimal_core_active")
    ):
        return True, ""
    return False, "authority_confirmed, limits_defined, minimal_core_active required"


def _guard_resume(snapshot: dict, _: dict) -> Tuple[bool, str]:
    if not snapshot.get("state_history"):
        return False, "no previous state to resume"
    return True, ""


def _guard_user_actor(_: dict, event: dict) -> Tuple[bool, str]:
    actor = event.get("actor", {})
    if actor.get("actor_type") == "user":
        return True, ""
    return False, "actor_type must be user"


def _context_update_authority(snapshot: dict, event: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["authority_confirmed"] = True
    update["paused"] = False
    update["revoked"] = False
    update["operational_active"] = False
    return update


def _context_update_limits(snapshot: dict, event: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["limits_defined"] = True
    update["limits"] = _deepcopy(event.get("context", {}).get("limits", {}))
    return update


def _context_update_relation(snapshot: dict, event: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["relation_mode"] = event.get("context", {}).get("relation_mode")
    return update


def _context_update_minimal_core(snapshot: dict, _: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["minimal_core_active"] = True
    return update


def _context_update_operational(snapshot: dict, _: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["operational_active"] = True
    return update


def _context_update_paused(snapshot: dict, _: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["paused"] = True
    return update


def _context_update_revoked(snapshot: dict, _: dict) -> dict:
    update = _deepcopy(snapshot.get("context", {}))
    update["revoked"] = True
    update["operational_active"] = False
    return update


TRANSITIONS: Tuple[dict, ...] = (
    {
        "event": "confirm_authority",
        "source": "INIT",
        "destination": "AUTHORITY_CONFIRMED",
        "guards": (_guard_authority_confirmed,),
        "reversible": False,
        "context_update": _context_update_authority,
        "effects": ("record_authority",),
    },
    {
        "event": "save_limits",
        "source": "AUTHORITY_CONFIRMED",
        "destination": "LIMITS_DEFINED",
        "guards": (_guard_limits_defined,),
        "reversible": True,
        "context_update": _context_update_limits,
        "effects": ("record_limits",),
    },
    {
        "event": "set_relation_mode",
        "source": "LIMITS_DEFINED",
        "destination": "RELATION_MODE_SET",
        "guards": (_guard_relation_mode,),
        "reversible": True,
        "context_update": _context_update_relation,
        "effects": ("record_relation_mode",),
    },
    {
        "event": "activate_minimal_core",
        "source": "RELATION_MODE_SET",
        "destination": "MINIMAL_CORE_ACTIVE",
        "guards": (_guard_minimal_core,),
        "reversible": True,
        "context_update": _context_update_minimal_core,
        "effects": ("activate_minimal_core",),
    },
    {
        "event": "enter_operational",
        "source": "MINIMAL_CORE_ACTIVE",
        "destination": "OPERATIONAL",
        "guards": (_guard_operational,),
        "reversible": True,
        "context_update": _context_update_operational,
        "effects": ("enter_operational",),
    },
    {
        "event": "pause_system",
        "source": "*",
        "destination": "PAUSED",
        "guards": (_guard_user_actor,),
        "reversible": True,
        "context_update": _context_update_paused,
        "effects": ("pause_system",),
    },
    {
        "event": "resume_system",
        "source": "PAUSED",
        "destination": "*",
        "guards": (_guard_user_actor, _guard_resume),
        "reversible": True,
        "context_update": None,
        "effects": ("resume_system",),
    },
    {
        "event": "revoke_consent",
        "source": "*",
        "destination": "REVOKED",
        "guards": (_guard_user_actor,),
        "reversible": False,
        "context_update": _context_update_revoked,
        "effects": ("revoke_consent",),
    },
    {
        "event": "enter_error_safe",
        "source": "*",
        "destination": "ERROR_SAFE",
        "guards": (),
        "reversible": True,
        "context_update": None,
        "effects": ("enter_error_safe",),
    },
)


def _ensure_snapshot_fields(snapshot: dict) -> dict:
    defaults = default_snapshot()
    for key, value in defaults.items():
        if key not in snapshot:
            snapshot[key] = _deepcopy(value)
    if not isinstance(snapshot.get("event_dedup_index"), dict):
        snapshot["event_dedup_index"] = {}
    return snapshot


def load_snapshot() -> dict:
    path = _state_path()
    if not os.path.exists(path):
        return default_snapshot()
    with open(path, "r", encoding="utf-8") as f:
        return _ensure_snapshot_fields(json.load(f))


def persist_snapshot(snapshot: dict) -> None:
    path = _state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = _deepcopy(snapshot)
    payload["updated_at"] = _now()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=2)


def _validate_actor(actor: dict) -> None:
    required = {"actor_type", "actor_id", "auth_context"}
    if not isinstance(actor, dict) or not required.issubset(actor.keys()):
        raise TransitionError("actor must include actor_type, actor_id, auth_context")
    auth = actor.get("auth_context", {})
    auth_required = {"session", "device", "method", "auth_strength"}
    if not isinstance(auth, dict) or not auth_required.issubset(auth.keys()):
        raise TransitionError("auth_context must include session, device, method, auth_strength")


def _validate_consent(consent: dict) -> None:
    required = {"consent_receipt_id", "scope", "purpose", "retention"}
    if not isinstance(consent, dict) or not required.issubset(consent.keys()):
        raise TransitionError("consent must include consent_receipt_id, scope, purpose, retention")


def _lookup_transition(current_state: str, event_type: str) -> Optional[dict]:
    for transition in TRANSITIONS:
        if transition["event"] != event_type:
            continue
        source = transition["source"]
        if source == "*" or source == current_state:
            return transition
    return None


def _normalize_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value)


def _stable_effect_id(event_id: str, effect_name: str, index: int) -> str:
    base = f"{_normalize_id(event_id)}_{_normalize_id(effect_name)}_{index}"
    return f"eff_{base}"


def _build_effects(
    effect_names: Tuple[str, ...],
    event_id: str,
    existing_effects: Optional[List[dict]] = None,
) -> List[dict]:
    effects = []
    existing_ids = {effect.get("effect_id") for effect in (existing_effects or [])}
    for idx, name in enumerate(effect_names, start=1):
        effect_id = _stable_effect_id(event_id, name, idx)
        if effect_id in existing_ids:
            continue
        effects.append(
            {
                "effect_id": effect_id,
                "effect_name": name,
                "status": "pending",
                "linked_event_id": event_id,
                "created_at": _now(),
            }
        )
    return effects


def _is_state_valid(snapshot: dict) -> Tuple[bool, str]:
    state = snapshot.get("current_state")
    if state not in STATE_DEFINITIONS:
        return False, f"unknown state {state}"
    context = snapshot.get("context", {})
    required_flags = []
    if state in {"AUTHORITY_CONFIRMED", "LIMITS_DEFINED", "RELATION_MODE_SET", "MINIMAL_CORE_ACTIVE", "OPERATIONAL"}:
        required_flags.append("authority_confirmed")
    if state in {"LIMITS_DEFINED", "RELATION_MODE_SET", "MINIMAL_CORE_ACTIVE", "OPERATIONAL"}:
        required_flags.append("limits_defined")
    if state in {"RELATION_MODE_SET", "MINIMAL_CORE_ACTIVE", "OPERATIONAL"}:
        required_flags.append("relation_mode")
    if state in {"MINIMAL_CORE_ACTIVE", "OPERATIONAL"}:
        required_flags.append("minimal_core_active")
    if state == "OPERATIONAL":
        required_flags.append("operational_active")
    if state == "REVOKED" and not context.get("revoked"):
        return False, "revoked flag missing in REVOKED state"
    for flag in required_flags:
        if not context.get(flag):
            return False, f"missing required flag {flag} for {state}"
    return True, ""


def _read_audit_tail(limit: int) -> List[dict]:
    if limit <= 0:
        return []
    path = _audit_path()
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries[-limit:]


class StateMachine:
    def __init__(
        self,
        access_token: Optional[str] = None,
        caller: str = "jarvos",
        source: str = "jarvos_state_machine",
    ):
        self.access_token = access_token or load_core_access_token()
        self.caller = caller
        self.source = source
        self.snapshot = _ensure_snapshot_fields(load_snapshot())
        self.policy_gate = PolicyGate(STATE_DEFINITIONS)
        self._apply_kill_switch()

    def _apply_kill_switch(self) -> bool:
        if not kill_switch_engaged():
            return False
        if self.snapshot.get("current_state") == "PAUSED" and self.snapshot.get("context", {}).get("paused"):
            return True
        previous_state = self.snapshot.get("current_state")
        next_snapshot = _deepcopy(self.snapshot)
        next_snapshot["state_history"] = list(next_snapshot.get("state_history", [])) + [previous_state]
        next_snapshot["last_valid_state"] = previous_state
        next_snapshot["current_state"] = "PAUSED"
        if not isinstance(next_snapshot.get("context"), dict):
            next_snapshot["context"] = {}
        next_snapshot["context"]["paused"] = True
        persist_snapshot(next_snapshot)
        self.snapshot = next_snapshot
        log_audit(
            what="KILL_SWITCH",
            why="Kill switch engaged",
            data_used={"previous_state": previous_state},
            decision="PAUSE",
            confidence=1.0,
        )
        return True

    def apply_event(self, event: dict) -> dict:
        if not isinstance(event, dict):
            raise TransitionError("event must be a dict")
        event_type = event.get("event_type")
        if not event_type:
            raise TransitionError("event_type required")
        actor = event.get("actor")
        _validate_actor(actor)
        _validate_consent(event.get("consent"))
        event_id = event.get("event_id")
        if not event_id:
            if actor.get("actor_type") == "system":
                event_id = f"evt_{uuid.uuid4().hex}"
                event["event_id"] = event_id
            else:
                raise TransitionError("event_id required for external events")
        event_id = str(event_id)
        self.snapshot = _ensure_snapshot_fields(load_snapshot())
        if self._apply_kill_switch():
            return _deepcopy(self.snapshot)
        dedup = self.snapshot["event_dedup_index"]
        entry = dedup.get(event_id)
        if entry:
            if entry.get("event_type") and entry.get("event_type") != event_type:
                raise TransitionError("event_id reused with different event_type")
            status = entry.get("status")
            if status == "processed":
                cached = entry.get("result_snapshot")
                return _deepcopy(cached if cached else self.snapshot)
            if status == "processing":
                previous_state = entry.get("previous_state")
                if previous_state and self.snapshot.get("current_state") != previous_state:
                    entry.setdefault("record_timestamp", event.get("timestamp") or _now())
                    entry["status"] = "processed"
                    entry["processed_at"] = _now()
                    entry["next_state"] = self.snapshot.get("current_state")
                    entry.setdefault("result_snapshot", _deepcopy(self.snapshot))
                    persist_snapshot(self.snapshot)
                    return _deepcopy(self.snapshot)
        valid, reason = _is_state_valid(self.snapshot)
        if not valid:
            return self._fallback_error_safe(reason, event, event_id, entry)

        transition = _lookup_transition(self.snapshot["current_state"], event_type)
        if transition is None:
            raise TransitionError("transition not found")

        destination = transition["destination"]
        if destination == "*":
            if not self.snapshot.get("state_history"):
                raise GuardError("no prior state to resume")
            destination = self.snapshot["state_history"][-1]

        if (self.snapshot["current_state"], destination) in PROHIBITED_TRANSITIONS:
            raise TransitionError("prohibited transition")

        for guard in transition.get("guards", ()):
            ok, message = guard(self.snapshot, event)
            if not ok:
                raise GuardError(message)

        if not entry:
            entry = {
                "status": "processing",
                "event_type": event_type,
                "previous_state": self.snapshot.get("current_state"),
                "started_at": _now(),
                "record_timestamp": event.get("timestamp") or _now(),
            }
            dedup[event_id] = entry
            persist_snapshot(self.snapshot)
        else:
            entry.setdefault("record_timestamp", event.get("timestamp") or _now())

        previous_state = self.snapshot["current_state"]
        next_snapshot = _deepcopy(self.snapshot)
        next_snapshot["state_history"] = list(next_snapshot.get("state_history", [])) + [previous_state]
        next_snapshot["last_valid_state"] = previous_state
        next_snapshot["current_state"] = destination
        if transition.get("context_update") is not None:
            next_snapshot["context"] = transition["context_update"](next_snapshot, event)

        next_snapshot["context"]["paused"] = destination == "PAUSED"

        next_snapshot["last_consent"] = _deepcopy(event.get("consent"))
        effects = _build_effects(
            transition.get("effects", ()),
            event_id,
            existing_effects=next_snapshot.get("pending_effects", []),
        )
        next_snapshot["pending_effects"] = list(next_snapshot.get("pending_effects", [])) + effects
        event_timestamp = entry.get("record_timestamp") or event.get("timestamp") or _now()
        next_dedup = next_snapshot.setdefault("event_dedup_index", {})
        next_dedup[event_id] = {
            "status": "processed",
            "event_type": event_type,
            "previous_state": previous_state,
            "next_state": destination,
            "processed_at": _now(),
            "record_timestamp": event_timestamp,
            "result_snapshot": _deepcopy(next_snapshot),
        }

        record = self._build_event_record(
            event_id=event_id,
            previous_state=previous_state,
            next_state=destination,
            event=event,
            reversible=transition.get("reversible", False),
            event_timestamp=event_timestamp,
        )
        persist_snapshot(next_snapshot)
        self.snapshot = next_snapshot
        store_record(record, access_token=self.access_token, caller=self.caller)
        return _deepcopy(next_snapshot)

    def enforce_action(self, action: str) -> None:
        self.policy_gate.enforce_action(self.snapshot["current_state"], action)

    def enforce_read(self, data_type: str) -> None:
        self.policy_gate.enforce_read(self.snapshot["current_state"], data_type)

    def apply_proposed_event(self, event: dict, proposer: str = "agent_smith") -> dict:
        try:
            return self.apply_event(event)
        except (TransitionError, GuardError, PermissionError) as exc:
            audit_id = log_audit(
                what="STATE_EVENT_REJECTED",
                why=str(exc),
                data_used={
                    "event_id": event.get("event_id"),
                    "event_type": event.get("event_type"),
                    "proposer": proposer,
                },
                decision="REFUSE",
                confidence=1.0,
            )
            return {
                "status": "rejected",
                "reason": str(exc),
                "audit_id": audit_id,
                "event_id": event.get("event_id"),
                "event_type": event.get("event_type"),
            }

    def get_system_status(self) -> dict:
        self.enforce_read("state_snapshot")
        snapshot = _ensure_snapshot_fields(load_snapshot())
        self.snapshot = snapshot
        self._apply_kill_switch()
        snapshot = self.snapshot
        state = snapshot.get("current_state")
        return {
            "current_state": state,
            "paused": bool(snapshot.get("context", {}).get("paused")) or state == "PAUSED",
            "error_safe": state == "ERROR_SAFE",
            "operational": state == "OPERATIONAL",
            "pending_effects": _deepcopy(snapshot.get("pending_effects", [])),
        }

    def get_pending_effects(self) -> List[dict]:
        self.enforce_read("state_snapshot")
        snapshot = _ensure_snapshot_fields(load_snapshot())
        self.snapshot = snapshot
        return _deepcopy(snapshot.get("pending_effects", []))

    def get_audit_tail(self, limit: int = 10) -> List[dict]:
        self.enforce_read("audit_log")
        return _read_audit_tail(limit)

    def state_rollback(self, actor: dict, consent: dict, reason: str = "") -> dict:
        _validate_actor(actor)
        _validate_consent(consent)
        if not self.snapshot.get("state_history"):
            raise TransitionError("no prior state to rollback")
        previous_state = self.snapshot["current_state"]
        target_state = self.snapshot["state_history"][-1]
        next_snapshot = _deepcopy(self.snapshot)
        next_snapshot["current_state"] = target_state
        next_snapshot["state_history"] = list(next_snapshot.get("state_history", []))[:-1]
        event_id = f"evt_{uuid.uuid4().hex}"
        next_snapshot["last_consent"] = _deepcopy(consent)
        record = self._build_event_record(
            event_id=event_id,
            previous_state=previous_state,
            next_state=target_state,
            event={
                "event_type": "state_rollback",
                "actor": actor,
                "consent": consent,
                "reason": reason,
            },
            reversible=True,
        )
        store_record(record, access_token=self.access_token, caller=self.caller)
        persist_snapshot(next_snapshot)
        self.snapshot = next_snapshot
        return _deepcopy(next_snapshot)

    def effect_compensation(self, effect_id: str, actor: dict, consent: dict, reason: str) -> dict:
        _validate_actor(actor)
        _validate_consent(consent)
        pending = list(self.snapshot.get("pending_effects", []))
        if not any(effect.get("effect_id") == effect_id for effect in pending):
            raise TransitionError("effect_id not found")
        compensation = {
            "effect_id": f"eff_{uuid.uuid4().hex}",
            "effect_name": "compensate_effect",
            "status": "pending",
            "linked_effect_id": effect_id,
            "created_at": _now(),
            "reason": reason,
        }
        pending.append(compensation)
        next_snapshot = _deepcopy(self.snapshot)
        next_snapshot["pending_effects"] = pending
        event_id = f"evt_{uuid.uuid4().hex}"
        next_snapshot["last_consent"] = _deepcopy(consent)
        record = self._build_event_record(
            event_id=event_id,
            previous_state=self.snapshot["current_state"],
            next_state=self.snapshot["current_state"],
            event={
                "event_type": "effect_compensation",
                "actor": actor,
                "consent": consent,
                "reason": reason,
                "context": {"effect_id": effect_id},
            },
            reversible=True,
        )
        store_record(record, access_token=self.access_token, caller=self.caller)
        persist_snapshot(next_snapshot)
        self.snapshot = next_snapshot
        return _deepcopy(next_snapshot)

    def commit_effect(self, effect_id: str, status: str, actor: dict, consent: dict) -> dict:
        _validate_actor(actor)
        _validate_consent(consent)
        if status not in {"pending", "success", "failed"}:
            raise TransitionError("invalid effect status")
        updated = []
        found = False
        for effect in self.snapshot.get("pending_effects", []):
            effect_copy = _deepcopy(effect)
            if effect_copy.get("effect_id") == effect_id:
                effect_copy["status"] = status
                effect_copy["updated_at"] = _now()
                found = True
            updated.append(effect_copy)
        if not found:
            raise TransitionError("effect_id not found")
        next_snapshot = _deepcopy(self.snapshot)
        next_snapshot["pending_effects"] = updated
        event_id = f"evt_{uuid.uuid4().hex}"
        next_snapshot["last_consent"] = _deepcopy(consent)
        record = self._build_event_record(
            event_id=event_id,
            previous_state=self.snapshot["current_state"],
            next_state=self.snapshot["current_state"],
            event={
                "event_type": "effect_commit",
                "actor": actor,
                "consent": consent,
                "context": {"effect_id": effect_id, "status": status},
            },
            reversible=True,
        )
        store_record(record, access_token=self.access_token, caller=self.caller)
        persist_snapshot(next_snapshot)
        self.snapshot = next_snapshot
        return _deepcopy(next_snapshot)

    def _fallback_error_safe(
        self,
        reason: str,
        event: dict,
        event_id: Optional[str] = None,
        entry: Optional[dict] = None,
    ) -> dict:
        previous_state = self.snapshot.get("current_state")
        event_id = event_id or f"evt_{uuid.uuid4().hex}"
        consent = event.get("consent") or self.snapshot.get("last_consent") or {
            "consent_receipt_id": "system_fallback",
            "scope": "safety",
            "purpose": "containment",
            "retention": "ephemeral",
        }
        event_timestamp = None
        if entry:
            event_timestamp = entry.get("record_timestamp")
        if not event_timestamp:
            event_timestamp = event.get("timestamp") or _now()
        record = self._build_event_record(
            event_id=event_id,
            previous_state=previous_state,
            next_state="ERROR_SAFE",
            event={
                "event_type": "enter_error_safe",
                "actor": event.get("actor", {}),
                "consent": consent,
                "reason": reason,
            },
            reversible=True,
            event_timestamp=event_timestamp,
        )
        snapshot = _deepcopy(self.snapshot)
        snapshot["current_state"] = "ERROR_SAFE"
        snapshot = _ensure_snapshot_fields(snapshot)
        snapshot["event_dedup_index"][event_id] = {
            "status": "processed",
            "event_type": event.get("event_type"),
            "previous_state": previous_state,
            "next_state": "ERROR_SAFE",
            "processed_at": _now(),
            "record_timestamp": event_timestamp,
            "result_snapshot": _deepcopy(snapshot),
        }
        persist_snapshot(snapshot)
        self.snapshot = snapshot
        store_record(record, access_token=self.access_token, caller=self.caller)
        return _deepcopy(snapshot)

    def _build_event_record(
        self,
        event_id: str,
        previous_state: str,
        next_state: str,
        event: dict,
        reversible: bool,
        event_timestamp: Optional[str] = None,
    ) -> dict:
        consent = event.get("consent", {})
        actor = event.get("actor", {})
        return {
            "event_id": event_id,
            "event_type": "STATE_TRANSITION",
            "source": self.source,
            "payload": {
                "event_id": event_id,
                "previous_state": previous_state,
                "next_state": next_state,
                "actor": actor,
                "timestamp": event_timestamp or _now(),
                "consent_receipt_id": consent.get("consent_receipt_id"),
                "scope": consent.get("scope"),
                "purpose": consent.get("purpose"),
                "retention": consent.get("retention"),
                "reversible": reversible,
                "reason": event.get("reason", ""),
                "event_type": event.get("event_type"),
            },
        }
