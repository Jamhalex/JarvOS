"""Tests for JarvOS filesystem actions."""

import os
import tempfile
import unittest

from jarvos.infrastructure.connectors import filesystem as filesystem_actions
from tests.helpers.legacy.filesystem_registration import register_filesystem_actions
from jarvos.application.registry import ActionRegistry, build_help_action


class JarvosFilesystemActionsTest(unittest.TestCase):
    def _call_action(self, action, path):
        return action({}, {"params": {"path": path}, "input": ""})

    def test_list_dir_allowed_in_sandbox(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            with open(os.path.join(sandbox_dir, "hello.txt"), "w", encoding="utf-8") as handle:
                handle.write("hello")
            os.makedirs(os.path.join(sandbox_dir, "subdir"), exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = self._call_action(filesystem_actions.list_dir_action, "sandbox")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertTrue(result["ok"])
            self.assertIn("hello.txt", result["output"])
            self.assertIn("subdir", result["output"])

    def test_read_file_allowed_in_sandbox(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            target = os.path.join(sandbox_dir, "hello.txt")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("hello there")
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = self._call_action(filesystem_actions.read_file_action, "sandbox/hello.txt")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertTrue(result["ok"])
            self.assertIn("hello there", result["output"])

    def test_read_file_denies_traversal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = self._call_action(
                    filesystem_actions.read_file_action,
                    "sandbox/../etc/passwd",
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])

    def test_list_dir_denies_absolute_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = self._call_action(filesystem_actions.list_dir_action, "/etc")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])

    def test_symlink_escape_denied(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            outside_dir = os.path.join(tmpdir, "outside")
            os.makedirs(outside_dir, exist_ok=True)
            link_path = os.path.join(sandbox_dir, "link")
            os.symlink(outside_dir, link_path)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = self._call_action(filesystem_actions.list_dir_action, "sandbox/link")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])

    def test_read_file_bounds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            target = os.path.join(sandbox_dir, "big.txt")
            line = "0123456789\n"
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(line * (filesystem_actions.MAX_READ_LINES + 50))
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = self._call_action(filesystem_actions.read_file_action, "sandbox/big.txt")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertTrue(result["ok"])
            self.assertIn("[truncated]", result["output"])
            self.assertLessEqual(
                len(result["output"].splitlines()),
                filesystem_actions.MAX_READ_LINES + 2,
            )

    def test_audit_written_for_allow_and_deny(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            with open(os.path.join(sandbox_dir, "hello.txt"), "w", encoding="utf-8") as handle:
                handle.write("hello")
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                self._call_action(filesystem_actions.list_dir_action, "sandbox")
                self._call_action(filesystem_actions.read_file_action, "/etc/passwd")
                audit_path = os.path.join(tmpdir, "heartbeat", "filesystem_audit.log")
                self.assertTrue(os.path.exists(audit_path))
                with open(audit_path, "r", encoding="utf-8") as handle:
                    content = handle.read()
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            self.assertIn("ALLOW", content)
            self.assertIn("DENY", content)

    def test_write_file_allowed_in_sandbox(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            try:
                result = filesystem_actions.write_file_action(
                    {},
                    {"params": {"path": "sandbox/note.txt", "content": "hello", "mode": "write"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            self.assertTrue(result["ok"])
            target = os.path.join(sandbox_dir, "note.txt")
            self.assertFalse(os.path.exists(target))
            self.assertIn("change_id", result["output_json"])

    def test_write_file_denies_outside_sandbox(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = filesystem_actions.write_file_action(
                    {},
                    {"params": {"path": "notes.txt", "content": "nope", "mode": "write"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])

    def test_write_file_denies_large_payload(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                content = "a" * (filesystem_actions.MAX_WRITE_BYTES + 1)
                result = filesystem_actions.write_file_action(
                    {},
                    {"params": {"path": "sandbox/big.txt", "content": content, "mode": "write"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])

    def test_search_text_bounded_results(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            for index in range(filesystem_actions.MAX_SEARCH_FILES + 5):
                target = os.path.join(sandbox_dir, f"file_{index}.txt")
                with open(target, "w", encoding="utf-8") as handle:
                    handle.write("needle\n" * 5)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = filesystem_actions.search_text_action(
                    {},
                    {"params": {"path": "sandbox", "query": "needle"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertTrue(result["ok"])
            self.assertLessEqual(len(result["output_json"]), filesystem_actions.MAX_SEARCH_MATCHES)
            self.assertLessEqual(
                result["metadata"]["files_scanned"],
                filesystem_actions.MAX_SEARCH_FILES,
            )

    def test_search_text_directory_traversal_bounded(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            for index in range(filesystem_actions.MAX_SEARCH_DIRS + 5):
                os.makedirs(os.path.join(sandbox_dir, f"dir_{index}"), exist_ok=True)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = filesystem_actions.search_text_action(
                    {},
                    {"params": {"path": "sandbox", "query": "needle"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])
            self.assertIn("Directory traversal limit", result["reason"])

    def test_stat_file_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            target = os.path.join(sandbox_dir, "secret.txt")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("secret-content")
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = filesystem_actions.stat_file_action(
                    {},
                    {"params": {"path": "sandbox/secret.txt"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertTrue(result["ok"])
            payload = result["output_json"]
            self.assertEqual(set(payload.keys()), {"size", "modified_time", "type"})
            self.assertNotIn("secret-content", result["output"])

    def test_help_lists_registered_tools(self):
        registry = ActionRegistry()
        register = register_filesystem_actions
        register(registry)
        registry.register("HELP", build_help_action(registry), "List registered tools (help)")
        handler = registry.get("HELP")
        self.assertIsNotNone(handler)
        result = handler({}, {"input": "", "params": {}})
        self.assertTrue(result["ok"])
        self.assertIn("WRITE_FILE", result["output"])
        self.assertIn("COMMIT_WRITE", result["output"])
        self.assertIn("ROLLBACK_WRITE", result["output"])
        self.assertIn("SEARCH_TEXT", result["output"])
        self.assertIn("STAT_FILE", result["output"])

    def test_write_file_symlink_escape_denied(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            outside_dir = os.path.join(tmpdir, "outside")
            os.makedirs(outside_dir, exist_ok=True)
            outside_file = os.path.join(outside_dir, "note.txt")
            with open(outside_file, "w", encoding="utf-8") as handle:
                handle.write("outside")
            link_path = os.path.join(sandbox_dir, "link.txt")
            os.symlink(outside_file, link_path)
            os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
            try:
                result = filesystem_actions.write_file_action(
                    {},
                    {"params": {"path": "sandbox/link.txt", "content": "nope", "mode": "write"}},
                )
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
            self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
