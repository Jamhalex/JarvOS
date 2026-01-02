"""Tests for JarvOS filesystem actions."""

import os
import tempfile
import unittest

from omnisystem.packages.jarvos import filesystem_actions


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


if __name__ == "__main__":
    unittest.main()
