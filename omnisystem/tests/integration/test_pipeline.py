import json
import os
import tempfile
import unittest

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.data_access.data_core import get_record
from omnisystem.tests.helpers.runtime import init_runtime_security


class PipelineIntegrationTest(unittest.TestCase):
    def test_pipeline_writes_runtime_artifacts(self):
        fixture_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "fixtures",
            "events",
            "ingest_zip.json",
        )
        fixture_path = os.path.abspath(fixture_path)

        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)

            with open(fixture_path, "r", encoding="utf-8") as f:
                event = json.load(f)

            result = handle_event(event)
            consent_id = result["consent_id"]
            audit_id = result["audit_id"]
            stored_id = result["stored_id"]

            consent_path = os.path.join(tmpdir, "consent.jsonl")
            audit_path = os.path.join(tmpdir, "audit.jsonl")
            data_item_path = os.path.join(
                tmpdir, "data_core", "items", f"{stored_id}.json.enc"
            )

            self.assertTrue(os.path.exists(consent_path))
            self.assertTrue(os.path.exists(audit_path))
            self.assertTrue(os.path.exists(data_item_path))

            with open(consent_path, "r", encoding="utf-8") as f:
                consent_lines = [json.loads(line) for line in f if line.strip()]
            self.assertTrue(any(c.get("consent_id") == consent_id for c in consent_lines))

            with open(audit_path, "r", encoding="utf-8") as f:
                audit_lines = [json.loads(line) for line in f if line.strip()]
            self.assertTrue(any(a.get("entry_id") == audit_id for a in audit_lines))

            record = get_record(stored_id, caller="test")
            provenance = record.get("provenance") or {}
            self.assertEqual(provenance.get("event_id"), event["event_id"])
            self.assertEqual(provenance.get("event_type"), event["event_type"])
            self.assertEqual(provenance.get("source"), event["source"])
            self.assertEqual(provenance.get("consent_id"), consent_id)
            self.assertEqual(provenance.get("audit_id"), audit_id)

        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
