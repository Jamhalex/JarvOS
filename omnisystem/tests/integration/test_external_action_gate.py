import os
import tempfile
import unittest

from omnisystem.packages.core.consent_audit import create_consent
from omnisystem.packages.core.kernel.action_gate import evaluate_airlock_action
from omnisystem.packages.core.reputation.store import upsert_site
from omnisystem.tests.helpers.runtime import init_runtime_security


class ExternalActionGateIntegrationTest(unittest.TestCase):
    def test_external_actions_allow_user_approval(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            allowlist_path = os.path.join(tmpdir, "allowlist.json")
            with open(allowlist_path, "w", encoding="utf-8") as handle:
                handle.write('{"domains":["example.com"],"urls":[],"methods":["POST"]}')
            upsert_site("example.com", {"trust_tier": "HIGH"})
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
                phase="approve",
            )
            self.assertEqual(result["decision"], "ALLOW")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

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
