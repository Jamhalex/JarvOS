import os
import tempfile
import unittest

from tests.helpers.legacy_lifecycle import build_state_machine
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.governance.kernel.state_machine import GuardError, TransitionError
from tests.helpers.runtime import init_runtime_security


def _actor() -> dict:
    return {
        "actor_type": "user",
        "actor_id": "user-1",
        "auth_context": {
            "session": "sess-1",
            "device": "laptop",
            "method": "local",
            "auth_strength": "strong",
        },
    }


def _consent() -> dict:
    return {
        "consent_receipt_id": "cr_001",
        "scope": "onboarding",
        "purpose": "state_transition",
        "retention": "session",
    }


class StateMachineTransitionTest(unittest.TestCase):
    def test_prohibited_transition_init_to_operational(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            token = load_core_access_token()
            machine = build_state_machine(access_token=token, caller="test")
            event = {
                "event_type": "enter_operational",
                "event_id": "evt_prohibited",
                "actor": _actor(),
                "consent": _consent(),
                "context": {},
                "reason": "test",
            }
            with self.assertRaises(TransitionError):
                machine.apply_event(event)
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_guard_blocks_operational_without_authority(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            token = load_core_access_token()
            machine = build_state_machine(access_token=token, caller="test")
            machine.apply_event(
                {
                    "event_type": "confirm_authority",
                    "event_id": "evt_confirm_authority",
                    "actor": _actor(),
                    "consent": _consent(),
                    "context": {"authority_acknowledged": True},
                    "reason": "test",
                }
            )
            with self.assertRaises(GuardError):
                machine.apply_event(
                    {
                        "event_type": "save_limits",
                        "event_id": "evt_save_limits",
                        "actor": _actor(),
                        "consent": _consent(),
                        "context": {"limits": {"memory_policy": "no"}},
                        "reason": "test",
                    }
                )
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
