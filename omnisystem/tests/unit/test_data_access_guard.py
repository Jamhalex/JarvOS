import os
import tempfile
import unittest

from omnisystem.packages.data_core.store import store_record
from omnisystem.tests.helpers.runtime import init_runtime_security


class DataAccessGuardTest(unittest.TestCase):
    def test_data_core_rejects_missing_token(self):
        record = {"event_id": "evt_guard", "event_type": "COOKIE_ACCEPTED", "source": "test"}
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            with self.assertRaises(PermissionError):
                store_record(record, access_token="", caller="test")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
