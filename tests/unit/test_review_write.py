"""Unit tests for REVIEW_WRITE handling."""

import json
import os
import tempfile
import unittest

from jarvos.infrastructure.connectors import filesystem as filesystem_actions


class ReviewWriteTest(unittest.TestCase):
    def _stage_write(self, sandbox_dir: str, runtime_dir: str, content: str, mode: str = "write"):
        os.environ["JARVOS_SANDBOX_DIR"] = sandbox_dir
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime_dir
        os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
        return filesystem_actions.write_file_action(
            {"channel": "cli"},
            {
                "params": {
                    "path": "sandbox/note.txt",
                    "content": content,
                    "mode": mode,
                    "session_id": os.environ["OMNISYSTEM_SESSION_ID"],
                }
            },
        )

    def test_review_existing_change_returns_metadata_and_diff(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            before_content = "before-" * 50
            with open(os.path.join(sandbox_dir, "note.txt"), "w", encoding="utf-8") as handle:
                handle.write(before_content)
            result = self._stage_write(sandbox_dir, tmpdir, content="after-" * 50)
            change_id = result["output_json"]["change_id"]
            try:
                review = filesystem_actions.review_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertTrue(review["ok"])
                payload = review["output_json"]
                self.assertEqual(payload["change_id"], change_id)
                self.assertEqual(payload["path"], "sandbox/note.txt")
                self.assertEqual(payload["mode"], "write")
                self.assertIn("diff", payload)
                self.assertIn("before", payload["diff"])
                self.assertIn("after", payload["diff"])
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_review_expired_change_refused(self):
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
                review = filesystem_actions.review_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertFalse(review["ok"])
                self.assertEqual(review["reason"], "Change expired")
                self.assertTrue(os.path.exists(meta_path))
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_review_session_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            result = self._stage_write(sandbox_dir, tmpdir, content="mismatch")
            change_id = result["output_json"]["change_id"]
            try:
                os.environ["OMNISYSTEM_SESSION_ID"] = "session-b"
                review = filesystem_actions.review_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertFalse(review["ok"])
                self.assertEqual(review["reason"], "Session mismatch")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_review_does_not_modify_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            target = os.path.join(sandbox_dir, "note.txt")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("original")
            result = self._stage_write(sandbox_dir, tmpdir, content="update")
            change_id = result["output_json"]["change_id"]
            try:
                review = filesystem_actions.review_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertTrue(review["ok"])
                with open(target, "r", encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "original")
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_review_output_truncates_content(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = os.path.join(tmpdir, "sandbox")
            os.makedirs(sandbox_dir, exist_ok=True)
            long_content = "x" * (filesystem_actions.MAX_PREVIEW_CHARS + 50)
            result = self._stage_write(sandbox_dir, tmpdir, content=long_content)
            change_id = result["output_json"]["change_id"]
            try:
                review = filesystem_actions.review_write_action(
                    {"channel": "cli"},
                    {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
                )
                self.assertTrue(review["ok"])
                after_preview = review["output_json"]["diff"]["after"]
                self.assertNotIn(long_content, after_preview)
            finally:
                os.environ.pop("JARVOS_SANDBOX_DIR", None)
                os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
                os.environ.pop("OMNISYSTEM_SESSION_ID", None)


if __name__ == "__main__":
    unittest.main()
