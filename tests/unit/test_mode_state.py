import os
import tempfile
import unittest

from jarvos.infrastructure.storage.mode_state import get_mode, set_mode


class ModeStateTest(unittest.TestCase):
    def test_set_get_mode(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            set_mode("NANNY", actor="user")
            self.assertEqual(get_mode(), "NANNY")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
