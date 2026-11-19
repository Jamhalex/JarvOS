"""Unit tests for transactional WRITE_FILE handling."""

import json
import os
import tempfile
import unittest

from jarvos.infrastructure.connectors import filesystem as filesystem_actions


class TransactionalWritesTest(unittest.TestCase):
    def _stage_write(self, sandbox_dir: str, runtime_dir: str, content: str = "hello"):
        os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        os.environ.setdefault("OMNISYSTEM_SESSION_ID", "session-a")
        result = filesystem_actions.write_file_action(
            {"channel": "cli"},
            {
                "params": {
                    "path": "sandbox/note.txt",
                    "content": content,
                    "mode": "write",
                    "session_id": os.environ["OMNISYSTEM_SESSION_ID"],
                }
            },
        )
        return result

    def test_write_dry_run_creates_change(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            result = self._stage_write(sandbox_dir, tmpdir)
            try:
                self.assertTrue(result["ok"])
                change_id = result["output_json"]["change_id"]
                meta_path = os.path.join(tmpdir, "changes", f"{change_id}.json")
                data_path = os.path.join(tmpdir, "changes", f"{change_id}.data")
                self.assertTrue(os.path.exists(meta_path))
                self.assertTrue(os.path.exists(data_path))
                self.assertFalse(os.path.exists(os.path.join(sandbox_dir, "note.txt")))
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_commit_applies_change(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            result = self._stage_write(sandbox_dir, tmpdir, content="commit me")
            change_id = result["output_json"]["change_id"]
            try:
                os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
                commit_result = filesystem_actions.commit_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertTrue(commit_result["ok"])
                target = os.path.join(sandbox_dir, "note.txt")
                with open(target, "r", encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "commit me")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_rollback_discards_change(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            result = self._stage_write(sandbox_dir, tmpdir, content="rollback")
            change_id = result["output_json"]["change_id"]
            try:
                os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
                rollback_result = filesystem_actions.rollback_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertTrue(rollback_result["ok"])
                self.assertFalse(os.path.exists(os.path.join(sandbox_dir, "note.txt")))
                meta_path = os.path.join(tmpdir, "changes", f"{change_id}.json")
                self.assertFalse(os.path.exists(meta_path))
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_expired_change_denied(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            result = self._stage_write(sandbox_dir, tmpdir, content="expired")
            change_id = result["output_json"]["change_id"]
            meta_path = os.path.join(tmpdir, "changes", f"{change_id}.json")
            try:
                with open(meta_path, "r", encoding="utf-8") as handle:
                    meta = json.load(handle)
                meta["expires_at"] = "2000-01-01T00:00:00+00:00"
                with open(meta_path, "w", encoding="utf-8") as handle:
                    json.dump(meta, handle, ensure_ascii=True)
                os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
                commit_result = filesystem_actions.commit_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertFalse(commit_result["ok"])
                self.assertEqual(commit_result["reason"], "Change expired")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_commit_denied_for_session_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
            result = self._stage_write(sandbox_dir, tmpdir, content="mismatch")
            change_id = result["output_json"]["change_id"]
            try:
                os.environ["OMNISYSTEM_SESSION_ID"] = "session-b"
                commit_result = filesystem_actions.commit_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertFalse(commit_result["ok"])
                self.assertEqual(commit_result["reason"], "Session mismatch")
                self.assertFalse(os.path.exists(os.path.join(sandbox_dir, "note.txt")))
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)


if __name__ == "__main__":
    unittest.main()
