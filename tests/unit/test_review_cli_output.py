"""Unit tests for review CLI text output formatting."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from tests.helpers import legacy_heartbeat as heartbeat_cli
from jarvos.infrastructure.connectors import filesystem as filesystem_actions


class ReviewCliOutputTest(unittest.TestCase):
    def test_cli_text_output_contains_sections(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            os.environ["JARVOS_SANDBOX_DIR"] = tmpdir
            os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
            result = filesystem_actions.write_file_action(
                {"channel": "cli"},
                {"params": {"path": "sandbox/note.txt", "content": "hello", "mode": "write", "session_id": "session-a"}},
            )
            change_id = result["output_json"]["change_id"]
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                exit_code = heartbeat_cli._compatibility_main(
                    ["--audit-path", os.path.join(tmpdir, "audit.log"), "run", f"review {change_id}"]
                )
            output = buffer.getvalue()
            self.assertEqual(exit_code, heartbeat_cli.EXIT_OK)
            self.assertIn("── METADATA ──", output)
            self.assertIn("── DIFF PREVIEW ──", output)
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)


if __name__ == "__main__":
    unittest.main()
