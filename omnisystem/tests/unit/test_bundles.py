"""Unit tests for bundle review/commit/rollback handling."""

import json
import os
import stat
import tempfile
import unittest

from omnisystem.packages.jarvos import filesystem_actions


class BundleActionsTest(unittest.TestCase):
    def _stage_write(self, sandbox_dir: str, runtime_dir: str, path: str, content: str, session_id: str) -> str:
        os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        result = filesystem_actions.write_file_action(
            {"channel": "cli"},
            {"params": {"path": path, "content": content, "mode": "write", "session_id": session_id}},
        )
        self.assertTrue(result["ok"])
        return result["output_json"]["change_id"]

    def test_review_bundle_success(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            session_id = "session-a"
            change_a = self._stage_write(sandbox_dir, tmpdir, "sandbox/one.txt", "one", session_id)
            change_b = self._stage_write(sandbox_dir, tmpdir, "sandbox/two.txt", "two", session_id)
            try:
                review = filesystem_actions.review_bundle_action(
                    {"channel": "cli"},
                    {"params": {"change_ids": [change_a, change_b], "session_id": session_id}},
                )
                self.assertTrue(review["ok"])
                payload = review["output_json"]
                self.assertTrue(payload["bundle_id"])
                self.assertEqual(len(payload["changes"]), 2)
                self.assertTrue(payload["expires_at"])
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_review_bundle_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            change_a = self._stage_write(sandbox_dir, tmpdir, "sandbox/one.txt", "one", "session-a")
            change_b = self._stage_write(sandbox_dir, tmpdir, "sandbox/two.txt", "two", "session-b")
            try:
                review = filesystem_actions.review_bundle_action(
                    {"channel": "cli"},
                    {"params": {"change_ids": [change_a, change_b], "session_id": "session-a"}},
                )
                self.assertFalse(review["ok"])
                self.assertEqual(review["reason"], "Session mismatch")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_commit_bundle_atomicity(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            session_id = "session-a"
            target_a = os.path.join(sandbox_dir, "one.txt")
            with open(target_a, "w", encoding="utf-8") as handle:
                handle.write("original")
            locked_dir = os.path.join(sandbox_dir, "locked")
            os.makedirs(locked_dir, exist_ok=True)
            os.chmod(locked_dir, stat.S_IREAD | stat.S_IEXEC)
            change_a = self._stage_write(sandbox_dir, tmpdir, "sandbox/one.txt", "new", session_id)
            change_b = self._stage_write(sandbox_dir, tmpdir, "sandbox/locked/two.txt", "two", session_id)
            review = filesystem_actions.review_bundle_action(
                {"channel": "cli"},
                {"params": {"change_ids": [change_a, change_b], "session_id": session_id}},
            )
            bundle_id = review["output_json"]["bundle_id"]
            try:
                commit = filesystem_actions.commit_bundle_action(
                    {"channel": "cli"},
                    {"params": {"bundle_id": bundle_id, "session_id": session_id}},
                )
                self.assertFalse(commit["ok"])
                with open(target_a, "r", encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "original")
            finally:
                os.chmod(locked_dir, stat.S_IWUSR | stat.S_IREAD | stat.S_IEXEC)
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_bundle_expiration(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            session_id = "session-a"
            change_a = self._stage_write(sandbox_dir, tmpdir, "sandbox/one.txt", "one", session_id)
            review = filesystem_actions.review_bundle_action(
                {"channel": "cli"},
                {"params": {"change_ids": [change_a], "session_id": session_id}},
            )
            bundle_id = review["output_json"]["bundle_id"]
            bundle_path = os.path.join(tmpdir, "bundles", f"{bundle_id}.json")
            try:
                with open(bundle_path, "r", encoding="utf-8") as handle:
                    meta = json.load(handle)
                meta["expires_at"] = "2000-01-01T00:00:00+00:00"
                with open(bundle_path, "w", encoding="utf-8") as handle:
                    json.dump(meta, handle, ensure_ascii=True)
                commit = filesystem_actions.commit_bundle_action(
                    {"channel": "cli"},
                    {"params": {"bundle_id": bundle_id, "session_id": session_id}},
                )
                self.assertFalse(commit["ok"])
                self.assertEqual(commit["reason"], "Bundle expired")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
