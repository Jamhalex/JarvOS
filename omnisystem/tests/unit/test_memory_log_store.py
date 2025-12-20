import os
import tempfile
import unittest

from omnisystem.packages.core.data_access.data_core import append_memory_entry, list_memory_entries
from omnisystem.tests.helpers.runtime import init_runtime_security


class MemoryLogStoreTest(unittest.TestCase):
    def test_append_and_list(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            append_memory_entry(
                {
                    "source": "test",
                    "type": "TEST",
                    "summary": "test entry",
                    "references": [],
                    "confidence": 1.0,
                    "tags": ["test"],
                }
            )
            entries = list_memory_entries(limit=10)
            self.assertEqual(len(entries), 1)
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
