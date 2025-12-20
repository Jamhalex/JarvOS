import os
import tempfile
import unittest

from omnisystem.packages.core.crypto.crypto import is_crypto_available
from omnisystem.packages.data_core.blob_store import read_blob, store_blob


class BlobStoreTest(unittest.TestCase):
    def test_blob_dedupe_and_roundtrip(self):
        if not is_crypto_available():
            self.skipTest("Crypto backend not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            path = os.path.join(tmpdir, "sample.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("hello")
            blob_id_one, created_one = store_blob(path)
            blob_id_two, created_two = store_blob(path)
            self.assertEqual(blob_id_one, blob_id_two)
            self.assertTrue(created_one)
            self.assertFalse(created_two)
            data = read_blob(blob_id_one)
            self.assertEqual(data.decode("utf-8"), "hello")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
