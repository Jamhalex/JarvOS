"""
JarvOS Kernel: Action Gate (gate.py)

Responsibilities:
- Accept ACTION_REQUESTED events (nothing executes outside the gate)
- Enforce global Sanctuary Mode (constitutional state)
- Enforce Privilege Escalation:
    * Level 0-1: executes immediately (after policy)
    * Level 2: confirmation token required (+ channel binding)
    * Level 3: consent required + delay (friction) + final confirmation (+ channel binding)
- Publish outcomes:
    ACTION_EXECUTED / ACTION_REFUSED / CONFIRMATION_REQUIRED / CONSENT_REQUIRED / CONSENT_RECORDED
- Always write an audit entry (Law IX)
"""

from tests.helpers.legacy.compatibility import evaluate_constitutional
from jarvos.infrastructure.storage.audit_journal import write_audit
from jarvos.governance.kernel.state import STATE
from jarvos.infrastructure.storage.governance_json import GovernanceJSONStore
from jarvos.governance.kernel.confirm import ConfirmationManager
from jarvos.governance.kernel.consent import ConsentRegistry
from jarvos.domain.actions.schema import validate_action_schema
from jarvos.governance.kernel.resonance import ResonanceGate
from jarvos.governance.kernel.channels import CHANNELS
from pathlib import Path
from typing import Optional

