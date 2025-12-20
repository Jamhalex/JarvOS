import json
import os
import tempfile
import unittest

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.data_access.data_core import get_record
from omnisystem.tests.helpers.runtime import init_runtime_security


class PolicyGateIntegrationTest(unittest.TestCase):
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

    def test_sanctuary_block(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("policy_sanctuary_cookie.json")
            result = handle_event(event)
            self.assertEqual(result["decision"], "REFUSE")
            self.assertIsNone(result["stored_id"])

            audit_path = os.path.join(tmpdir, "audit.jsonl")
            with open(audit_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            entry = next(e for e in entries if e.get("entry_id") == result["audit_id"])
            self.assertEqual(entry.get("decision"), "REFUSE")

            items_dir = os.path.join(tmpdir, "data_core", "items")
            if os.path.exists(items_dir):
                self.assertEqual(os.listdir(items_dir), [])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_uncertainty_refuse_high_stakes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("policy_takeout_low_conf.json")
            event["payload"]["path"] = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "takeout",
                )
            )
            result = handle_event(event)
            self.assertEqual(result["decision"], "REFUSE")
            self.assertIsNone(result["stored_id"])

            audit_path = os.path.join(tmpdir, "audit.jsonl")
            with open(audit_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            entry = next(e for e in entries if e.get("entry_id") == result["audit_id"])
            self.assertEqual(entry.get("decision"), "REFUSE")

            items_dir = os.path.join(tmpdir, "data_core", "items")
            if os.path.exists(items_dir):
                self.assertEqual(os.listdir(items_dir), [])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_degrade_low_confidence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("policy_cookie_low_conf.json")
            result = handle_event(event)
            self.assertEqual(result["decision"], "DEGRADE")
            self.assertIsNotNone(result["stored_id"])

            record_path = os.path.join(
                tmpdir, "data_core", "items", f"{result['stored_id']}.json.enc"
            )
            record = get_record(result["stored_id"], caller="test")
            payload = record.get("payload") or {}
            self.assertIn("domain", payload)
            self.assertIn("categories", payload)
            self.assertNotIn("raw_text", payload)

            audit_path = os.path.join(tmpdir, "audit.jsonl")
            with open(audit_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            entry = next(e for e in entries if e.get("entry_id") == result["audit_id"])
            self.assertEqual(entry.get("decision"), "DEGRADE")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
