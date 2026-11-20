from jarvos.infrastructure.storage.governance_json import GovernanceJSONStore
import os
import tempfile
import unittest

from jarvos.governance.kernel.confirm import ConfirmationManager


class ConfirmationManagerTestCase(unittest.TestCase):
    def test_token_lifecycle(self):
        with tempfile.TemporaryDirectory() as tempdir:
            store_path = os.path.join(tempdir, "confirm_store.json")
            manager = ConfirmationManager(
                ttl_seconds=60,
                level3_delay_seconds=0,
                store=GovernanceJSONStore(lambda: store_path),
            )

            token = manager.create_token(
                {
                    "name": "FOCUS_START",
                    "privilege_level": 2,
                    "purpose": "start focus",
                    "scope": "focus",
                    "retention_seconds": 3600,
                    "confidence": 0.9,
                    "data_sources": [],
                },
                level=2,
            )
            self.assertTrue(token)
            self.assertIsNotNone(manager.get_record(token))

            manager.consume(token)
            self.assertIsNone(manager.get_record(token))


if __name__ == "__main__":
    unittest.main()
