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

from kernel.policy import PolicyEngine
from kernel.audit import write_audit
from kernel.state import STATE
from kernel.confirm import ConfirmationManager
from kernel.consent import ConsentRegistry
from kernel.schema import validate_action_schema
from kernel.channels import CHANNELS
from typing import Optional

class ActionGate:
    def __init__(self, bus, audit_log_path: str = "logs/audit.log"):
        # Shared event bus (the nervous system)
        self.bus = bus

        # Policy engine enforces constitutional rules
        self.policy = PolicyEngine()

        # User-owned audit log destination
        self.audit_log_path = audit_log_path

        # Confirmation + consent manager
        self.confirm = ConfirmationManager(ttl_seconds=300, level3_delay_seconds=5)
        self.consent = ConsentRegistry()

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
        - Allow safety-critical actions
        - Allow sanctuary toggles and status queries
        - Allow high privilege actions (>= 2) because they require explicit confirmation/consent anyway
        """
        name = action.get("name", "")
        privilege = action.get("privilege_level", 0)

        if action.get("safety_critical") is True:
            return True

        if name in ("TOGGLE_SANCTUARY", "GET_STATUS"):
            return True

        if privilege >= 2:
            return True

        return False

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
            payload = {"action": action, "reason": "Missing channel (required for privilege >= 2)"}
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
            return False

        channel_policy = CHANNELS.get(channel)
        if channel_policy is None:
            event_type = "ACTION_REFUSED"
            payload = {"action": action, "reason": f"Unknown channel '{channel}'"}
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
            return False

        if channel_policy.get("can_request") is not True:
            event_type = "ACTION_REFUSED"
            payload = {"action": action, "reason": f"Channel '{channel}' is not allowed to request actions"}
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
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
            out = {"action": action, "reason": f"Missing channel for {purpose}".strip(), "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return False

        ch_policy = CHANNELS.get(ch)
        if ch_policy is None:
            event_type = "ACTION_REFUSED"
            out = {"action": action, "reason": f"Unknown channel '{ch}'", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return False

        if ch_policy.get("can_confirm") is not True:
            event_type = "ACTION_REFUSED"
            out = {"action": action, "reason": f"Channel '{ch}' is not allowed to confirm", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return False

        return True

    # ---------- Main request path ----------

    def on_action_requested(self, action: dict):
        """
        action example:
            {"name": "FOCUS_START", "privilege_level": 2, "channel": "headset"}
        """
        ok, reason = validate_action_schema(action)
        if not ok:
            event_type = "ACTION_REFUSED"
            payload = {"action": action, "reason": reason}
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
            return

        # 1) Sanctuary gate (global constitutional state)
        if STATE.sanctuary_enabled and not self._allowed_in_sanctuary(action):
            event_type = "ACTION_REFUSED"
            payload = {"action": action, "reason": "Refused: Sanctuary Mode is enabled"}
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
            return

        # 2) Privilege escalation BEFORE execution (+ requester channel gate for >=2)
        privilege = action.get("privilege_level", 0)
        if privilege >= 2:
            if not self._require_request_channel(action):
                return
            consent_ok, missing = self.consent.check_required(action)
            if not consent_ok:
                event_type = "DATA_CONSENT_REQUIRED"
                payload = {
                    "action": action,
                    "missing_data_sources": missing,
                    "reason": "Consent required for data sources",
                }
                self.bus.publish(event_type, payload)
                write_audit(self.audit_log_path, event_type, payload)
                return

        # 3) Level 3: consent + delay + confirmation
        if privilege >= 3:
            token = self.confirm.create_token(action, level=3)
            event_type = "CONSENT_REQUIRED"
            payload = {
                "action": action,
                "token": token,
                "reason": "Level 3 requires consent declaration + delay + confirmation",
                "ttl_seconds": self.confirm.ttl_seconds,
                "delay_seconds": self.confirm.level3_delay_seconds,
                "required": ["purpose", "statement"],
                "statement_hint": "Include: I consent",
            }
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
            return

        # 4) Level 2: confirmation required
        if privilege >= 2:
            token = self.confirm.create_token(action, level=2)
            event_type = "CONFIRMATION_REQUIRED"
            payload = {
                "action": action,
                "token": token,
                "reason": "Privilege level requires confirmation",
                "ttl_seconds": self.confirm.ttl_seconds,
            }
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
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
            out = {"action": None, "reason": "Consent invalid or expired", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        action = record.get("action")
        if not self._require_confirm_channel(token, channel, action=action, purpose="consent"):
            return

        # Must be Level 3 token
        if record.get("level") != 3:
            event_type = "ACTION_REFUSED"
            out = {"action": action, "reason": "Consent not required for this action", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        # Required fields
        if not purpose or not statement:
            event_type = "ACTION_REFUSED"
            out = {"action": action, "reason": "Missing purpose or statement for consent", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        if "i consent" not in statement.lower():
            event_type = "ACTION_REFUSED"
            out = {"action": action, "reason": "Consent statement must include: I consent", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        # Record consent + start delay timer
        ok, msg = self.confirm.record_consent(token, purpose=purpose, statement=statement, channel=channel)
        if not ok:
            event_type = "ACTION_REFUSED"
            out = {"action": action, "reason": msg, "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        event_type = "CONSENT_RECORDED"
        out = {
            "action": action,
            "token": token,
            "reason": "Consent recorded. Wait 5s, then confirm.",
            "delay_seconds": self.confirm.level3_delay_seconds,
        }
        self.bus.publish(event_type, out)
        write_audit(self.audit_log_path, event_type, out)

    # ---------- Data consent receipts ----------

    def on_consent_receipt_declared(self, payload: dict):
        """
        Payload:
            {
              "data_sources": ["calendar"],
              "purpose": "...",
              "scope": "...",
              "retention": "...",
              "statement": "I consent ...",
              "channel": "watch"
            }
        """
        data_sources = payload.get("data_sources") or []
        purpose = (payload.get("purpose") or "").strip()
        scope = payload.get("scope")
        retention = payload.get("retention")
        statement = (payload.get("statement") or "").strip()
        channel = (payload.get("channel") or "").strip()

        if not self._require_confirm_channel("", channel, action=None, purpose="consent receipt"):
            return

        if not isinstance(data_sources, list) or not data_sources:
            event_type = "ACTION_REFUSED"
            out = {"action": None, "reason": "Missing data_sources for consent receipt"}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        if not purpose or scope is None or retention is None or not statement:
            event_type = "ACTION_REFUSED"
            out = {"action": None, "reason": "Missing purpose, scope, retention, or statement"}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        if "i consent" not in statement.lower():
            event_type = "ACTION_REFUSED"
            out = {"action": None, "reason": "Consent statement must include: I consent"}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        consent_ids = []
        for src in data_sources:
            if not isinstance(src, str) or not src.strip():
                continue
            consent_id = self.consent.record_receipt(
                data_source=src.strip(),
                purpose=purpose,
                scope=scope,
                retention=retention,
                channel=channel,
            )
            consent_ids.append(consent_id)

        event_type = "CONSENT_RECEIPT_RECORDED"
        out = {
            "consent_ids": consent_ids,
            "data_sources": data_sources,
            "purpose": purpose,
            "scope": scope,
            "retention": retention,
            "channel": channel,
        }
        self.bus.publish(event_type, out)
        write_audit(self.audit_log_path, event_type, out)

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
            out = {"action": None, "reason": "Missing consent_id"}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
            return

        ok = self.consent.revoke(consent_id)
        event_type = "CONSENT_REVOKED" if ok else "ACTION_REFUSED"
        out = {"consent_id": consent_id}
        if not ok:
            out["reason"] = "Consent id not found"
        self.bus.publish(event_type, out)
        write_audit(self.audit_log_path, event_type, out)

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
            out = {"action": None, "reason": "Confirmation invalid or expired", "token": token}
            self.bus.publish(event_type, out)
            write_audit(self.audit_log_path, event_type, out)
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
                out = {"action": action, "reason": msg, "token": token}
                self.bus.publish(event_type, out)
                write_audit(self.audit_log_path, event_type, out)
                return

        # One-shot consume token
        self.confirm.consume(token)

        # Execute (policy still applies)
        self._finalize_action(action, reason_prefix=f"Confirmed: {reason}")

    # ---------- Final execution (policy gate) ----------

    def _finalize_action(self, action: dict, reason_prefix: str = ""):
        decision = self.policy.evaluate(action)

        if getattr(decision, "allowed", False) is True:
            event_type = "ACTION_EXECUTED"
            payload = {
                "action": action,
                "reason": f"{reason_prefix} — {getattr(decision, 'reason', 'Policy check passed')}".strip(" —"),
            }
            self.bus.publish(event_type, payload)
            write_audit(self.audit_log_path, event_type, payload)
            return

        event_type = "ACTION_REFUSED"
        payload = {
            "action": action,
            "reason": f"{reason_prefix} — {getattr(decision, 'reason', 'Refused by policy')}".strip(" —"),
        }
        self.bus.publish(event_type, payload)
        write_audit(self.audit_log_path, event_type, payload)
