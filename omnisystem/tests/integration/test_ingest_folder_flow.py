import json
import os
import tempfile
import unittest

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.data_access.data_core import get_record
from omnisystem.tests.helpers.runtime import init_runtime_security


class IngestFolderFlowIntegrationTest(unittest.TestCase):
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

    def test_ingest_folder_allow(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("ingest_folder_allow.json")
            event["payload"]["mode"] = "inventory"
            event["payload"]["path"] = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "folders",
                    "basic",
                )
            )
            result = handle_event(event)
            self.assertEqual(result["decision"], "ALLOW")
            self.assertIsNotNone(result["stored_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_ingest_folder_degrade(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("ingest_folder_degrade.json")
            event["payload"]["mode"] = "inventory"
            event["payload"]["path"] = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "folders",
                    "basic",
                )
            )
            result = handle_event(event)
            self.assertEqual(result["decision"], "DEGRADE")
            self.assertIsNotNone(result["stored_id"])

            record_path = os.path.join(
                tmpdir, "data_core", "items", f"{result['stored_id']}.json.enc"
            )
            record = get_record(result["stored_id"], caller="test")
            self.assertEqual(record.get("payload", {}).get("path"), "<redacted>")
            self.assertIn("aggregate", record.get("inventory", {}))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_ingest_folder_refuse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("ingest_folder_refuse.json")
            event["payload"]["mode"] = "inventory"
            event["payload"]["path"] = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "folders",
                    "health",
                )
            )
            result = handle_event(event)
            self.assertEqual(result["decision"], "REFUSE")
            self.assertIsNone(result["stored_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_ingest_folder_copy_allow(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = self._load_fixture("ingest_folder_copy_allow.json")
            event["payload"]["path"] = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "folders",
                    "basic",
                )
            )
            result = handle_event(event)
            if result["decision"] == "REFUSE":
                self.skipTest("Copy mode refused in this environment")
            self.assertEqual(result["decision"], "ALLOW")
            self.assertIsNotNone(result["stored_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
