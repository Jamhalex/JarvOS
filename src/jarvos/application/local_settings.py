"""Verified confirmation and dispatch for existing local settings writers."""

import json
import re

from jarvos.application.owner_privacy import lifecycle_state, owner_privacy_store
from jarvos.domain.consent.mode_types import Modes
from jarvos.governance.mode_policy import apply_mode_overrides
from jarvos.infrastructure.storage import lifecycle
from jarvos.infrastructure.storage.mode_state import get_mode, set_mode
from jarvos.infrastructure.storage.policy_packs import diff_from_default, load_pack, set_active_pack
from jarvos.infrastructure.storage.session_vault import set_preferences


SETTINGS = {
    "mode": ("mode", "system.mode.set"),
    "policy": ("name", "policy.pack.set"),
    "session_preferences": ("allow_reuse_minutes", "external.session.preferences"),
}


def setting_binding(name, value):
    if name not in SETTINGS:
        raise PermissionError("UNKNOWN_OPERATION")
    if name == "mode":
        if not isinstance(value, str) or value not in {mode.value for mode in Modes}:
            raise ValueError("Invalid mode")
    elif name == "policy":
        if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9_]+", value, re.ASCII):
            raise ValueError("Invalid policy pack")
    elif type(value) is not int or value < 0:
        raise ValueError("Session preference must be a nonnegative integer")

    return {
        "operation": "settings", "resource": json.dumps([name, value], separators=(",", ":")),
        "purpose": f"change local {name}", "scopes": [SETTINGS[name][1]],
    }


def approve_setting(token, name, value, *, declared, confirmed):
    if declared is not True or confirmed is not True:
        raise PermissionError("Explicit consent and confirmation required")
    binding = setting_binding(name, value)
    with lifecycle.writer_lock():
        state = lifecycle_state()
        store = owner_privacy_store()
        revision = lifecycle.read_revision()
        store.authorize_session(token, "settings", "administer", state)
        receipt = store.grant(token, state, phase="execute", expires=store.clock() + 60,
                              declared=True, **binding)
        return store.challenge(token, state, receipt, level=2, revision=revision, **binding)


def _apply_setting(token, state, name, value, challenge):
    binding = setting_binding(name, value)
    if not isinstance(challenge, str) or not challenge:
        raise PermissionError("Confirmation required")
    revision = lifecycle.read_revision()
    store = owner_privacy_store()

    def check_policy():
        if name == "policy":
            return load_pack(value).get("name") == value
        if name == "mode":
            # Keep the established SET_MODE confidence threshold for a native explicit request.
            current_mode = get_mode()
            if current_mode not in {mode.value for mode in Modes}:
                return False
            return 1.0 >= 0.5 + apply_mode_overrides({"mode": current_mode})["min_confidence_delta"]
        return True

    claim = store.reserve(token, challenge, state, revision, check_policy=check_policy, **binding)
    store.start(token, claim, state, revision, check_policy=check_policy, **binding)
    try:
        if name == "mode":
            set_mode(value, actor="user")
            result = {"ok": True, "mode": value}
        elif name == "policy":
            pack = set_active_pack(value)
            result = {"pack": pack, "diff": diff_from_default(pack)}
        else:
            result = {"preferences": set_preferences(value)}
    except (OSError, ValueError, RuntimeError):
        store.report(claim, "uncertain")
        raise
    store.report(claim, "succeeded")
    return result


def configure_setting(token, name, value, challenge):
    with lifecycle.writer_lock():
        return _apply_setting(token, lifecycle_state(), name, value, challenge)
