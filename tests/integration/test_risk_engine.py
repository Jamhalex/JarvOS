import json
import os
import tempfile
import unittest

from jarvos.application.agent_smith.intake import handle_event
from jarvos.governance.consent_audit import create_consent
from jarvos.infrastructure.storage.audit_access import list_audit_entries
from jarvos.application.action_authorization import evaluate_airlock_action
from jarvos.domain.consent.preferences import PreferenceProfile
from jarvos.infrastructure.storage.preferences import save_preferences
from jarvos.infrastructure.storage.reputation import upsert_site
from tests.helpers.runtime import init_runtime_security


class RiskEngineIntegrationTest(unittest.TestCase):
    def test_unknown_high_stakes_refuse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            allowlist_path = os.path.join(tmpdir, "allowlist.json")
            with open(allowlist_path, "w", encoding="utf-8") as f:
                json.dump(
                    {"domains": ["unknown.test"], "urls": [], "methods": ["POST"]},
                    f,
                )
            plan = {
                "action_type": "SEND_HTTP",
                "confidence": 0.95,
                "scopes": ["external.send.http"],
                "payload": {},
                "target": {"kind": "http", "url": "https://unknown.test/submit", "method": "POST"},
                "plan_id": "plan_x",
            }
            consent_id = create_consent("send http", "external.send.http", "1d", "cli")
            result = evaluate_airlock_action(
                plan=plan,
                capability={
                    "required_scopes": ["external.send.http"],
                    "allowed_roles": ["agent_smith"],
                    "min_confidence_allow": 0.9,
                },
                consent_id=consent_id,
                actor_role="agent_smith",
                approval_token="APPROVE_HIGH",
                phase="approve",
            )
            self.assertEqual(result["decision"], "REFUSE")
            audit = list_audit_entries(caller="test")
            self.assertTrue(any("risk" in (entry.get("data_used") or {}) for entry in audit))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_trusted_low_stakes_allow(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            upsert_site("example.com", {"trust_tier": "HIGH"})
            prefs = PreferenceProfile(default_decision="ALLOW")
            save_preferences(prefs)
            event = {
                "event_id": "evt_risk_1",
                "event_type": "COOKIE_BANNER_PRESENTED",
                "timestamp": "2025-12-19T12:30:00Z",
                "source": "browser",
                "purpose": "cookie consent",
                "scope": "cookies",
                "retention": "365d",
                "confidence": 0.9,
                "payload": {"domain": "example.com", "categories": ["necessary"]},
            }
            result = handle_event(event)
            self.assertEqual(result["decision"], "ALLOW")
            audit = list_audit_entries(caller="test")
            self.assertTrue(any("risk" in (entry.get("data_used") or {}) for entry in audit))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
