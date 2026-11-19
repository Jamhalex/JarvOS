import json
import os
import tempfile
import unittest

from jarvos.application.agent_smith.intake import handle_event
from jarvos.infrastructure.storage.data_access.data_core import get_record
from jarvos.domain.consent.preferences import PreferenceProfile
from jarvos.infrastructure.storage.preferences import save_preferences
from tests.helpers.runtime import init_runtime_security


class NegotiationFlowIntegrationTest(unittest.TestCase):
    def _load_fixture(self, name: str) -> dict:
        path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "..",
                "fixtures",
                "events",
                name,
            )
        )
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_cookie_marketing_degrade(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            prefs = PreferenceProfile(default_decision="DEGRADE")
            save_preferences(prefs)
            event = self._load_fixture("negotiation_cookie_marketing.json")
            result = handle_event(event)
            self.assertIn(result["decision"], ("DEGRADE", "REFUSE"))
            self.assertIsNotNone(result["audit_id"])
            self.assertIsNotNone(result["stored_id"])
            record_path = os.path.join(
                tmpdir, "data_core", "items", f"{result['stored_id']}.json.enc"
            )
            record = get_record(result["stored_id"], caller="test")
            plan_info = record.get("negotiation_plan") or {}
            self.assertTrue(plan_info.get("plan_id") or plan_info.get("template"))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_tos_sell_refuse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            prefs = PreferenceProfile(default_decision="REFUSE")
            save_preferences(prefs)
            event = self._load_fixture("negotiation_tos_sell.json")
            result = handle_event(event)
            self.assertEqual(result["decision"], "REFUSE")
            self.assertIsNone(result["consent_id"])
            self.assertIsNotNone(result["stored_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_necessary_only_allow(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            prefs = PreferenceProfile(default_decision="DEGRADE")
            save_preferences(prefs)
            event = self._load_fixture("negotiation_cookie_necessary.json")
            result = handle_event(event)
            self.assertEqual(result["decision"], "ALLOW")
            self.assertIsNotNone(result["consent_id"])
            self.assertIsNotNone(result["stored_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
