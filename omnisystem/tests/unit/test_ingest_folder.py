import os
import tempfile
import unittest

from omnisystem.packages.data_core.ingestion.ingest_folder import ingest_folder


class IngestFolderTest(unittest.TestCase):
    def test_ingest_folder_inventory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path_a = os.path.join(tmpdir, "notes.txt")
            path_b = os.path.join(tmpdir, "data.csv")
            with open(path_a, "w", encoding="utf-8") as f:
                f.write("hello")
            with open(path_b, "w", encoding="utf-8") as f:
                f.write("a,b\n1,2\n")

            result = ingest_folder(tmpdir, include_hashes=False)
            self.assertEqual(result["summary"]["file_count"], 2)
            names = [entry["relative_path"] for entry in result["files"]]
            self.assertIn("notes.txt", names)
            self.assertIn("data.csv", names)


if __name__ == "__main__":
    unittest.main()
