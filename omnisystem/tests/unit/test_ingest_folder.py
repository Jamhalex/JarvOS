import os
import tempfile
import unittest

from omnisystem.packages.core.data_access.ingestion import ingest_folder
from omnisystem.tests.helpers.runtime import init_runtime_security


class IngestFolderTest(unittest.TestCase):
    def test_ingest_folder_inventory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path_a = os.path.join(tmpdir, "notes.txt")
            path_b = os.path.join(tmpdir, "data.csv")
            with open(path_a, "w", encoding="utf-8") as f:
                f.write("hello")
            with open(path_b, "w", encoding="utf-8") as f:
                f.write("a,b\n1,2\n")

            result = ingest_folder(tmpdir, include_hashes=False, caller="test")
            self.assertEqual(result["summary"]["file_count"], 2)
            names = [entry["relative_path"] for entry in result["files"]]
            self.assertIn("notes.txt", names)
            self.assertIn("data.csv", names)

    def test_ingest_folder_copy_mode(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            path_a = os.path.join(tmpdir, "sample.txt")
            with open(path_a, "w", encoding="utf-8") as f:
                f.write("hello")
            try:
                result = ingest_folder(tmpdir, mode="copy", include_hashes=True, caller="test")
            except RuntimeError:
                self.skipTest("Crypto backend not available")
            self.assertEqual(result["mode"], "copy")
            self.assertTrue(result["files"][0].get("blob_id"))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
