"""Tests for JarvOS consent receipts and revocation."""

import json
import os
import tempfile
import unittest

from tests.helpers.legacy import consent_audit
from jarvos.application.heartbeat import HeartbeatRequest
from tests.helpers.legacy.heartbeat_composition import run_heartbeat
from jarvos.application.registry import ActionRegistry


class JarvosConsentReceiptsTest(unittest.TestCase):
    def _registry(self):
        registry = ActionRegistry()

        def _echo(intent, context):
            return {"ok": True, "output": context.get("input", "")}

        registry.register("ECHO", _echo)
        return registry

    def test_consent_receipt_created_when_metadata_provided(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                request = HeartbeatRequest(
                    text="hello",
                    purpose="demo",
                    scope="local.test",
                    retention="session",
                    consent_provided=True,
                )
                run_heartbeat(request, self._registry(), os.path.join(tmpdir, "audit.log"))
                consent_path = os.path.join(tmpdir, "consent.jsonl")
                self.assertTrue(os.path.exists(consent_path))
                with open(consent_path, "r", encoding="utf-8") as handle:
                    entry = json.loads(handle.readline())
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            self.assertTrue(entry.get("consent_id"))
            self.assertEqual(entry.get("purpose"), "demo")

    def test_revoked_consent_denies_action(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                consent_id = consent_audit.create_consent("demo", "local.test", "session", "cli")
                consent_audit.revoke_consent(consent_id)
                request = HeartbeatRequest(
                    text="hello",
                    consent_id=consent_id,
                    consent_provided=True,
                )
                audit_path = os.path.join(tmpdir, "audit.log")
                result = run_heartbeat(request, self._registry(), audit_path)
                with open(audit_path, "r", encoding="utf-8") as handle:
                    content = handle.read()
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            self.assertEqual(result.decision, "REFUSE")
            self.assertIn("revoked", content)
            self.assertIn("True", content)

    def test_audit_includes_consent_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                request = HeartbeatRequest(
                    text="hello",
                    purpose="audit",
                    scope="local.test",
                    retention="session",
                    consent_provided=True,
                )
                audit_path = os.path.join(tmpdir, "audit.log")
                result = run_heartbeat(request, self._registry(), audit_path)
                with open(audit_path, "r", encoding="utf-8") as handle:
                    content = handle.read()
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            self.assertTrue(result.decision)
            self.assertIn("consent_id", content)

    def test_sensitive_without_consent_denied(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                request = HeartbeatRequest(text="medical report")
                result = run_heartbeat(request, self._registry(), os.path.join(tmpdir, "audit.log"))
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
        self.assertEqual(result.decision, "REFUSE")


if __name__ == "__main__":
    unittest.main()
