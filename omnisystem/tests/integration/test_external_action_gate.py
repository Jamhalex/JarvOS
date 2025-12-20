import os
import tempfile
import unittest

from omnisystem.packages.core.consent_audit import create_consent
from omnisystem.packages.core.kernel.action_gate import evaluate_airlock_action
from omnisystem.tests.helpers.runtime import init_runtime_security


class ExternalActionGateIntegrationTest(unittest.TestCase):
    def test_external_actions_require_agent_smith(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            consent_id = create_consent(
                purpose="send http",
                scope="external.send.http",
                retention="1d",
                source="cli",
            )
            plan = {
                "action_type": "SEND_HTTP",
                "confidence": 0.95,
                "scopes": ["external.send.http"],
                "payload": {},
                "target": {"kind": "http", "url": "https://example.com/submit", "method": "POST"},
                "plan_id": "plan_ext",
            }
            result = evaluate_airlock_action(
                plan=plan,
                capability={"required_scopes": ["external.send.http"]},
                consent_id=consent_id,
                actor_role="user",
                approval_token="APPROVE",
                phase="execute",
            )
            self.assertEqual(result["decision"], "REFUSE")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
