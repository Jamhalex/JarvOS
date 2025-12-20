import os
import tempfile
import unittest

from omnisystem.packages.agent_smith.orchestrator import handle_event
from omnisystem.packages.core.modes.state import set_mode
from omnisystem.tests.helpers.runtime import init_runtime_security


class ModeBehaviorIntegrationTest(unittest.TestCase):
    def test_nanny_vs_free_event(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            event = {
                "event_id": "evt_mode_1",
                "event_type": "COOKIE_ACCEPTED",
                "timestamp": "2025-12-19T12:30:00Z",
                "source": "browser",
                "purpose": "cookie consent",
                "scope": "cookies",
                "retention": "365d",
                "confidence": 0.65,
                "payload": {"domain": "example.com", "categories": ["necessary"]},
            }
            set_mode("NANNY", actor="user")
            result_nanny = handle_event(event)
            self.assertIn(result_nanny["decision"], ("DEGRADE", "REFUSE"))
            set_mode("FREE", actor="user")
            result_free = handle_event(event)
            self.assertIn(result_free["decision"], ("ALLOW", "DEGRADE"))
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
