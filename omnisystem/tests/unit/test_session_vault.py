import os
import time
import unittest

from omnisystem.packages.core.crypto.crypto import is_crypto_available
from omnisystem.packages.core.identity.session_vault import (
    load_session,
    revoke_session,
    store_session,
)


class SessionVaultTest(unittest.TestCase):
    def test_session_ttl_expiry(self):
        if not is_crypto_available():
            self.skipTest("Crypto backend unavailable")
        runtime_dir = os.path.abspath("/tmp/omnisystem_runtime_session_test")
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        store_session("example.com", {"cookies": [{"name": "sid", "value": "x"}]}, 0)
        time.sleep(0.01)
        session = load_session("example.com")
        self.assertEqual(session, {})
        revoke_session("example.com")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
