"""Tests for the JarvOS heartbeat CLI entrypoint."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from tests.helpers import legacy_heartbeat as heartbeat_cli
from jarvos.infrastructure.storage.heartbeat_state import state_path


class JarvosHeartbeatCliTest(unittest.TestCase):
    def _run_cli(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = heartbeat_cli._compatibility_main(argv)
        return exit_code, buffer.getvalue()

    def test_one_shot_allowed_action(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                exit_code, output = self._run_cli(["--audit-path", audit_path, "run", "hello there"])
                self.assertEqual(exit_code, heartbeat_cli.EXIT_OK)
                self.assertIn("decision: ALLOW", output)
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_refused_high_stakes_action(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                exit_code, output = self._run_cli(["--audit-path", audit_path, "run", "delete all records"])
                self.assertEqual(exit_code, heartbeat_cli.EXIT_POLICY)
                self.assertIn("decision: REFUSE", output)
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_audit_log_written(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                self._run_cli(["--audit-path", audit_path, "run", "hello"])
                self.assertTrue(os.path.exists(audit_path))
                with open(audit_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                self.assertTrue(content)
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_state_persisted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                self._run_cli(["--audit-path", audit_path, "run", "hello"])
                self.assertTrue(os.path.exists(state_path()))
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
