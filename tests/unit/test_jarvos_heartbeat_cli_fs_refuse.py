"""Tests for refusing invalid filesystem intents in heartbeat CLI."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from tests.helpers import legacy_heartbeat as heartbeat_cli


class JarvosHeartbeatCliFilesystemRefuseTest(unittest.TestCase):
    def _run_cli(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = heartbeat_cli._compatibility_main(argv)
        return exit_code, buffer.getvalue()

    def _assert_refused(self, text, action_type, reason):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                exit_code, output = self._run_cli(["--audit-path", audit_path, "run", text])
                self.assertEqual(exit_code, heartbeat_cli.EXIT_POLICY)
                self.assertIn("decision: REFUSE", output)
                self.assertIn(f"action: {action_type}", output)
                self.assertNotIn("action: ECHO", output)
                self.assertIn(f"reason: {reason}", output)
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_read_outside_sandbox_refused_not_echo(self):
        self._assert_refused("read ../.bashrc", "READ_FILE", "Path traversal not allowed")

    def test_read_absolute_path_refused_not_echo(self):
        self._assert_refused("read /etc/passwd", "READ_FILE", "Absolute paths not allowed")

    def test_list_absolute_path_refused_not_echo(self):
        self._assert_refused("list /", "LIST_DIR", "Absolute paths not allowed")

    def test_read_traversal_refused_not_echo(self):
        self._assert_refused("read sandbox/../hello.txt", "READ_FILE", "Path traversal not allowed")


if __name__ == "__main__":
    unittest.main()
