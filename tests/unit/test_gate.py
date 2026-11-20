from jarvos.infrastructure.storage.governance_json import GovernanceJSONStore
import os
import tempfile
import unittest

from jarvos.application.event_bus import EventBus
from tests.helpers.legacy.gate import ActionGate


class EventRecorder:
    def __init__(self):
        self.events = []

    def handler(self, event_type):
        def _handle(payload):
            self.events.append((event_type, payload))
        return _handle

    def last(self, event_type=None):
        for etype, payload in reversed(self.events):
            if event_type is None or etype == event_type:
                return etype, payload
        return None, None


class ActionGateTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.bus = EventBus()
        self.gate = ActionGate(
            self.bus,
            audit_log_path=os.path.join(self.tempdir.name, "audit.log"),
        )
        self.gate.confirm.store = GovernanceJSONStore(lambda: os.path.join(self.tempdir.name, "confirm_store.json"))
        self.gate.confirm._records = {}
        self.gate.confirm.level3_delay_seconds = 0
        self.gate.confirm._save()
        self.gate.consent.store = GovernanceJSONStore(lambda: os.path.join(self.tempdir.name, "consent_store.json"))
        self.gate.consent._records = {}
        self.gate.consent._save()

        self.recorder = EventRecorder()
        for event_type in (
            "ACTION_EXECUTED",
            "ACTION_REFUSED",
            "CONFIRMATION_REQUIRED",
            "CONSENT_REQUIRED",
            "CONSENT_RECORDED",
            "DATA_CONSENT_REQUIRED",
            "CONSENT_RECEIPT_RECORDED",
        ):
            self.bus.subscribe(event_type, self.recorder.handler(event_type))

    def tearDown(self):
        self.tempdir.cleanup()

    def test_level1_executes_immediately(self):
        action = {"name": "FOCUS_START", "privilege_level": 1, "channel": "headset"}
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, _payload = self.recorder.last()
        self.assertEqual(event_type, "ACTION_EXECUTED")

    def test_level2_requires_confirmation(self):
        action = {
            "name": "FOCUS_START",
            "privilege_level": 2,
            "channel": "headset",
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.9,
            "data_sources": [],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, payload = self.recorder.last("CONFIRMATION_REQUIRED")
        self.assertEqual(event_type, "CONFIRMATION_REQUIRED")
        token = payload.get("token")
        self.assertTrue(token)

        self.bus.publish(
            "CONFIRMATION_GRANTED",
            {"token": token, "reason": "ok", "channel": "watch"},
        )

        event_type, _payload = self.recorder.last()
        self.assertEqual(event_type, "ACTION_EXECUTED")

    def test_level2_missing_channel_refused(self):
        action = {
            "name": "FOCUS_START",
            "privilege_level": 2,
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.9,
            "data_sources": [],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, payload = self.recorder.last()
        self.assertEqual(event_type, "ACTION_REFUSED")
        self.assertIn("Missing channel", payload.get("reason", ""))

    def test_level3_consent_flow(self):
        action = {
            "name": "FOCUS_START",
            "privilege_level": 3,
            "channel": "phone",
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.9,
            "data_sources": [],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, payload = self.recorder.last("CONSENT_REQUIRED")
        self.assertEqual(event_type, "CONSENT_REQUIRED")
        token = payload.get("token")
        self.assertTrue(token)

        self.bus.publish(
            "CONSENT_DECLARED",
            {
                "token": token,
                "purpose": "test level 3",
                "statement": "I consent to test",
                "channel": "phone",
            },
        )

        event_type, _payload = self.recorder.last("CONSENT_RECORDED")
        self.assertEqual(event_type, "CONSENT_RECORDED")

        self.bus.publish(
            "CONFIRMATION_GRANTED",
            {"token": token, "reason": "ok", "channel": "watch"},
        )

        event_type, _payload = self.recorder.last()
        self.assertEqual(event_type, "ACTION_EXECUTED")

    def test_confirmation_requires_confirm_channel(self):
        action = {
            "name": "FOCUS_START",
            "privilege_level": 2,
            "channel": "headset",
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.9,
            "data_sources": [],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        _event_type, payload = self.recorder.last("CONFIRMATION_REQUIRED")
        token = payload.get("token")

        self.bus.publish(
            "CONFIRMATION_GRANTED",
            {"token": token, "reason": "ok", "channel": "headset"},
        )

        event_type, payload = self.recorder.last()
        self.assertEqual(event_type, "ACTION_REFUSED")
        self.assertIn("not allowed to confirm", payload.get("reason", ""))

    def test_data_consent_required(self):
        action = {
            "name": "FOCUS_START",
            "privilege_level": 2,
            "channel": "headset",
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.9,
            "data_sources": ["calendar"],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, payload = self.recorder.last("DATA_CONSENT_REQUIRED")
        self.assertEqual(event_type, "DATA_CONSENT_REQUIRED")
        self.assertIn("calendar", payload.get("missing_data_sources", []))

    def test_data_consent_allows_execution(self):
        consent_payload = {
            "data_sources": ["calendar"],
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "statement": "I consent to focus access",
            "channel": "watch",
        }
        self.bus.publish("CONSENT_RECEIPT_DECLARED", consent_payload)

        event_type, payload = self.recorder.last("CONSENT_RECEIPT_RECORDED")
        self.assertEqual(event_type, "CONSENT_RECEIPT_RECORDED")
        self.assertTrue(payload.get("consent_ids"))

        action = {
            "name": "FOCUS_START",
            "privilege_level": 2,
            "channel": "headset",
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.9,
            "data_sources": ["calendar"],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, _payload = self.recorder.last()
        self.assertEqual(event_type, "CONFIRMATION_REQUIRED")

    def test_resonance_refuses_low_confidence(self):
        action = {
            "name": "FOCUS_START",
            "privilege_level": 2,
            "channel": "headset",
            "purpose": "start focus",
            "scope": "focus",
            "retention_seconds": 3600,
            "confidence": 0.1,
            "data_sources": [],
        }
        self.bus.publish("ACTION_REQUESTED", action)

        event_type, payload = self.recorder.last()
        self.assertEqual(event_type, "ACTION_REFUSED")
        self.assertIn("Insufficient confidence", payload.get("reason", ""))


if __name__ == "__main__":
    unittest.main()
