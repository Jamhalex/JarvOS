"""Operator mode tests for JarvOS heartbeat CLI output schema and exit codes."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from tests.helpers import legacy_heartbeat as heartbeat_cli


EXPECTED_KEYS = {
    "decision",
    "reason",
    "action",
    "output",
    "audit_id",
    "confidence",
    "high_stakes",
    "sanctuary_hit",
    "errors",
}


class JarvosOperatorModeTest(unittest.TestCase):
    def _run_cli(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = heartbeat_cli._compatibility_main(argv)
        return exit_code, buffer.getvalue()

    def test_json_schema_keys_allow(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                exit_code, output = self._run_cli(
                    ["--audit-path", audit_path, "run", "hello jarvos", "--format", "json"]
                )
                payload = json.loads(output)
                self.assertEqual(exit_code, heartbeat_cli.EXIT_OK)
                self.assertEqual(set(payload.keys()), EXPECTED_KEYS)
                self.assertEqual(payload["decision"], "ALLOW")
                self.assertIsInstance(payload["errors"], list)
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_json_schema_keys_refuse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                exit_code, output = self._run_cli(
                    ["--audit-path", audit_path, "run", "read ../.bashrc", "--format", "json"]
                )
                payload = json.loads(output)
                self.assertEqual(exit_code, heartbeat_cli.EXIT_POLICY)
                self.assertEqual(set(payload.keys()), EXPECTED_KEYS)
                self.assertEqual(payload["decision"], "REFUSE")
                self.assertIsInstance(payload["errors"], list)
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_exit_codes_and_malformed_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                exit_code, _ = self._run_cli(
                    ["--audit-path", audit_path, "run", "hello", "--format", "json"]
                )
                self.assertEqual(exit_code, heartbeat_cli.EXIT_OK)
                exit_code, _ = self._run_cli(
                    ["--audit-path", audit_path, "run", "read sandbox/../hello.txt", "--format", "json"]
                )
                self.assertEqual(exit_code, heartbeat_cli.EXIT_POLICY)
                exit_code, output = self._run_cli(
                    ["--audit-path", audit_path, "run", "--json", "{", "--format", "json"]
                )
                payload = json.loads(output)
                self.assertEqual(exit_code, heartbeat_cli.EXIT_MALFORMED)
                self.assertEqual(set(payload.keys()), EXPECTED_KEYS)
                self.assertTrue(payload["errors"])
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_json_output_keys_deterministic(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                audit_path = os.path.join(tmpdir, "audit.log")
                _, output_one = self._run_cli(
                    ["--audit-path", audit_path, "run", "hello jarvos", "--format", "json"]
                )
                _, output_two = self._run_cli(
                    ["--audit-path", audit_path, "run", "hello jarvos", "--format", "json"]
                )
                payload_one = json.loads(output_one)
                payload_two = json.loads(output_two)
                self.assertEqual(set(payload_one.keys()), set(payload_two.keys()))
            finally:
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
