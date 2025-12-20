import json
import os
import tempfile
import unittest

from omnisystem.packages.data_core.store import rebuild_manifest, store_record


class DataCoreIdTest(unittest.TestCase):
    def test_same_record_same_id(self):
        record = {
            "event_id": "evt_same",
            "event_type": "COOKIE_ACCEPTED",
            "source": "browser",
            "payload": {"domain": "example.com"},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            id_one = store_record(record)
            id_two = store_record(record)
            self.assertEqual(id_one, id_two)
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_different_record_different_id(self):
        record_one = {
            "event_id": "evt_one",
            "event_type": "COOKIE_ACCEPTED",
            "source": "browser",
            "payload": {"domain": "example.com"},
        }
        record_two = {
            "event_id": "evt_two",
            "event_type": "COOKIE_ACCEPTED",
            "source": "browser",
            "payload": {"domain": "example.org"},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            id_one = store_record(record_one)
            id_two = store_record(record_two)
            self.assertNotEqual(id_one, id_two)
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_manifest_rebuild(self):
        record = {
            "event_id": "evt_manifest",
            "event_type": "INGEST_ZIP",
            "source": "cli",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            record_id = store_record(record)
            manifest_path = os.path.join(tmpdir, "data_core", "manifest.jsonl")
            if os.path.exists(manifest_path):
                os.remove(manifest_path)
            rebuild_manifest()
            with open(manifest_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            self.assertTrue(any(e.get("record_id") == record_id for e in entries))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_index_by_type(self):
        record = {
            "event_id": "evt_index",
            "event_type": "COOKIE_ACCEPTED",
            "source": "browser",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            record_id = store_record(record)
            index_path = os.path.join(
                tmpdir, "data_core", "index", "by_type", "COOKIE_ACCEPTED.jsonl"
            )
            with open(index_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            self.assertTrue(any(e.get("record_id") == record_id for e in entries))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