class ActionGate:
    def __init__(self, bus, audit_log_path: str):
        # Shared event bus (the nervous system)
        self.bus = bus

        # User-owned audit log destination
        self.audit_log_path = audit_log_path

        # Confirmation + consent manager
        directory = Path(audit_log_path).parent
        self.confirm = ConfirmationManager(
            store=GovernanceJSONStore(lambda: directory / "confirm_store.json"),
        )
        self.consent = ConsentRegistry(
            store=GovernanceJSONStore(lambda: directory / "consent_store.json"),
        )
        self.resonance = ResonanceGate()

        # Subscribe to governed events
        self.bus.subscribe("ACTION_REQUESTED", self.on_action_requested)
        self.bus.subscribe("SANCTUARY_TOGGLED", self.on_sanctuary_toggled)
        self.bus.subscribe("CONFIRMATION_GRANTED", self.on_confirmation_granted)
        self.bus.subscribe("CONSENT_DECLARED", self.on_consent_declared)
        self.bus.subscribe("CONSENT_RECEIPT_DECLARED", self.on_consent_receipt_declared)
        self.bus.subscribe("CONSENT_REVOKED", self.on_consent_revoked)

    # ---------- Sanctuary Mode ----------

    def on_sanctuary_toggled(self, payload: dict):
        """
        Payload:
            {"enabled": true/false, "reason": "..."}
        """
        STATE.sanctuary_enabled = bool(payload.get("enabled", False))

        event_type = "SANCTUARY_TOGGLED"
        audit_payload = {
            "enabled": STATE.sanctuary_enabled,
            "reason": payload.get("reason", "No reason provided"),
        }
        write_audit(self.audit_log_path, event_type, audit_payload)

    def _allowed_in_sanctuary(self, action: dict) -> bool:
        """
        Sanctuary doctrine (v0.1):
        Allowlist only:
        - SANCTUARY_TOGGLE (and legacy TOGGLE_SANCTUARY)
        - AUDIT_READ
        - CONSENT_REVOKE
        """
        name = action.get("name", "")
        return name in {"SANCTUARY_TOGGLE", "TOGGLE_SANCTUARY", "AUDIT_READ", "CONSENT_REVOKE"}

    def _action_context(self, action: Optional[dict]) -> dict:
        if not isinstance(action, dict):
            return {}
        return {
            "name": action.get("name"),
            "privilege_level": action.get("privilege_level"),
            "channel": action.get("channel"),
            "purpose": action.get("purpose"),
            "scope": action.get("scope"),
            "retention_seconds": action.get("retention_seconds"),
            "confidence": action.get("confidence"),
            "uncertainty": action.get("uncertainty"),
            "data_sources": action.get("data_sources"),
        }

    def _publish_event(
        self,
        event_type: str,
        payload: dict,
        action: Optional[dict] = None,
        evaluation: Optional[dict] = None,
    ):
        if action is not None:
            payload.setdefault("action", action)
            payload["action_context"] = self._action_context(action)
        if evaluation is not None:
            payload["evaluation"] = evaluation
        self.bus.publish(event_type, payload)
        write_audit(self.audit_log_path, event_type, payload)

    # ---------- Channel enforcement helpers ----------

    def _require_request_channel(self, action: dict) -> bool:
        """
        Enforce:
          requester channel ∈ can_request
        Returns True if allowed, otherwise publishes ACTION_REFUSED and returns False.
        """
        privilege = action.get("privilege_level", 0)
        if privilege < 2:
            return True  # not required

        channel = (action.get("channel") or "").strip()
        if not channel:
            event_type = "ACTION_REFUSED"
            payload = {"reason": "Missing channel (required for privilege >= 2)"}
            evaluation = {"allowed": False, "reason": payload["reason"], "gate": "ChannelPolicy"}
            self._publish_event(event_type, payload, action=action, evaluation=evaluation)
            return False

        channel_policy = CHANNELS.get(channel)
        if channel_policy is None:
            event_type = "ACTION_REFUSED"
            payload = {"reason": f"Unknown channel '{channel}'"}
            evaluation = {"allowed": False, "reason": payload["reason"], "gate": "ChannelPolicy"}
            self._publish_event(event_type, payload, action=action, evaluation=evaluation)
            return False

        if channel_policy.get("can_request") is not True:
            event_type = "ACTION_REFUSED"
            payload = {"reason": f"Channel '{channel}' is not allowed to request actions"}
            evaluation = {"allowed": False, "reason": payload["reason"], "gate": "ChannelPolicy"}
            self._publish_event(event_type, payload, action=action, evaluation=evaluation)
            return False

        return True

    def _require_confirm_channel(
        self,
        token: str,
        channel: str,
        action: Optional[dict] = None,
        purpose: str = "",
    ) -> bool:

        """
        Enforce:
          confirmer channel ∈ can_confirm
        Returns True if allowed, otherwise publishes ACTION_REFUSED and returns False.
        """
        ch = (channel or "").strip()
        if not ch:
            event_type = "ACTION_REFUSED"
            out = {"reason": f"Missing channel for {purpose}".strip(), "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ChannelPolicy"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return False

        ch_policy = CHANNELS.get(ch)
        if ch_policy is None:
            event_type = "ACTION_REFUSED"
            out = {"reason": f"Unknown channel '{ch}'", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ChannelPolicy"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return False

        if ch_policy.get("can_confirm") is not True:
            event_type = "ACTION_REFUSED"
            out = {"reason": f"Channel '{ch}' is not allowed to confirm", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ChannelPolicy"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return False

        return True

    # ---------- Main request path ----------

    def on_action_requested(self, action: dict):
        """
        action example:
            {
              "name": "FOCUS_START",
              "privilege_level": 2,
              "channel": "headset",
              "purpose": "start focus",
              "scope": "focus",
              "retention_seconds": 3600,
              "confidence": 0.9,
              "data_sources": []
            }
        """
        ok, reason = validate_action_schema(action)
        if not ok:
            event_type = "ACTION_REFUSED"
            payload = {"reason": reason}
            evaluation = {"allowed": False, "reason": reason, "gate": "Schema"}
            self._publish_event(event_type, payload, action=action, evaluation=evaluation)
            return

        # 1) Sanctuary gate (global constitutional state)
        if STATE.sanctuary_enabled and not self._allowed_in_sanctuary(action):
            event_type = "ACTION_REFUSED"
            payload = {"reason": "Refused: Sanctuary Mode is enabled"}
            evaluation = {"allowed": False, "reason": payload["reason"], "gate": "Sanctuary"}
            self._publish_event(event_type, payload, action=action, evaluation=evaluation)
            return

        # 2) Privilege escalation BEFORE execution (+ requester channel gate for >=2)
        privilege = action.get("privilege_level", 0)
        if privilege >= 2:
            if not self._require_request_channel(action):
                return
            resonance_decision = self.resonance.evaluate(action)
            if not resonance_decision.get("allowed", False):
                event_type = "ACTION_REFUSED"
                payload = {"reason": resonance_decision.get("reason", "Refused by resonance gate")}
                evaluation = {
                    "allowed": False,
                    "reason": payload["reason"],
                    "gate": "Resonance",
                    "confidence": resonance_decision.get("confidence"),
                }
                self._publish_event(event_type, payload, action=action, evaluation=evaluation)
                return
            consent_ok, missing = self.consent.check_required(action)
            if not consent_ok:
                event_type = "DATA_CONSENT_REQUIRED"
                payload = {
                    "missing_data_sources": missing,
                    "reason": "Consent required for data sources",
                }
                self._publish_event(event_type, payload, action=action)
                return

        # 3) Level 3: consent + delay + confirmation
        if privilege >= 3:
            token = self.confirm.create_token(action, level=3)
            event_type = "CONSENT_REQUIRED"
            payload = {
                "token": token,
                "reason": "Level 3 requires consent declaration + delay + confirmation",
                "ttl_seconds": self.confirm.ttl_seconds,
                "delay_seconds": self.confirm.level3_delay_seconds,
                "required": ["purpose", "statement"],
                "statement_hint": "Include: I consent",
            }
            self._publish_event(event_type, payload, action=action)
            return

        # 4) Level 2: confirmation required
        if privilege >= 2:
            token = self.confirm.create_token(action, level=2)
            event_type = "CONFIRMATION_REQUIRED"
            payload = {
                "token": token,
                "reason": "Privilege level requires confirmation",
                "ttl_seconds": self.confirm.ttl_seconds,
            }
            self._publish_event(event_type, payload, action=action)
            return

        # 5) Policy gate (Level 0-1: executes immediately after policy)
        self._finalize_action(action, reason_prefix="Policy")

    # ---------- Consent path (Level 3) ----------

    def on_consent_declared(self, payload: dict):
        """
        Payload:
            {
              "token": "...",
              "purpose": "...",
              "statement": "I consent ...",
              "channel": "phone"
            }
        """
        token = (payload.get("token") or "").strip()
        purpose = (payload.get("purpose") or "").strip()
        statement = (payload.get("statement") or "").strip()
        channel = (payload.get("channel") or "").strip()

        record = self.confirm.get_record(token)
        if record is None:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Consent invalid or expired", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "Consent"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return

        action = record.get("action")
        if not self._require_confirm_channel(token, channel, action=action, purpose="consent"):
            return

        # Must be Level 3 token
        if record.get("level") != 3:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Consent not required for this action", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "Consent"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return

        # Required fields
        if not purpose or not statement:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Missing purpose or statement for consent", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "Consent"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return

        if "i consent" not in statement.lower():
            event_type = "ACTION_REFUSED"
            out = {"reason": "Consent statement must include: I consent", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "Consent"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return

        # Record consent + start delay timer
        ok, msg = self.confirm.record_consent(token, purpose=purpose, statement=statement, channel=channel)
        if not ok:
            event_type = "ACTION_REFUSED"
            out = {"reason": msg, "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "Consent"}
            self._publish_event(event_type, out, action=action, evaluation=evaluation)
            return

        event_type = "CONSENT_RECORDED"
        out = {
            "token": token,
            "reason": "Consent recorded. Wait 5s, then confirm.",
            "delay_seconds": self.confirm.level3_delay_seconds,
        }
        self._publish_event(event_type, out, action=action)

    # ---------- Data consent receipts ----------

    def on_consent_receipt_declared(self, payload: dict):
        """
        Payload:
            {
              "data_sources": ["calendar"],
              "action_name": "FOCUS_START",
              "purpose": "...",
              "scope": "...",
              "retention_seconds": 3600,
              "statement": "I consent ...",
              "channel": "watch"
            }
        """
        data_sources = payload.get("data_sources") or []
        purpose = (payload.get("purpose") or "").strip()
        scope = payload.get("scope")
        retention_seconds = payload.get("retention_seconds")
        statement = (payload.get("statement") or "").strip()
        channel = (payload.get("channel") or "").strip()
        action_name = (payload.get("action_name") or "").strip()

        if not self._require_confirm_channel("", channel, action=None, purpose="consent receipt"):
            return

        if not isinstance(data_sources, list) or not data_sources:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Missing data_sources for consent receipt"}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentRegistry"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return

        if not purpose or scope is None or retention_seconds is None or not statement:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Missing purpose, scope, retention_seconds, or statement"}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentRegistry"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return
        if not isinstance(retention_seconds, (int, float)) or retention_seconds < 0:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Invalid retention_seconds (must be a non-negative number)"}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentRegistry"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return

        if "i consent" not in statement.lower():
            event_type = "ACTION_REFUSED"
            out = {"reason": "Consent statement must include: I consent"}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentRegistry"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return

        consent_ids = []
        for src in data_sources:
            if not isinstance(src, str) or not src.strip():
                continue
            consent_id = self.consent.record_receipt(
                data_source=src.strip(),
                purpose=purpose,
                scope=scope,
                retention_seconds=retention_seconds,
                channel=channel,
                action_name=action_name,
            )
            consent_ids.append(consent_id)

        event_type = "CONSENT_RECEIPT_RECORDED"
        out = {
            "consent_ids": consent_ids,
            "data_sources": data_sources,
            "purpose": purpose,
            "scope": scope,
            "retention_seconds": retention_seconds,
            "channel": channel,
        }
        self._publish_event(event_type, out)

    def on_consent_revoked(self, payload: dict):
        """
        Payload:
            {"consent_id": "...", "channel": "watch"}
        """
        consent_id = (payload.get("consent_id") or "").strip()
        channel = (payload.get("channel") or "").strip()

        if not self._require_confirm_channel("", channel, action=None, purpose="consent revocation"):
            return

        if not consent_id:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Missing consent_id"}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentRegistry"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return

        ok = self.consent.revoke(consent_id)
        event_type = "CONSENT_REVOKED" if ok else "ACTION_REFUSED"
        out = {"consent_id": consent_id}
        if not ok:
            out["reason"] = "Consent id not found"
        evaluation = None
        if not ok:
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentRegistry"}
        self._publish_event(event_type, out, action=None, evaluation=evaluation)

    # ---------- Confirmation path (Level 2 & Level 3) ----------

    def on_confirmation_granted(self, payload: dict):
        """
        Payload:
            {"token": "...", "reason": "...", "channel": "watch"}
        """
        token = (payload.get("token") or "").strip()
        reason = (payload.get("reason") or "ok").strip()
        channel = (payload.get("channel") or "").strip()

        record = self.confirm.get_record(token)
        if record is None:
            event_type = "ACTION_REFUSED"
            out = {"reason": "Confirmation invalid or expired", "token": token}
            evaluation = {"allowed": False, "reason": out["reason"], "gate": "Confirmation"}
            self._publish_event(event_type, out, action=None, evaluation=evaluation)
            return

        action = record.get("action")
        level = record.get("level", 0)

        # confirmer channel ∈ can_confirm
        if not self._require_confirm_channel(token, channel, action=action, purpose="confirmation"):
            return

        # If this was a level-3 flow, enforce delay has passed and consent exists
        if level == 3:
            ok, msg = self.confirm.check_level3_ready(token)
            if not ok:
                event_type = "ACTION_REFUSED"
                out = {"reason": msg, "token": token}
                evaluation = {"allowed": False, "reason": out["reason"], "gate": "ConsentDelay"}
                self._publish_event(event_type, out, action=action, evaluation=evaluation)
                return

        # One-shot consume token
        self.confirm.consume(token)

        # Execute (policy still applies)
        self._finalize_action(action, reason_prefix=f"Confirmed: {reason}")

    # ---------- Final execution (policy gate) ----------

    def _finalize_action(self, action: dict, reason_prefix: str = ""):
        decision = evaluate_constitutional(action)

        if getattr(decision, "allowed", False) is True:
            event_type = "ACTION_EXECUTED"
            payload = {
                "reason": f"{reason_prefix} — {getattr(decision, 'reason', 'Policy check passed')}".strip(" —"),
            }
            evaluation = {
                "allowed": True,
                "reason": getattr(decision, "reason", "Policy check passed"),
                "gate": "Policy",
                "timestamp": decision.legacy.get("timestamp"),
            }
            self._publish_event(event_type, payload, action=action, evaluation=evaluation)
            return

        event_type = "ACTION_REFUSED"
        payload = {
            "reason": f"{reason_prefix} — {getattr(decision, 'reason', 'Refused by policy')}".strip(" —"),
        }
        evaluation = {
            "allowed": False,
            "reason": getattr(decision, "reason", "Refused by policy"),
            "gate": "Policy",
            "timestamp": decision.legacy.get("timestamp"),
        }
        self._publish_event(event_type, payload, action=action, evaluation=evaluation)
