import json
import os
import tempfile
import unittest

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.data_access.data_core import get_record
from omnisystem.tests.helpers.runtime import init_runtime_security


class CookieAcceptedIntegrationTest(unittest.TestCase):
    def test_cookie_accepted_records_consent(self):
        fixture_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "..",
                "fixtures",
                "events",
                "cookie_accepted.json",
            )
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)

            with open(fixture_path, "r", encoding="utf-8") as f:
                event = json.load(f)

            result = handle_event(event)
            audit_id = result["audit_id"]
            stored_id = result["stored_id"]

            record_path = os.path.join(
                tmpdir, "data_core", "items", f"{stored_id}.json.enc"
            )
            audit_path = os.path.join(tmpdir, "audit.jsonl")

            self.assertTrue(os.path.exists(record_path))
            self.assertTrue(os.path.exists(audit_path))

            record = get_record(stored_id, caller="test")
            self.assertEqual(record.get("domain"), "example.com")
            self.assertEqual(record.get("categories"), ["necessary", "analytics"])
            self.assertEqual(record.get("timestamp"), event["timestamp"])
            provenance = record.get("provenance") or {}
            self.assertEqual(provenance.get("event_type"), "COOKIE_ACCEPTED")

            with open(audit_path, "r", encoding="utf-8") as f:
                audit_lines = [json.loads(line) for line in f if line.strip()]
            entry = next(a for a in audit_lines if a.get("entry_id") == audit_id)
            self.assertIn("example.com", entry.get("what", ""))
            self.assertIn("example.com", entry.get("why", ""))

        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
