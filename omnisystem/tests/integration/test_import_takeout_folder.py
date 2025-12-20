import json
import os
import tempfile
import unittest

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.data_access.data_core import get_record
from omnisystem.tests.helpers.runtime import init_runtime_security


class ImportTakeoutFolderIntegrationTest(unittest.TestCase):
    def test_import_takeout_folder_detects_sources(self):
        fixture_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "..",
                "fixtures",
                "events",
                "import_takeout_folder.json",
            )
        )
        folder_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "..",
                "fixtures",
                "takeout",
            )
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)

            with open(fixture_path, "r", encoding="utf-8") as f:
                event = json.load(f)
            event["payload"]["path"] = folder_path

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
            detected = record.get("detected_sources") or []
            self.assertIn("Google Photos", detected)
            self.assertIn("YouTube", detected)
            provenance = record.get("provenance") or {}
            self.assertEqual(provenance.get("event_type"), "IMPORT_TAKEOUT_FOLDER")

            files = record.get("files") or []
            with open(audit_path, "r", encoding="utf-8") as f:
                audit_lines = [json.loads(line) for line in f if line.strip()]
            entry = next(a for a in audit_lines if a.get("entry_id") == audit_id)
            data_used = entry.get("data_used") or {}
            self.assertEqual(data_used.get("folder_path"), folder_path)
            self.assertEqual(data_used.get("file_count"), len(files))

        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
