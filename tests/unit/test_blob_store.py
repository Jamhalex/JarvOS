import os
import tempfile
import unittest

from jarvos.infrastructure.storage.crypto import is_crypto_available
from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.infrastructure.storage.blobs import read_blob, store_blob
from tests.helpers.runtime import init_runtime_security


class BlobStoreTest(unittest.TestCase):
    def test_blob_dedupe_and_roundtrip(self):
        if not is_crypto_available():
            self.skipTest("Crypto backend not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            path = os.path.join(tmpdir, "sample.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("hello")
            token = load_core_access_token()
            blob_id_one, created_one = store_blob(path, access_token=token, caller="test")
            blob_id_two, created_two = store_blob(path, access_token=token, caller="test")
            self.assertEqual(blob_id_one, blob_id_two)
            self.assertTrue(created_one)
            self.assertFalse(created_two)
            data = read_blob(blob_id_one, access_token=token, caller="test")
            self.assertEqual(data.decode("utf-8"), "hello")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
